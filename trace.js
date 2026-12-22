'use strict';
(() => {
  const ar=document.documentElement.lang==='ar';
  const L=(en,a)=>ar?a:en;
  const byId=id=>document.getElementById(id);
  const product='amendcash';
  const menu=byId('menu');
  if(menu){
    const nav=byId('navlinks');
    const setMenu=open=>{
      menu.setAttribute('aria-expanded',String(open));
      nav.classList.toggle('open',open);
    };
    menu.onclick=()=>setMenu(!nav.classList.contains('open'));
    nav.onclick=()=>setMenu(false);
    document.addEventListener('keydown',e=>{
      if(e.key==='Escape' && nav.classList.contains('open')){setMenu(false);menu.focus()}
    });
    document.addEventListener('click',e=>{if(!e.target.closest('.mast')) setMenu(false)});
    document.addEventListener('focusin',e=>{if(!e.target.closest('.mast')) setMenu(false)});
  }
  const motion=matchMedia('(prefers-reduced-motion: reduce)');
  const art=document.querySelector('.calendar');
  if(art){
    byId('replay').onclick=()=>{
      if(motion.matches) return;
      art.classList.remove('animate');
      void art.getBoundingClientRect();
      art.classList.add('animate');
    };
    art.classList.add('animate');
  }
  const state=confirmed=>{
    byId('apply').setAttribute('aria-pressed',String(confirmed));
    byId('pending').setAttribute('aria-pressed',String(!confirmed));
    byId('cash-outcome').hidden=!confirmed;
    byId('ready-note').hidden=confirmed;
    byId('demo-status').textContent=confirmed?
      L('Confirmed. May closes at $6,000 and June at $18,000.','تم التأكيد. رصيد نهاية مايو 6,000 دولار ورصيد نهاية يونيو 18,000 دولار.'):
      L('Needs review. Confirm the payment change before calculating cash balances.','الحالة قيد المراجعة. أكّد تغيير موعد التحصيل أولًا لحساب الأرصدة.');
  };
  byId('apply').onclick=()=>state(true);
  byId('pending').onclick=()=>state(false);
  byId('states').hidden=false;

  const section=byId('checklist');
  const checks=Array.from(section.querySelectorAll('input[type=checkbox]'));
  const fields=Array.from(section.querySelectorAll('input[type=text]'));
  const preview=byId('card-preview');
  const cardStatus=byId('card-status');
  const key=product+'-review-card-v1';
  function update() {
    preview.value=[L('Practice sample','مثال للتدرّب'), ...checks.map(box=>(box.checked?'[x] ':'[ ] ')+box.nextElementSibling.textContent),
      ...fields.filter(field=>field.value.trim()).map(field=>field.parentElement.firstChild.textContent+' · '+field.value.trim())].join('\n');
  }
  try {
    const saved=JSON.parse(localStorage.getItem(key));
    if (saved && Array.isArray(saved.checks) && Array.isArray(saved.fields)) {
      checks.forEach((box,i)=>{box.checked=saved.checks[i]===true;});
      fields.forEach((field,i)=>{field.value=String(saved.fields[i]??'').slice(0,100);});
    }
  } catch {}
  section.addEventListener('input',update);
  byId('save-card').onclick=()=>{
    try {
      localStorage.setItem(key,JSON.stringify({checks:checks.map(box=>box.checked),fields:fields.map(field=>field.value)}));
      cardStatus.textContent=L('Saved on this device.','حُفظت على هذا الجهاز.');
    } catch { cardStatus.textContent=L('Saving is unavailable. You can download the text card.','يتعذّر الحفظ. يمكنك تنزيل البطاقة النصية.'); }
  };
  byId('delete-card').onclick=()=>{
    try {
      localStorage.removeItem(key);
      checks.forEach(box=>{box.checked=false;});
      fields.forEach(field=>{field.value='';});
      update();
      cardStatus.textContent=L('Saved card deleted.','حُذفت البطاقة المحفوظة.');
    } catch { cardStatus.textContent=L('This browser blocked access to saved cards.','حظر المتصفح الوصول إلى البطاقات المحفوظة.'); }
  };
  byId('export-card').onclick=()=>{
    const url=URL.createObjectURL(new Blob([preview.value],{type:'text/plain;charset=utf-8'}));
    const link=document.createElement('a');
    link.href=url;
    link.download=product+'-practice.txt';
    link.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  };
  update();
  byId('card-tools').hidden=false;
})();
