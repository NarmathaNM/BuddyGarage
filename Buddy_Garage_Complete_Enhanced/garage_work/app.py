from datetime import datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO, StringIO
from pathlib import Path
import csv, os, sqlite3, threading, time, urllib.parse, shutil
from datetime import date, timedelta

from flask import Flask, render_template, request, redirect, url_for, flash, make_response, send_file, Response, abort
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from config import Config

app = Flask(__name__)
app.config.from_object(Config)
db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"

def money(value):
    return Decimal(str(value or "0")).quantize(Decimal("0.01"))

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(30), default="admin", nullable=False)
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class Customer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(20), nullable=False, index=True)
    email = db.Column(db.String(120))
    address = db.Column(db.Text)

class Vehicle(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customer.id"), nullable=False)
    registration = db.Column(db.String(30), unique=True, nullable=False, index=True)
    brand = db.Column(db.String(80))
    model = db.Column(db.String(80))
    fuel_type = db.Column(db.String(30))
    year = db.Column(db.Integer)
    odometer = db.Column(db.Integer, default=0)
    customer = db.relationship("Customer", backref="vehicles")

class Service(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), unique=True, nullable=False)
    description = db.Column(db.Text)
    labour_charge = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    active = db.Column(db.Boolean, default=True)

class JobCard(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    vehicle_id = db.Column(db.Integer, db.ForeignKey("vehicle.id"), nullable=False)
    complaint = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(40), default="Received")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    vehicle = db.relationship("Vehicle", backref="job_cards")

class Invoice(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    invoice_no = db.Column(db.String(40), unique=True, nullable=False)
    customer_id = db.Column(db.Integer, db.ForeignKey("customer.id"), nullable=False)
    vehicle_id = db.Column(db.Integer, db.ForeignKey("vehicle.id"), nullable=False)
    job_card_id = db.Column(db.Integer, db.ForeignKey("job_card.id"))
    subtotal = db.Column(db.Numeric(10, 2), nullable=False)
    discount_percent = db.Column(db.Numeric(5, 2), default=0)
    tax_percent = db.Column(db.Numeric(5, 2), default=0)
    tax_amount = db.Column(db.Numeric(10, 2), default=0)
    gst_type = db.Column(db.String(20), default="none")
    cgst_rate = db.Column(db.Numeric(5, 2), default=0)
    sgst_rate = db.Column(db.Numeric(5, 2), default=0)
    igst_rate = db.Column(db.Numeric(5, 2), default=0)
    cgst_amount = db.Column(db.Numeric(10, 2), default=0)
    sgst_amount = db.Column(db.Numeric(10, 2), default=0)
    igst_amount = db.Column(db.Numeric(10, 2), default=0)
    total = db.Column(db.Numeric(10, 2), nullable=False)
    status = db.Column(db.String(30), default="Unpaid")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    customer = db.relationship("Customer")
    vehicle = db.relationship("Vehicle")
    items = db.relationship("InvoiceItem", backref="invoice", cascade="all, delete-orphan")
    payments = db.relationship("Payment", backref="invoice", cascade="all, delete-orphan")

class InvoiceItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoice.id"), nullable=False)
    description = db.Column(db.String(180), nullable=False)
    quantity = db.Column(db.Numeric(10, 2), nullable=False)
    unit_price = db.Column(db.Numeric(10, 2), nullable=False)
    line_total = db.Column(db.Numeric(10, 2), nullable=False)

class Appointment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customer.id"), nullable=False)
    vehicle_id = db.Column(db.Integer, db.ForeignKey("vehicle.id"), nullable=False)
    appointment_at = db.Column(db.DateTime, nullable=False)
    service_type = db.Column(db.String(120), nullable=False)
    notes = db.Column(db.Text)
    status = db.Column(db.String(30), default="Booked", nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    customer = db.relationship("Customer")
    vehicle = db.relationship("Vehicle")

class Payment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoice.id"), nullable=False)
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    method = db.Column(db.String(30), nullable=False)
    reference = db.Column(db.String(100))
    paid_at = db.Column(db.DateTime, default=datetime.utcnow)

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

def paid_total(invoice):
    return sum((money(p.amount) for p in invoice.payments), Decimal("0.00"))

def outstanding(invoice):
    return max(money(invoice.total) - paid_total(invoice), Decimal("0.00"))

@app.context_processor
def inject_globals():
    return {"garage_name": os.getenv("GARAGE_NAME", "GaragePro Auto Service")}

@app.route("/")
@login_required
def dashboard():
    invoices = Invoice.query.order_by(Invoice.created_at.desc()).limit(8).all()
    today = datetime.utcnow().date()
    today_invoices = Invoice.query.filter(db.func.date(Invoice.created_at) == today).all()
    return render_template("dashboard.html",
        customer_count=Customer.query.count(), vehicle_count=Vehicle.query.count(),
        invoice_count=Invoice.query.count(), today_sales=sum((money(i.total) for i in today_invoices), Decimal("0.00")),
        invoices=invoices, outstanding=outstanding)

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = User.query.filter_by(username=request.form.get("username", "").strip()).first()
        if user and user.check_password(request.form.get("password", "")):
            login_user(user)
            return redirect(url_for("dashboard"))
        flash("Invalid username or password.", "danger")
    return render_template("login.html")

@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))

@app.route("/customers", methods=["GET", "POST"])
@login_required
def customers():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        phone = request.form.get("phone", "").strip()
        if not name or not phone:
            flash("Customer name and phone are required.", "danger")
        else:
            db.session.add(Customer(name=name, phone=phone,
                email=request.form.get("email", "").strip(),
                address=request.form.get("address", "").strip()))
            db.session.commit()
            flash("Customer saved.", "success")
        return redirect(url_for("customers"))
    q = request.args.get("q", "").strip()
    query = Customer.query
    if q:
        query = query.filter(db.or_(Customer.name.ilike(f"%{q}%"), Customer.phone.ilike(f"%{q}%")))
    return render_template("customers.html", customers=query.order_by(Customer.name).all())

@app.route("/vehicles", methods=["GET", "POST"])
@login_required
def vehicles():
    if request.method == "POST":
        try:
            vehicle = Vehicle(customer_id=int(request.form["customer_id"]),
                registration=request.form["registration"].strip().upper(),
                brand=request.form.get("brand", "").strip(), model=request.form.get("model", "").strip(),
                fuel_type=request.form.get("fuel_type", ""), year=int(request.form["year"]) if request.form.get("year") else None,
                odometer=int(request.form.get("odometer") or 0))
            db.session.add(vehicle)
            db.session.commit()
            flash("Vehicle registered.", "success")
        except Exception:
            db.session.rollback()
            flash("Could not save vehicle. Check the customer and registration number.", "danger")
        return redirect(url_for("vehicles"))
    return render_template("vehicles.html", vehicles=Vehicle.query.order_by(Vehicle.registration).all(),
                           customers=Customer.query.order_by(Customer.name).all())

@app.route("/services", methods=["GET", "POST"])
@login_required
def services():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if name:
            try:
                db.session.add(Service(name=name, description=request.form.get("description", ""),
                                       labour_charge=money(request.form.get("labour_charge", "0"))))
                db.session.commit()
                flash("Service saved.", "success")
            except Exception:
                db.session.rollback()
                flash("Service name may already exist.", "danger")
        return redirect(url_for("services"))
    return render_template("services.html", services=Service.query.order_by(Service.name).all())

@app.route("/jobs", methods=["GET", "POST"])
@login_required
def jobs():
    if request.method == "POST":
        try:
            db.session.add(JobCard(vehicle_id=int(request.form["vehicle_id"]),
                                   complaint=request.form["complaint"].strip()))
            db.session.commit()
            flash("Job card created.", "success")
        except Exception:
            db.session.rollback()
            flash("Please provide a valid vehicle and complaint.", "danger")
        return redirect(url_for("jobs"))
    return render_template("jobs.html", jobs=JobCard.query.order_by(JobCard.created_at.desc()).all(),
                           vehicles=Vehicle.query.all())

@app.route("/jobs/<int:job_id>/status", methods=["POST"])
@login_required
def update_job(job_id):
    job = db.get_or_404(JobCard, job_id)
    allowed = ["Received", "Inspection", "Waiting for approval", "In Progress", "Waiting for Parts", "Completed", "Delivered", "Cancelled"]
    status = request.form.get("status")
    if status in allowed:
        job.status = status
        db.session.commit()
        flash("Job status updated.", "success")
    return redirect(url_for("jobs"))

@app.route("/invoices")
@login_required
def invoices():
    return render_template("invoices.html", invoices=Invoice.query.order_by(Invoice.created_at.desc()).all(),
                           outstanding=outstanding)

@app.route("/invoices/new", methods=["GET", "POST"])
@login_required
def new_invoice():
    if request.method == "POST":
        try:
            customer_id = int(request.form["customer_id"])
            vehicle_id = int(request.form["vehicle_id"])
            customer = db.get_or_404(Customer, customer_id)
            vehicle = db.get_or_404(Vehicle, vehicle_id)
            if vehicle.customer_id != customer.id:
                raise ValueError("Vehicle does not belong to customer")
            descriptions = request.form.getlist("description[]")
            quantities = request.form.getlist("quantity[]")
            prices = request.form.getlist("unit_price[]")
            product_ids = request.form.getlist("product_id[]")
            items = []
            subtotal = Decimal("0.00")
            for desc, qty, price, product_id in zip(descriptions, quantities, prices, product_ids or [""] * len(descriptions)):
                desc = desc.strip()
                q, p = money(qty), money(price)
                if not desc or q <= 0 or p < 0:
                    continue
                line = (q * p).quantize(Decimal("0.01"))
                items.append((desc, q, p, line, int(product_id) if product_id else None))
                subtotal += line
            if not items:
                raise ValueError("Add at least one valid invoice item")
            discount = money(request.form.get("discount_percent", "0"))
            tax = money(request.form.get("tax_percent", "0"))
            gst_type = request.form.get("gst_type", "none")
            if discount < 0 or discount > 100 or tax < 0 or tax > 100 or gst_type not in ("none", "intra", "inter"):
                raise ValueError("Invalid discount or GST settings")
            taxable = (subtotal * (Decimal("100") - discount) / Decimal("100")).quantize(Decimal("0.01"))
            tax_amount = (taxable * tax / Decimal("100")).quantize(Decimal("0.01"))
            cgst = (tax_amount / 2).quantize(Decimal("0.01")) if gst_type == "intra" else Decimal("0.00")
            sgst = tax_amount - cgst if gst_type == "intra" else Decimal("0.00")
            igst = tax_amount if gst_type == "inter" else Decimal("0.00")
            total = taxable + cgst + sgst + igst
            invoice = Invoice(invoice_no=f"GAR-{datetime.now():%Y%m%d}-{int(datetime.now().timestamp())%100000}",
                customer_id=customer.id, vehicle_id=vehicle.id,
                subtotal=subtotal, discount_percent=discount, tax_percent=tax,
                tax_amount=tax_amount, gst_type=gst_type,
                cgst_rate=(tax/2 if gst_type == "intra" else 0), sgst_rate=(tax/2 if gst_type == "intra" else 0),
                igst_rate=(tax if gst_type == "inter" else 0), cgst_amount=cgst, sgst_amount=sgst,
                igst_amount=igst, total=total)
            for desc, qty, price, line, product_id in items:
                invoice.items.append(InvoiceItem(description=desc, quantity=qty, unit_price=price, line_total=line))
                if product_id:
                    product = db.get_or_404(Product, product_id)
                    stock_change(product, -qty, "Sale", invoice.invoice_no, "Invoice spare-part sale")
            db.session.add(invoice)
            db.session.flush()
            initial_payment = money(request.form.get("initial_payment", "0"))
            if initial_payment < 0 or initial_payment > total:
                raise ValueError("Initial payment must be between zero and invoice total")
            if initial_payment:
                invoice.payments.append(Payment(amount=initial_payment, method=request.form.get("payment_method", "Cash")))
            invoice.status = "Paid" if initial_payment == total else ("Partially Paid" if initial_payment > 0 else "Unpaid")
            db.session.commit()
            flash("Invoice created successfully.", "success")
            return redirect(url_for("invoice_detail", invoice_id=invoice.id))
        except Exception as exc:
            db.session.rollback()
            flash(f"Invoice not created: {exc}", "danger")
    return render_template("invoice_new.html", customers=Customer.query.order_by(Customer.name).all(),
                           vehicles=Vehicle.query.order_by(Vehicle.registration).all(), products=Product.query.filter_by(active=True).order_by(Product.name).all())

@app.route("/invoices/<int:invoice_id>")
@login_required
def invoice_detail(invoice_id):
    invoice = db.get_or_404(Invoice, invoice_id)
    return render_template("invoice_detail.html", invoice=invoice, paid=paid_total(invoice),
                           balance=outstanding(invoice))

@app.route("/invoices/<int:invoice_id>/payment", methods=["POST"])
@login_required
def add_payment(invoice_id):
    invoice = db.get_or_404(Invoice, invoice_id)
    amount = money(request.form.get("amount", "0"))
    if amount <= 0 or amount > outstanding(invoice):
        flash("Payment must be greater than zero and no more than the outstanding balance.", "danger")
    else:
        invoice.payments.append(Payment(amount=amount, method=request.form.get("method", "Cash"),
                                        reference=request.form.get("reference", "").strip()))
        invoice.status = "Paid" if outstanding(invoice) == 0 else "Partially Paid"
        db.session.commit()
        flash("Payment recorded.", "success")
    return redirect(url_for("invoice_detail", invoice_id=invoice.id))

@app.route("/invoices/<int:invoice_id>/pdf")
@login_required
def invoice_pdf(invoice_id):
    invoice = db.get_or_404(Invoice, invoice_id)
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    y = height - 55
    pdf.setFont("Helvetica-Bold", 18)
    pdf.drawString(45, y, os.getenv("GARAGE_NAME", "GaragePro Auto Service"))
    y -= 25
    pdf.setFont("Helvetica", 9)
    pdf.drawString(45, y, os.getenv("GARAGE_ADDRESS", ""))
    y -= 15
    pdf.drawString(45, y, "Phone: " + os.getenv("GARAGE_PHONE", ""))
    y -= 15
    gstin = os.getenv("GSTIN", "").strip()
    if gstin:
        pdf.drawString(45, y, "GSTIN: " + gstin)
        y -= 20
    else:
        y -= 5
    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawString(45, y, "TAX INVOICE / SERVICE INVOICE")
    y -= 25
    pdf.setFont("Helvetica", 10)
    for line in [f"Invoice: {invoice.invoice_no}", f"Date: {invoice.created_at:%d-%m-%Y}",
                 f"Customer: {invoice.customer.name}", f"Phone: {invoice.customer.phone}",
                 f"Vehicle: {invoice.vehicle.registration} - {invoice.vehicle.brand or ''} {invoice.vehicle.model or ''}"]:
        pdf.drawString(45, y, line); y -= 16
    y -= 10
    pdf.setFont("Helvetica-Bold", 10)
    pdf.drawString(45, y, "Description"); pdf.drawString(340, y, "Qty")
    pdf.drawString(400, y, "Rate"); pdf.drawString(500, y, "Amount")
    y -= 16
    pdf.setFont("Helvetica", 9)
    for item in invoice.items:
        if y < 100:
            pdf.showPage(); y = height - 55
        pdf.drawString(45, y, item.description[:48])
        pdf.drawRightString(375, y, str(item.quantity))
        pdf.drawRightString(465, y, f"{money(item.unit_price):.2f}")
        pdf.drawRightString(550, y, f"{money(item.line_total):.2f}")
        y -= 15
    y -= 15
    tax_rows = []
    if invoice.gst_type == "intra":
        tax_rows = [(f"CGST ({invoice.cgst_rate}%)", invoice.cgst_amount), (f"SGST ({invoice.sgst_rate}%)", invoice.sgst_amount)]
    elif invoice.gst_type == "inter":
        tax_rows = [(f"IGST ({invoice.igst_rate}%)", invoice.igst_amount)]
    for label, value in [("Subtotal", invoice.subtotal),
                         (f"Discount ({invoice.discount_percent}%)", money(invoice.subtotal) * money(invoice.discount_percent) / Decimal("100")),
                         ("Taxable value", money(invoice.subtotal) * (Decimal("100")-money(invoice.discount_percent))/Decimal("100"))] + tax_rows + [
                         ("Grand Total", invoice.total), ("Paid", paid_total(invoice)), ("Balance", outstanding(invoice))]:
        pdf.drawRightString(465, y, label)
        pdf.drawRightString(550, y, f"Rs. {money(value):.2f}")
        y -= 17
    pdf.showPage(); pdf.save()
    response = make_response(buffer.getvalue())
    response.headers["Content-Type"] = "application/pdf"
    response.headers["Content-Disposition"] = f'attachment; filename="{invoice.invoice_no}.pdf"'
    return response

@app.route("/customers/<int:customer_id>")
@login_required
def customer_history(customer_id):
    customer = db.get_or_404(Customer, customer_id)
    invoices = Invoice.query.filter_by(customer_id=customer.id).order_by(Invoice.created_at.desc()).all()
    jobs = JobCard.query.join(Vehicle).filter(Vehicle.customer_id == customer.id).order_by(JobCard.created_at.desc()).all()
    appointments = Appointment.query.filter_by(customer_id=customer.id).order_by(Appointment.appointment_at.desc()).all()
    return render_template("customer_history.html", customer=customer, invoices=invoices, jobs=jobs, appointments=appointments, paid_total=paid_total, outstanding=outstanding)

@app.route("/appointments", methods=["GET", "POST"])
@login_required
def appointments():
    if request.method == "POST":
        try:
            customer = db.get_or_404(Customer, int(request.form["customer_id"]))
            vehicle = db.get_or_404(Vehicle, int(request.form["vehicle_id"]))
            if vehicle.customer_id != customer.id:
                raise ValueError("Selected vehicle does not belong to this customer")
            when = datetime.strptime(request.form["appointment_at"], "%Y-%m-%dT%H:%M")
            if when < datetime.now() - timedelta(minutes=1):
                raise ValueError("Appointment must be in the future")
            appt = Appointment(customer_id=customer.id, vehicle_id=vehicle.id, appointment_at=when,
                service_type=request.form["service_type"].strip(), notes=request.form.get("notes", "").strip())
            db.session.add(appt); audit("Appointment booked", f"{customer.name} - {when:%d-%m-%Y %H:%M}"); db.session.commit()
            flash("Appointment booked successfully.", "success")
        except Exception as exc:
            db.session.rollback(); flash("Appointment not saved: " + str(exc), "danger")
        return redirect(url_for("appointments"))
    return render_template("appointments.html", appointments=Appointment.query.order_by(Appointment.appointment_at.desc()).all(), customers=Customer.query.order_by(Customer.name).all(), vehicles=Vehicle.query.all())

@app.route("/appointments/<int:appointment_id>/status", methods=["POST"])
@login_required
def appointment_status(appointment_id):
    appt = db.get_or_404(Appointment, appointment_id)
    status = request.form.get("status")
    if status in ("Booked", "Confirmed", "Completed", "Cancelled", "No-show"):
        appt.status = status; audit("Appointment status updated", f"{appt.id}: {status}"); db.session.commit()
        flash("Appointment updated.", "success")
    return redirect(url_for("appointments"))

@app.route("/invoices/<int:invoice_id>/whatsapp")
@login_required
def whatsapp_invoice(invoice_id):
    invoice = db.get_or_404(Invoice, invoice_id)
    phone = "".join(ch for ch in (invoice.customer.phone or "") if ch.isdigit())
    if len(phone) == 10:
        phone = "91" + phone
    pdf_url = request.url_root.rstrip("/") + url_for("invoice_pdf", invoice_id=invoice.id)
    message = (f"Hello {invoice.customer.name}, your Buddy's Garage invoice {invoice.invoice_no} "
               f"for ₹{money(invoice.total):.2f} is ready. Balance: ₹{outstanding(invoice):.2f}. "
               f"Download invoice: {pdf_url}")
    return redirect("https://wa.me/" + phone + "?text=" + urllib.parse.quote(message))

@app.cli.command("init-db")
def init_db():
    db.create_all()
    # Add new GST fields safely to databases created by older versions.
    inspector = db.inspect(db.engine)
    columns = {c["name"] for c in inspector.get_columns("invoice")}
    additions = {"gst_type": "VARCHAR(20) DEFAULT 'none'", "cgst_rate": "NUMERIC(5,2) DEFAULT 0", "sgst_rate": "NUMERIC(5,2) DEFAULT 0", "igst_rate": "NUMERIC(5,2) DEFAULT 0", "cgst_amount": "NUMERIC(10,2) DEFAULT 0", "sgst_amount": "NUMERIC(10,2) DEFAULT 0", "igst_amount": "NUMERIC(10,2) DEFAULT 0"}
    with db.engine.begin() as conn:
        for col, sql_type in additions.items():
            if col not in columns:
                conn.exec_driver_sql(f"ALTER TABLE invoice ADD COLUMN {col} {sql_type}")
    if not User.query.filter_by(username="admin").first():
        user = User(username="admin", role="admin")
        user.set_password("ChangeMe123!")
        db.session.add(user)
    if Service.query.count() == 0:
        for name, charge in [("General Service", 1500), ("Engine Oil Change", 800),
                             ("Water Wash", 300), ("Brake Inspection", 500)]:
            db.session.add(Service(name=name, labour_charge=charge))
    db.session.commit()
    print("Database initialized. Login: admin / ChangeMe123! Change this password immediately.")

# -------------------- Inventory, purchasing, expenses and operations --------------------
class Supplier(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(25))
    email = db.Column(db.String(120))
    address = db.Column(db.Text)

class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sku = db.Column(db.String(50), unique=True, nullable=False, index=True)
    name = db.Column(db.String(150), nullable=False, index=True)
    category = db.Column(db.String(80), default='General')
    unit = db.Column(db.String(20), default='Nos')
    purchase_price = db.Column(db.Numeric(10,2), default=0)
    selling_price = db.Column(db.Numeric(10,2), default=0)
    stock_qty = db.Column(db.Numeric(12,2), default=0)
    min_stock = db.Column(db.Numeric(12,2), default=0)
    active = db.Column(db.Boolean, default=True)

class StockMovement(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False)
    movement_type = db.Column(db.String(30), nullable=False) # Opening, Purchase, Sale, Usage, Return, Adjustment
    quantity = db.Column(db.Numeric(12,2), nullable=False) # signed quantity
    reference = db.Column(db.String(80))
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    product = db.relationship('Product')

class Purchase(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    purchase_no = db.Column(db.String(40), unique=True, nullable=False)
    supplier_id = db.Column(db.Integer, db.ForeignKey('supplier.id'))
    total = db.Column(db.Numeric(12,2), default=0)
    paid = db.Column(db.Numeric(12,2), default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    supplier = db.relationship('Supplier')

class PurchaseItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    purchase_id = db.Column(db.Integer, db.ForeignKey('purchase.id'), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False)
    quantity = db.Column(db.Numeric(12,2), nullable=False)
    unit_cost = db.Column(db.Numeric(10,2), nullable=False)
    line_total = db.Column(db.Numeric(12,2), nullable=False)
    product = db.relationship('Product')

class Expense(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    category = db.Column(db.String(80), default='General')
    amount = db.Column(db.Numeric(12,2), nullable=False)
    payment_method = db.Column(db.String(30), default='Cash')
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class AuditLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80))
    action = db.Column(db.String(120), nullable=False)
    details = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

def audit(action, details=''):
    db.session.add(AuditLog(username=current_user.username if current_user.is_authenticated else 'system', action=action, details=details))

def admin_required():
    if not current_user.is_authenticated or current_user.role not in ('admin','manager'):
        abort(403)

@app.before_request
def enforce_staff_permissions():
    if not current_user.is_authenticated or request.endpoint in ('static', 'login', 'logout'):
        return None
    role = current_user.role
    if role in ('admin', 'manager'):
        return None
    cashier = {'dashboard','customers','vehicles','invoices','new_invoice','invoice_detail','invoice_pdf','add_payment','inventory','jobs','update_job','appointments','appointment_status','customer_history','whatsapp_invoice'}
    mechanic = {'dashboard','vehicles','services','jobs','update_job'}
    allowed = cashier if role == 'cashier' else mechanic if role == 'mechanic' else set()
    if request.endpoint not in allowed:
        abort(403)
    if role == 'cashier' and request.endpoint == 'inventory' and request.method != 'GET':
        abort(403)

def stock_change(product, qty, kind, reference='', notes=''):
    qty = Decimal(str(qty))
    new_qty = money(product.stock_qty) + qty
    if new_qty < 0:
        raise ValueError(f'Insufficient stock for {product.name}. Available: {product.stock_qty}')
    product.stock_qty = new_qty
    db.session.add(StockMovement(product=product, movement_type=kind, quantity=qty, reference=reference,
                                  notes=notes, user_id=current_user.id if current_user.is_authenticated else None))

@app.route('/inventory', methods=['GET','POST'])
@login_required
def inventory():
    if request.method == 'POST':
        try:
            product = Product(sku=request.form['sku'].strip().upper(), name=request.form['name'].strip(),
                category=request.form.get('category','General').strip(), unit=request.form.get('unit','Nos'),
                purchase_price=money(request.form.get('purchase_price',0)), selling_price=money(request.form.get('selling_price',0)),
                min_stock=money(request.form.get('min_stock',0)), stock_qty=0)
            opening = money(request.form.get('opening_stock',0))
            if opening < 0: raise ValueError('Opening stock cannot be negative')
            db.session.add(product); db.session.flush()
            if opening: stock_change(product, opening, 'Opening', 'OPENING')
            audit('Product created', product.sku + ' - ' + product.name)
            db.session.commit(); flash('Product saved.', 'success')
        except Exception as e:
            db.session.rollback(); flash('Product not saved: ' + str(e), 'danger')
        return redirect(url_for('inventory'))
    q=request.args.get('q','').strip()
    query=Product.query
    if q: query=query.filter(db.or_(Product.name.ilike(f'%{q}%'),Product.sku.ilike(f'%{q}%'),Product.category.ilike(f'%{q}%')))
    return render_template('inventory.html', products=query.order_by(Product.name).all())

@app.route('/inventory/<int:product_id>/adjust', methods=['POST'])
@login_required
def adjust_stock(product_id):
    product=db.get_or_404(Product,product_id)
    try:
        qty=money(request.form.get('quantity',0)); direction=request.form.get('direction')
        if qty <= 0 or direction not in ('in','out'): raise ValueError('Enter a valid positive quantity')
        stock_change(product, qty if direction=='in' else -qty, 'Adjustment', 'MANUAL', request.form.get('notes',''))
        audit('Stock adjusted', f'{product.sku}: {direction} {qty}')
        db.session.commit(); flash('Stock balance updated.', 'success')
    except Exception as e: db.session.rollback(); flash(str(e),'danger')
    return redirect(url_for('inventory'))

@app.route('/suppliers', methods=['GET','POST'])
@login_required
def suppliers():
    if request.method=='POST':
        name=request.form.get('name','').strip()
        if name:
            db.session.add(Supplier(name=name,phone=request.form.get('phone',''),email=request.form.get('email',''),address=request.form.get('address','')))
            audit('Supplier created',name); db.session.commit(); flash('Supplier saved.','success')
        return redirect(url_for('suppliers'))
    return render_template('suppliers.html', suppliers=Supplier.query.order_by(Supplier.name).all())

@app.route('/purchases', methods=['GET','POST'])
@login_required
def purchases():
    if request.method=='POST':
        try:
            supplier_id=request.form.get('supplier_id') or None
            ids=request.form.getlist('product_id[]'); quantities=request.form.getlist('quantity[]'); costs=request.form.getlist('unit_cost[]')
            lines=[]; total=Decimal('0.00')
            for pid,qty,cost in zip(ids,quantities,costs):
                q=money(qty); c=money(cost)
                if q>0 and c>=0:
                    product=db.get_or_404(Product,int(pid)); lines.append((product,q,c,q*c)); total += q*c
            if not lines: raise ValueError('Add at least one purchase item')
            paid=money(request.form.get('paid',0))
            if paid<0 or paid>total: raise ValueError('Paid amount must be between zero and purchase total')
            purchase=Purchase(purchase_no=f'PUR-{datetime.now():%Y%m%d%H%M%S}',supplier_id=int(supplier_id) if supplier_id else None,total=total,paid=paid)
            db.session.add(purchase); db.session.flush()
            for product,q,c,line in lines:
                purchase_item=PurchaseItem(purchase_id=purchase.id,product_id=product.id,quantity=q,unit_cost=c,line_total=line)
                db.session.add(purchase_item); product.purchase_price=c; stock_change(product,q,'Purchase',purchase.purchase_no)
            audit('Purchase recorded',purchase.purchase_no); db.session.commit(); flash('Purchase saved and stock updated.','success')
        except Exception as e: db.session.rollback(); flash('Purchase failed: '+str(e),'danger')
        return redirect(url_for('purchases'))
    return render_template('purchases.html', purchases=Purchase.query.order_by(Purchase.created_at.desc()).all(), suppliers=Supplier.query.all(), products=Product.query.filter_by(active=True).order_by(Product.name).all())

@app.route('/expenses', methods=['GET','POST'])
@login_required
def expenses():
    if request.method=='POST':
        try:
            amount=money(request.form.get('amount',0))
            if amount<=0: raise ValueError('Expense must be greater than zero')
            e=Expense(title=request.form['title'].strip(),category=request.form.get('category','General'),amount=amount,payment_method=request.form.get('payment_method','Cash'),notes=request.form.get('notes',''))
            db.session.add(e); audit('Expense recorded',f'{e.title}: {amount}'); db.session.commit(); flash('Expense saved.','success')
        except Exception as ex: db.session.rollback(); flash(str(ex),'danger')
        return redirect(url_for('expenses'))
    return render_template('expenses.html', expenses=Expense.query.order_by(Expense.created_at.desc()).all())

@app.route('/reports')
@login_required
def reports():
    today=datetime.utcnow().date()
    invoices=Invoice.query.filter(db.func.date(Invoice.created_at)==today).all()
    purchases_today=Purchase.query.filter(db.func.date(Purchase.created_at)==today).all()
    expenses_today=Expense.query.filter(db.func.date(Expense.created_at)==today).all()
    sales=sum((money(i.total) for i in invoices),Decimal('0.00'))
    purchase_total=sum((money(x.total) for x in purchases_today),Decimal('0.00'))
    expense_total=sum((money(x.amount) for x in expenses_today),Decimal('0.00'))
    low=Product.query.filter(Product.active==True,Product.stock_qty<=Product.min_stock).order_by(Product.name).all()
    return render_template('reports.html',sales=sales,purchase_total=purchase_total,expense_total=expense_total,net=sales-purchase_total-expense_total,low=low,products=Product.query.count(),stock_value=sum((money(x.stock_qty)*money(x.purchase_price) for x in Product.query.all()),Decimal('0.00')))

@app.route('/inventory/export.csv')
@login_required
def export_inventory():
    out=StringIO(); w=csv.writer(out); w.writerow(['SKU','Name','Category','Unit','Purchase Price','Selling Price','Stock','Minimum Stock'])
    for x in Product.query.order_by(Product.name): w.writerow([x.sku,x.name,x.category,x.unit,x.purchase_price,x.selling_price,x.stock_qty,x.min_stock])
    return Response('\ufeff'+out.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=garage_inventory.csv'})

@app.route('/inventory/import', methods=['POST'])
@login_required
def import_inventory():
    f=request.files.get('file')
    if not f or not f.filename.lower().endswith('.csv'):
        flash('Choose a CSV file.','danger'); return redirect(url_for('inventory'))
    try:
        reader=csv.DictReader(StringIO(f.stream.read().decode('utf-8-sig'))); count=0
        for row in reader:
            sku=(row.get('SKU') or row.get('sku') or '').strip().upper(); name=(row.get('Name') or row.get('name') or '').strip()
            if not sku or not name: continue
            product=Product.query.filter_by(sku=sku).first()
            if not product: product=Product(sku=sku,name=name); db.session.add(product); db.session.flush()
            product.name=name; product.category=row.get('Category') or 'General'; product.unit=row.get('Unit') or 'Nos'
            product.purchase_price=money(row.get('Purchase Price') or 0); product.selling_price=money(row.get('Selling Price') or 0); product.min_stock=money(row.get('Minimum Stock') or 0)
            desired=money(row.get('Stock') or 0); delta=desired-money(product.stock_qty)
            if delta: stock_change(product,delta,'Adjustment','CSV-IMPORT','CSV inventory import')
            count+=1
        audit('Inventory CSV imported',f'{count} rows'); db.session.commit(); flash(f'Imported/updated {count} products.','success')
    except Exception as e: db.session.rollback(); flash('Import failed: '+str(e),'danger')
    return redirect(url_for('inventory'))

@app.route('/backup')
@login_required
def backup_database():
    # Create a consistent SQLite snapshot using SQLite's backup API.
    if not app.config['SQLALCHEMY_DATABASE_URI'].startswith('sqlite:///'):
        flash('This one-click backup currently supports SQLite. Configure your database backup process for MySQL.','warning')
        return redirect(url_for('reports'))
    backup_dir=Path(os.getenv('BACKUP_DIR') or str(Path(app.instance_path)/'backups')); backup_dir.mkdir(parents=True,exist_ok=True)
    filename=f"buddy_garage_backup_{datetime.now():%Y%m%d_%H%M%S}.db"; dest=backup_dir/filename
    source=db.engine.raw_connection(); target=sqlite3.connect(dest)
    try: source.driver_connection.backup(target)
    finally: target.close(); source.close()
    audit('Database backup created',str(dest)); db.session.commit()
    return send_file(dest,as_attachment=True,download_name=filename,mimetype='application/octet-stream')

@app.cli.command("backup-db")
def backup_db_command():
    """Create a timestamped SQLite backup; suitable for Windows Task Scheduler."""
    if not app.config['SQLALCHEMY_DATABASE_URI'].startswith('sqlite:///'):
        raise RuntimeError('Automatic backup command currently supports SQLite only.')
    backup_dir = Path(os.getenv('BACKUP_DIR') or str(Path(app.instance_path) / 'backups'))
    backup_dir.mkdir(parents=True, exist_ok=True)
    filename = f"buddy_garage_backup_{datetime.now():%Y%m%d_%H%M%S}.db"
    dest = backup_dir / filename
    source = db.engine.raw_connection(); target = sqlite3.connect(dest)
    try: source.driver_connection.backup(target)
    finally: target.close(); source.close()
    # Keep the latest 30 daily snapshots.
    backups = sorted(backup_dir.glob('buddy_garage_backup_*.db'), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in backups[30:]:
        try: old.unlink()
        except OSError: pass
    print(f"Backup created: {dest}")

@app.route('/team', methods=['GET','POST'])
@login_required
def team():
    if current_user.role!='admin': abort(403)
    if request.method=='POST':
        try:
            username=request.form['username'].strip(); password=request.form['password']; role=request.form['role']
            if role not in ('manager','cashier','mechanic','admin') or len(password)<10: raise ValueError('Choose a valid role and a password of at least 10 characters')
            if User.query.filter_by(username=username).first(): raise ValueError('Username already exists')
            u=User(username=username,role=role); u.set_password(password); db.session.add(u); audit('Staff account created',f'{username} ({role})'); db.session.commit(); flash('Staff account created.','success')
        except Exception as e: db.session.rollback(); flash(str(e),'danger')
        return redirect(url_for('team'))
    return render_template('team.html',users=User.query.order_by(User.username).all())

@app.route('/audit')
@login_required
def audit_logs():
    if current_user.role!='admin': abort(403)
    return render_template('audit.html',logs=AuditLog.query.order_by(AuditLog.created_at.desc()).limit(300).all())

# Keep old database initialization command; create_all adds the new tables to existing databases.


if __name__ == "__main__":
    app.run(debug=True)
