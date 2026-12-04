# Buddy's Garage — Garage Management & Billing System

An upgraded Flask + SQLite starter based on the supplied GaragePro project. Responsive Bootstrap interface works on desktop, tablet and mobile browsers on the same network.

## Professional interface update\n- Refined workshop dashboard with KPI cards, quick actions and recent billing activity.\n- Professional navy sidebar, clear workspace navigation, responsive layouts, improved forms and tables.\n- Updated sign-in screen, typography, spacing, status indicators and mobile navigation.\n\n## Included
- Existing login, customers, vehicles, service catalogue, job cards, invoices, payments and PDF invoices.
- Product master with SKU, category, unit, purchase/selling price, opening balance and minimum stock.
- Stock movement ledger; purchase receipts increase stock; product lines on invoices decrease stock; manual stock adjustments are recorded.
- Supplier directory and purchase entry with supplier, item quantities, unit cost, paid amount and supplier balance display.
- Expenses, daily summary, stock valuation and low-stock alerts.
- CSV inventory import/export.
- Staff account creation for admin, manager, cashier and mechanic roles. Admin-only staff and audit-log screens.
- Audit events for product, purchase, expense, staff and backup actions.
- GST invoice calculation with intra-state CGST + SGST and inter-state IGST.
- Customer service history with vehicles, job cards, invoices, balances and appointments.
- Appointment booking with status updates.
- WhatsApp invoice sharing using a prefilled message and invoice PDF link.
- Downloadable SQLite snapshot and Windows Task Scheduler daily backups (2:00 AM).

## Windows setup
1. Extract this ZIP to a folder such as `C:\BuddyGarage`.
2. Open PowerShell in that folder.
3. Create and activate a virtual environment:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, use Command Prompt instead:

```bat
.venv\Scripts\activate.bat
```

Or run without activation using `.venv\Scripts\python.exe -m pip install -r requirements.txt` and `.venv\Scripts\python.exe -m flask --app app init-db`.

4. Install packages and initialize:

```powershell
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m flask --app app init-db
python -m flask --app app run --host 0.0.0.0 --port 5000
```

5. Open `http://127.0.0.1:5000` on the garage computer. Other devices on the same Wi-Fi can use `http://COMPUTER-LAN-IP:5000` after allowing the app through Windows Firewall.

Default first-run login: `admin` / `ChangeMe123!`. Change the password and secret key before entering real data. Do not expose the development server directly to the public internet.

## Automatic daily database backup
1. Start the app once and make sure `.venv` is created and dependencies are installed.
2. Double-click `setup_daily_backup.bat` (run as Administrator if Windows asks).
3. Windows Task Scheduler will run `backup_daily.bat` every day at 2:00 AM.
4. Backups are saved in `instance\backups` by default. To use a OneDrive/Google Drive-synced folder, set `BACKUP_DIR` in `.env` to that folder.
5. The app retains the latest 30 backup files. Use `remove_daily_backup.bat` to remove the scheduled task.

You can also create a backup immediately from Reports / Backup or run `.venv\Scripts\python.exe -m flask --app app backup-db` in the project folder.

## Important limitations before live commercial use
- Role accounts are present, but fine-grained route permissions and per-action approval workflows still need hardening before production.
- GST rate and supply type are entered by the operator. This build calculates CGST/SGST for intra-state and IGST for inter-state invoices, but does not automate HSN/SAC classification, place-of-supply determination, e-invoicing, e-way bills, GSTR filing or statutory validation. Have a qualified accountant verify the tax setup before issuing real tax invoices.
- WhatsApp sharing opens WhatsApp with a prefilled message and PDF URL. The recipient must be able to reach the app's public HTTPS address; localhost/private LAN links will not work outside that network. No WhatsApp Business API message is sent automatically.
- Invoice product lines deduct inventory. Manual service lines do not. Avoid editing or deleting invoices directly in the database; reversal workflows should be added before production.
- Use HTTPS, CSRF protection, password reset/change, database migrations, tested restore procedures, backups off the device, and production WSGI hosting before real customer data.
- SQLite is suitable for a small single-site deployment. For multiple simultaneous users across devices, plan a migration to MySQL/PostgreSQL and deploy behind a production server.
