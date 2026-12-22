(function runGame({copy,data,months,release,ar}) {
  const $=id=>document.getElementById(id);
  const round=$('round');
  const cases=Array.from(round.querySelectorAll('.game-case'));
  const controls=$('start-controls');
  const clock=$('clock');
  const pause=$('pause');
  const next=$('next');
  const status=$('game-status');
  const feedback=$('game-feedback');
  let current, score, timed, deadline, timer, remaining, paused;
  function clearTimer() { clearInterval(timer); }
  function showCase() {
    cases.forEach((panel,i)=>{
      panel.hidden=i!==current;
      panel.querySelectorAll('input').forEach(input=>{input.disabled=i!==current;});
    });
    round.hidden=false;
    next.hidden=true;
    cases[current].querySelector('h2').focus();
  }
  function finish(expired) {
    clearTimer();
    round.hidden=next.hidden=pause.hidden=true;
    const success=!expired && score>=(release?8:5);
    status.textContent=(expired?copy.timeout+' ':'')+(success?copy.win:copy.loss)+' '+copy.score+' · '+score+'/'+(release?9:6);
    $('start').textContent=copy.retry;
    controls.hidden=false;
    $('start').focus();
  }
  function tick() {
    remaining=Math.max(0,deadline-performance.now());
    clock.textContent=copy.time+' · '+Math.ceil(remaining/1000)+' ثانية';
    if (!remaining) { if (round.hidden) finish(true); else grade(true); }
  }
  function start(useTimer) {
    clearTimer();
    timed=useTimer;
    current=score=0;
    paused=false;
    round.inert=next.inert=false;
    remaining=(release?80:90)*1000;
    controls.hidden=true;
    clock.hidden=pause.hidden=!timed;
    pause.textContent=copy.pause;
    status.textContent='';
    feedback.replaceChildren();
    round.reset();
    showCase();
    if (timed) {
      deadline=performance.now()+remaining;
      tick();
      timer=setInterval(tick,125);
    }
  }
  function addRow(list, text, style) {
    const li=document.createElement('li');
    li.textContent=text;
    if (style) li.className=style;
    list.append(li);
  }
  function grade(expired) {
    const item=data[current];
    const list=document.createElement('ul');
    const heading=document.createElement('h3');
    heading.textContent=copy.case+' '+(current+1)+' · '+item.id;
    heading.dir='auto';
    feedback.append(heading,list);
    const form=new FormData(round);
    if (release) {
      const selected=form.getAll('links').map(Number);
      item.choices.forEach(([id,label],i)=>{
        const affected=item.answers.includes(i);
        const picked=selected.includes(i);
        if (!expired && affected===picked) score++;
        addRow(list,'\u2066'+id+'\u2069 · '+label+' · '+(affected?copy.affected:copy.unrelated)+' · '+(picked?copy.picked:copy.left),affected?'affected':'unrelated');
      });
      addRow(list,copy.gap+' · '+item.gap,'gap');
    } else {
      const money=values=>'\u2066USD '+values.map(n=>n.toLocaleString('en-US')).join(' / ')+'\u2069';
      const month=form.get('month');
      const balances=form.get('balances');
      if (!expired) score+=Number(month!==null && +month===item.to)+Number(balances!==null && +balances===item.correctIndex);
      addRow(list,copy.month+' · '+copy.picked+': '+(months[month]??copy.empty)+' · '+copy.correct+': '+months[item.to]);
      addRow(list,copy.balances+' · '+copy.picked+': '+(balances===null?copy.empty:money(item.options[balances]))+' · '+copy.correct+': '+money(item.options[item.correctIndex]));
      addRow(list,(ar?'ينتقل النقص إلى الأشهر التالية حتى تحصيل الدفعة، فيعود الرصيد إلى قيمته الأصلية.':'Carry the subtraction forward until the receipt month. Posting the same amount there brings closing cash back to baseline.'));
    }
    round.hidden=true;
    if (expired || current===data.length-1) finish(expired);
    else {
      if (timed) { pause.hidden=false; }
      status.textContent=copy.score+' · '+score;
      next.hidden=false;
      next.focus();
    }
  }
  function togglePause() {
    if (!timed || pause.hidden) return;
    if (!paused) {
      remaining=Math.max(0,deadline-performance.now());
      if (!remaining) { tick(); return; }
      clearTimer();
      paused=true;
      pause.textContent=copy.resume;
      round.inert=true;
      next.inert=true;
    } else {
      paused=false;
      round.inert=false;
      next.inert=false;
      pause.textContent=copy.pause;
      deadline=performance.now()+remaining;
      tick();
      timer=setInterval(tick,125);
    }
  }
  $('start').onclick=()=>start(true);
  $('practice').onclick=()=>start(false);
  pause.onclick=togglePause;
  round.onsubmit=event=>{
    event.preventDefault();
    if (timed && performance.now()>=deadline) tick();
    else grade(false);
  };
  next.onclick=()=>{current++;showCase();};
  controls.hidden=false;
})({"copy":{"title":"من شهر إلى آخر","start":"ابدأ الجولة","practice":"تدرّب بلا مؤقّت","instruction":"انقل التحصيل إلى شهره الجديد، ثم راجع الأرصدة الختامية.","submit":"سجّل التحصيل","time":"الوقت المتبقي","retry":"العب مرة أخرى","win":"طابقت الأرصدة بعد تغيير مواعيد التحصيل.","loss":"راجع الشهر والأرصدة.","timeout":"انتهى الوقت.","score":"النتيجة","case":"الحالة","next":"الحالة التالية","affected":"متأثر","unrelated":"غير مرتبط","gap":"فجوة في التغطية","picked":"اخترت","left":"لم تختر هذا الرابط","correct":"المتوقّع","month":"شهر التحصيل المعدّل","balances":"أرصدة نهاية الشهر بالترتيب","baseline":"أرصدة نهاية الشهر قبل التعديل بالدولار","term":"الشرط المؤكّد","empty":"لا اختيار","pause":"أوقف الجولة مؤقتًا","resume":"استأنف الجولة"},"data":[{"id":"INV-201","amount":4000,"sourceMonthIndex":0,"to":1,"days":"30 → 60","base":[10000,11000,12000],"correctIndex":1,"options":[[10000,11000,12000],[6000,11000,12000],[6000,7000,8000]]},{"id":"INV-202","amount":3000,"sourceMonthIndex":0,"to":2,"days":"30 → 90","base":[9000,8000,13000],"correctIndex":2,"options":[[9000,8000,13000],[6000,5000,10000],[6000,5000,13000]]},{"id":"INV-203","amount":2000,"sourceMonthIndex":1,"to":2,"days":"60 → 90","base":[6000,12500,10500],"correctIndex":0,"options":[[6000,10500,10500],[6000,12500,10500],[6000,10500,8500]]}],"months":["مايو","يونيو","يوليو"],"release":false,"ar":true});