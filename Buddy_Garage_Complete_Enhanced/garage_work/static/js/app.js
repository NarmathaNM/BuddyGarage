document.addEventListener('DOMContentLoaded',()=>{
 const add=document.getElementById('add-row'),items=document.getElementById('items');
 if(add&&items){add.addEventListener('click',()=>{const first=items.querySelector('.invoice-row');const row=first.cloneNode(true);row.querySelectorAll('input').forEach(x=>{if(x.name==='quantity[]')x.value='1';else x.value='';});row.querySelectorAll('select').forEach(x=>x.selectedIndex=0);items.appendChild(row);});
 items.addEventListener('click',e=>{if(e.target.classList.contains('remove-row')){const rows=items.querySelectorAll('.invoice-row');if(rows.length>1)e.target.closest('.invoice-row').remove();}});
 items.addEventListener('change',e=>{if(e.target.classList.contains('product-select')){const opt=e.target.selectedOptions[0],row=e.target.closest('.invoice-row');if(opt.value){row.querySelector('[name="description[]"]').value=opt.dataset.name;row.querySelector('[name="unit_price[]"]').value=opt.dataset.price;row.querySelector('[name="quantity[]"]').max=opt.dataset.stock;}}});}
});
