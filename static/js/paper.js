(() => {
  const $=id=>document.getElementById(id);
  const root=$('attempt'), done=root.dataset.finished==='1';
  const cards=[...root.querySelectorAll('.question')], steps=[...root.querySelectorAll('[data-step]')];
  const selected=c=>[...c.querySelectorAll('input:checked')].map(i=>i.value);
  const full=c=>selected(c).length===+c.dataset.max;
  let current=0, since=Date.now(), end=since+1000*Number(root.dataset.remaining);
  let queue=Promise.resolve(), submitting=false;
  const unsaved=new Set();
  function update() {
    cards.forEach((c,i)=>{
      c.hidden=i!==current;
      steps[i].setAttribute('aria-current',i===current?'step':'false');
      if(i!==current) steps[i].removeAttribute('aria-current');
      steps[i].classList.toggle('filled',!done && full(c));
      if(!done && +c.dataset.max>1) c.querySelectorAll('input').forEach(x=>x.disabled=!x.checked && full(c));
    });
    $('prev').disabled=current===0;
    $('next').textContent=current===cards.length-1?(done?'My papers':'Submit exam'):'Next question';
    $('status').textContent=done ? 'Question '+(current+1)+' of '+cards.length : cards.filter(full).length+' of '+cards.length+' complete'+(unsaved.size?' · Saving…':' · Saved');
  }
  function fail(e) {
    $('error').hidden=false;
    $('error').textContent=e.message;
  }
  async function post(path,data) {
    const r=await fetch(location.pathname+'/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
    if(r.status===401){location.reload();throw Error('Sign in again.');}
    if(!r.ok)throw Error('Could not save. Check your connection and retry.');
    return r.json();
  }
  function save(c) {
    if(done || submitting)return;
    const now=Date.now();
    if (c===cards[current]) {
      c.dataset.seconds=Number(c.dataset.seconds)+(now-since)/1000;
      since=now;
    }
    const data={question:c.dataset.id,choices:selected(c),seconds:Math.floor(+c.dataset.seconds)};
    const token=Symbol();
    c.latest=token;
    unsaved.add(c);
    update();
    queue=queue.then(async()=>{
      const result=await post('answer',data);
      end=Math.min(end,Date.now()+1000*result.remaining);
      if(c.latest===token)unsaved.delete(c);
      if(!unsaved.size)$('error').hidden=true;
      update();
    }).catch(fail);
  }
  function show(i) {
    if(i<0 || i>=cards.length || submitting)return;
    save(cards[current]);
    current=i;
    update();window.scrollTo(0,0);
  }
  async function finish(expired=false) {
    if(submitting)return;
    if(!expired) {
      const left=cards.filter(c=>!full(c)).length;
      if(!confirm((left?left+' incomplete. ':'')+'Submit your paper for marking?'))return;
      unsaved.forEach(c=>{ if(c!==cards[current]) save(c); });
      save(cards[current]);
    }
    submitting=true;
    root.inert=true;
    await queue;
    try {
      if(unsaved.size && Date.now()<end)throw Error('Some answers were not saved. Check your connection and submit again.');
      await post('finish');
      location.reload();
    } catch(e) {
      submitting=false;
      root.inert=Date.now()>=end;
      fail(e);
    }
  }
  steps.forEach((b,i)=>b.onclick=()=>show(i));
  $('prev').onclick=()=>show(current-1);
  $('next').onclick=()=>{
    if(current<cards.length-1)show(current+1);
    else if(done)location.assign('/exams#papers');
    else finish();
  };
  update();
  if(done)return;
  cards.forEach(c=>c.onchange=()=>save(c));
  $('finish').onclick=()=>finish();
  window.addEventListener('online',()=>{if(Date.now()<end)unsaved.forEach(save);});
  window.addEventListener('beforeunload',e=>{if(!submitting && unsaved.size){e.preventDefault();e.returnValue='';}});
  function tick(){
    const seconds=Math.max(0,Math.ceil((end-Date.now())/1000));
    $('countdown').textContent=Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0')+' left';
    if(!seconds)finish(true);
  }
  tick();setInterval(tick,1000);
})();
