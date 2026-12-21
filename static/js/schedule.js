(() => {
  const $ = id => document.getElementById(id);
  const dialog = $('schedule'), due = $('due'), days = $('days');
  const hours = $('hour'), minutes = $('minute');
  const periods = [...dialog.querySelectorAll('[data-period]')];
  const shortcuts = [...dialog.querySelectorAll('[data-hour]')];
  const pad = n => String(n).padStart(2, '0');
  // UTC is only a calendar grid. Submit a Sydney wall time for server-side DST validation.
  const sydney = new Intl.DateTimeFormat('en-AU', {
    timeZone:'Australia/Sydney', year:'numeric', month:'2-digit', day:'2-digit',
    hour:'2-digit', minute:'2-digit', hourCycle:'h23'
  });
  function sydneyNow() {
    const parts = Object.fromEntries(sydney.formatToParts().map(p => [p.type,p.value]));
    return parts.year+'-'+parts.month+'-'+parts.day+'T'+parts.hour+':'+parts.minute;
  }
  const dateKey = date => date.toISOString().slice(0,10);
  const display = (date, options) => date.toLocaleDateString('en-AU', {timeZone:'UTC', ...options});
  const shortDate = date => display(date, {weekday:'short', day:'numeric', month:'short', year:'numeric'});
  const day = 86400000;
  let selected, month, period;

  function calendar(focus) {
    const first = sydneyNow().slice(0,10);
    const year = month.getUTCFullYear(), index = month.getUTCMonth();
    const offset = (month.getUTCDay()+6)%7;
    const length = new Date(Date.UTC(year,index+1,0)).getUTCDate();
    $('monthLabel').textContent = display(month, {month:'long',year:'numeric'});
    $('prevMonth').disabled = dateKey(month) <= first;
    days.replaceChildren();
    for (let i=1; i<=length; i++) {
      const date = new Date(Date.UTC(year,index,i)), key = dateKey(date);
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = i;
      button.dataset.date = key;
      button.disabled = key < first;
      button.setAttribute('aria-label', shortDate(date));
      button.setAttribute('aria-pressed', String(key===selected));
      if (key===first) button.setAttribute('aria-current','date');
      if (i===1) button.style.gridColumnStart = offset+1;
      button.tabIndex = -1;
      days.append(button);
    }
    const active = days.querySelector('[data-date="'+(focus || selected)+'"]') || days.querySelector(':enabled');
    if (active) {
      active.tabIndex = 0;
      if (focus) active.focus();
    }
    $('selectedDate').textContent = shortDate(new Date(selected));
  }

  function showMonth(date, focus) {
    month = new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), 1));
    calendar(focus);
  }
  $('prevMonth').onclick = () => showMonth(new Date(+month-day));
  $('nextMonth').onclick = () => showMonth(new Date(+month+31*day));
  days.onclick = e => {
    if (!e.target.dataset.date) return;
    selected = e.target.dataset.date;
    $('scheduleError').textContent = '';
    calendar(selected);
  };
  days.onkeydown = e => {
    const delta = {ArrowLeft:-1, ArrowRight:1, ArrowUp:-7, ArrowDown:7}[e.key];
    if (!delta) return;
    e.preventDefault();
    const date = new Date(Date.parse(e.target.dataset.date)+day*delta);
    if (dateKey(date)>=sydneyNow().slice(0,10)) showMonth(date, dateKey(date));
  };

  const hour24 = () => +hours.value%12 + (period==='PM'?12:0);
  function refreshTime() {
    $('scheduleError').textContent = '';
    periods.forEach(b => b.setAttribute('aria-pressed', String(b.dataset.period===period)));
    shortcuts.forEach(b => b.setAttribute('aria-pressed', String(+b.dataset.hour===hour24() && minutes.value==='00')));
  }
  function setTime(h, m) {
    hours.value = pad(h%12 || 12);
    minutes.value = pad(m);
    period = h>=12?'PM':'AM';
    refreshTime();
  }
  periods.forEach(b => b.onclick = () => { period=b.dataset.period; refreshTime(); });
  shortcuts.forEach(b => b.onclick = () => setTime(+b.dataset.hour,0));
  for (const field of [hours,minutes]) {
    field.onfocus = () => field.select();
    field.oninput = () => { field.value=field.value.replace(/\D/g,''); refreshTime(); };
    field.onblur = () => { if (field.value) field.value=pad(field.value); refreshTime(); };
    field.onkeydown = e => {
      if (e.key!=='ArrowUp' && e.key!=='ArrowDown') return;
      e.preventDefault();
      const low = field===hours?1:0, range = field===hours?12:60;
      field.value = pad(low+(+field.value-low+range+(e.key==='ArrowUp'?1:-1))%range);
      refreshTime();
    };
  }

  function openPicker(timeFirst) {
    const now = sydneyNow();
    const initial = due.value>now ? due.value : dateKey(new Date(Date.parse(now.slice(0,10))+day))+'T18:00';
    selected = initial.slice(0,10);
    setTime(+initial.slice(11,13), +initial.slice(14));
    showMonth(new Date(selected));
    dialog.showModal();
    (timeFirst ? hours : days.querySelector('[aria-pressed=true]')).focus();
  }
  $('pickDate').onclick = () => openPicker(false);
  $('pickTime').onclick = () => openPicker(true);
  $('cancelSchedule').onclick = $('closeSchedule').onclick = () => dialog.close();
  $('scheduleForm').onsubmit = e => {
    e.preventDefault();
    if (+hours.value<1 || +hours.value>12 || +minutes.value>59) {
      $('scheduleError').textContent = 'Use hours from 1 to 12 and minutes from 00 to 59.';
      return;
    }
    const value = selected+'T'+pad(hour24())+':'+pad(minutes.value);
    if (value<=sydneyNow()) {
      $('scheduleError').textContent = 'Choose a future date and time in Sydney.';
      return;
    }
    due.value = value;
    $('dateLabel').textContent = shortDate(new Date(selected));
    $('timeLabel').textContent = +hours.value+':'+pad(minutes.value)+' '+period.toLowerCase();
    due.dispatchEvent(new Event('input', {bubbles:true}));
    dialog.close();
  };
})();
