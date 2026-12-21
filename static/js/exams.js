(() => {
  const $ = id => document.getElementById(id);
  const rows = [...document.querySelectorAll('.weight')];
  const modes = [...document.querySelectorAll('[data-mode]')];
  const balance = Number(document.querySelector('.credits-left').textContent);
  let current, version = 0, pending, timer;
  const now = () => Date.now()/1000;
  function error(message) {
    $('error').hidden = !message;
    $('error').textContent = message || '';
  }
  async function request(path, data, method='POST') {
    const r = await fetch('/exams'+path, {method, headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)});
    const result = await r.json();
    if (!r.ok) throw Error(typeof result.detail==='string' ? result.detail : result.detail?.[0]?.msg?.replace(/^Value error, /,'') || 'Check the question counts, time and percentages.');
    return result;
  }
  function mode(m) {
    modes.forEach(b => b.setAttribute('aria-pressed', String(b.dataset.mode===m)));
    for (const k of ['akt','kfp']) {
      $(k).disabled = m!=='both' && m!==k;
      if ($(k).disabled) $(k).value=0;
      else if (!Number($(k).value)) $(k).value=2;
      $(k).min=m==='both'?1:0;
    }
  }
  // Percentages are chosen from a list in steps of 5. A saved plan may hold another value, so add it to the list.
  function setPercent(row, value) {
    const box=row.querySelector('.pct');
    if (![...box.options].some(o=>+o.value===value)) box.add(new Option(value+'%', value));
    box.value=value;
  }
  function distribute() {
    // as even as the 5% steps allow, for example 35, 35 and 30
    const live = rows.filter(r=>!r.closest('details')), steps=20;
    rows.forEach((r,i)=>setPercent(r, i<live.length ? 5*(Math.floor(steps/live.length)+(i<steps%live.length?1:0)) : 0));
  }
  function plan() {
    return {akt:+$('akt').value,kfp:+$('kfp').value,minutes:+$('minutes').value,
      weights:Object.fromEntries(rows.map(r=>[r.dataset.id,+r.querySelector('.pct').value])),
      due:$('when').value==='later'?$('due').value || 0:0};
  }
  function update() {
    error('');
    const id=++version, p=plan(), n=p.akt+p.kfp;
    current=null;
    const later=$('when').value==='later';
    $('dateField').hidden=!later;
    $('zone').textContent='Sydney time · The timer starts when you begin.';
    const total=Object.values(p.weights).reduce((a,b)=>a+b,0);
    $('total').textContent=n+' question'+(n===1?'':'s');
    $('mix').textContent=p.akt+' AKT · '+p.kfp+' KFP · '+p.minutes+' min';
    $('percent').textContent=total+'% allocated';
    document.querySelector('.bar i').style.width=Math.min(100,Math.max(0,total))+'%';
    $('create').disabled=true;
    $('breakdown').replaceChildren();
    $('price').textContent='—';
    rows.forEach(r=>r.querySelector('output').textContent='—');
    $('notice').textContent=total!==100?'Adjust subject percentages to total 100%.':!n?'Add at least one question.':'';
    clearTimeout(timer);
    if (total!==100 || !n) return;
    timer=setTimeout(async()=>{
      try {
        const result=await request('/preview',p);
        if(id!==version) return;
        if(result.display) $('zone').textContent=result.display+' · The timer starts when you begin.';
        for(const row of rows) {
          const count=result.counts[row.dataset.id]||0;
          row.querySelector('output').textContent=count+' Q';
          if (!p.weights[row.dataset.id]) continue;
          const line=document.createElement('div');
          line.textContent=row.querySelector('label').firstChild.textContent+' · '+p.weights[row.dataset.id]+'% → '+count+' Q';
          $('breakdown').append(line);
        }
        const limited=result.issues.length>0 || result.cost>balance;
        $('price').textContent=result.cost+' demo credits';
        $('notice').textContent=[...result.issues, result.cost>balance?'This exceeds your balance.':'',
          limited?'Save a plan or reduce the paper to start.':'',
          later && !(result.due>now())?'Choose a future Sydney date and time.':''].filter(Boolean).join(' ');
        $('create').textContent=later?'Schedule paper':limited||$('when').value==='save'?'Save plan':'Review and start';
        $('create').disabled=later && !(result.due>now()) || !$('builder').checkValidity();
        current={p,cost:result.cost,start:!limited && $('when').value==='now'};
      } catch(e) { if(id===version) $('notice').textContent=e.message; }
    },120);
  }
  modes.forEach(b=>b.onclick=()=>{mode(b.dataset.mode);$('size').value='custom';update();});
  $('size').onchange=()=>{
    const m=$('size').value;
    if(m!=='custom'){mode(m);$(m).value=m==='akt'?150:70;$('minutes').value=240;}
    update();
  };
  $('builder').onchange=$('builder').oninput=e=>{
    if(['akt','kfp'].includes(e.target.id)) $('size').value='custom';
    update();
  };
  $('even').onclick=()=>{distribute();update();};
  function confirmStart(cost,action) {
    if (cost > balance) return error('Insufficient credits.');
    $('charge').textContent='Use '+cost+' demo credits? Your balance will change from '+balance+' to '+(balance-cost)+'.';
    pending=action;
    $('confirm').showModal();
  }
  async function start(key) {
    const r=await request('/'+key+'/start');
    location.assign(r.url);
  }
  $('back').onclick=()=>$('confirm').close();
  $('begin').onclick=async()=>{
    $('begin').disabled=true;
    try { await pending(); }
    catch(e){$('confirm').close();error(e.message);$('begin').disabled=false;}
  };
  $('builder').onsubmit=async e=>{
    e.preventDefault();
    if(!current || $('create').disabled) return;
    const {p,cost,start:immediate}=current;
    if(immediate) return confirmStart(cost, async()=>{
      const paper=await request('',p);
      await start(paper.id);
    });
    $('create').disabled=true;
    try {await request('',p);location.hash='papers';location.reload();}
    catch(e){error(e.message);$('create').disabled=false;}
  };
  document.querySelectorAll('.saved').forEach(row=>{
    const key=row.dataset.key, remove=row.querySelector('[data-remove]'), begin=row.querySelector('[data-start]');
    const copy=row.querySelector('[data-copy]');
    copy.onclick=()=>{
      const p=JSON.parse(copy.dataset.copy);
      mode(p.akt && p.kfp?'both':p.akt?'akt':'kfp');
      ['akt','kfp','minutes'].forEach(k=>$(k).value=p[k]);
      $('size').value='custom';$('when').value='now';
      rows.forEach(r=>setPercent(r, p.weights[r.dataset.id]||0));
      update();window.scrollTo(0,0);
    };
    if(!begin) return;
    remove.onclick=async()=>{
      if(!confirm('Remove this paper from your plans?'))return;
      try{await request('/'+key,undefined,'DELETE');location.reload();}catch(e){error(e.message);}
    };
    begin.onclick=()=>confirmStart(+begin.dataset.start,()=>start(key));
  });
  function refresh() {
    document.querySelectorAll('[data-start]').forEach(b=>{
      b.disabled=+b.dataset.due>now() || +b.dataset.start>balance;
      b.textContent=+b.dataset.due>now()?'Scheduled':+b.dataset.start>balance?'Insufficient credits':'Start · '+b.dataset.start+' credits';
    });
    document.querySelectorAll('[data-end]').forEach(a=>{if(+a.dataset.end<=now())a.textContent='Review';});
  }
  refresh();setInterval(refresh,1000);
  mode('both');distribute();update();
})();
