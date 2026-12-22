(() => {
  const $ = id => document.getElementById('david-'+id);
  const dialog = document.getElementById('david'), toggle = $('toggle');
  const input = $('query'), mic = $('mic'), send = $('send'), log = $('log');
  const scroll = dialog.querySelector('.david-scroll');
  const topics = dialog.querySelectorAll('.david-topics button');
  const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
  let recording = null, busy = false, conversation = null;

  function update() {
    send.disabled = busy || !!recording || !input.value.trim();
    topics.forEach(button => button.disabled = busy || !!recording);
    mic.disabled = busy;
    input.readOnly = !!recording;
    mic.setAttribute('aria-pressed', String(!!recording));
    mic.title = recording ? 'Stop dictation' : 'Dictate a study topic';
    mic.setAttribute('aria-label',mic.title);
    input.style.height = 'auto';
    input.style.height = Math.min(input.scrollHeight,96)+'px';
    input.style.overflowY = input.scrollHeight>96 ? 'auto' : 'hidden';
  }
  function status(text) {
    $('status').textContent = text;
    scroll.scrollTop = scroll.scrollHeight;
  }
  function close() {
    if (recording) {
      recording.abort();
      recording = null;
      status('');
    }
    dialog.close();
    toggle.setAttribute('aria-expanded','false');
    toggle.focus({preventScroll:true});
  }
  toggle.onclick = () => {
    if (dialog.open) return close();
    toggle.setAttribute('aria-expanded','true');
    dialog.show();
    update();
    input.focus({preventScroll:true});
  };
  $('close').onclick = close;
  dialog.onkeydown = e => {
    e.stopPropagation();
    if (e.key==='Escape') close();
  };
  document.addEventListener('pointerdown', e => {
    if (dialog.open && !dialog.contains(e.target) && !toggle.contains(e.target)) close();
  });
  input.oninput = update;
  input.onkeydown = e => {
    if (e.key==='Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      if (!send.disabled) $('form').requestSubmit();
    }
  };
  function add(parent, tag, text, className) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    node.textContent = text;
    parent.append(node);
    return node;
  }
  async function search(query) {
    if (busy || recording || !query) return;
    busy = true;
    if (input.value.trim()===query) input.value = '';
    update();
    add(log,'p',query,'david-question');
    status('David is typing…');
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 24000);
    try {
      const response = await fetch('/api/david', {
        method:'POST', headers:{'Content-Type':'application/json'},
        body:JSON.stringify({query,conversation}), signal:controller.signal
      });
      const data = await response.json();
      if (!response.ok) {
        add(log,'p',typeof data.detail==='string' ? data.detail : 'Try a shorter study topic.');
        return;
      }
      conversation = data.conversation;
      const reply = document.createElement('div');
      add(reply,'p',data.message);
      for (const source of data.links) {
        const link = add(reply,'a','','david-source');
        link.href = source.url;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        add(link,'span',source.publisher);
        add(link,'strong',source.title);
      }
      log.append(reply);
    } catch {
      add(log,'p','I couldn’t connect. Please try again.');
    } finally {
      clearTimeout(timeout);
      busy = false;
      update();
      status('');
      while (log.children.length>30) log.firstElementChild.remove();
      if (log.lastElementChild.clientHeight > scroll.clientHeight) {
        scroll.scrollTop += log.lastElementChild.getBoundingClientRect().top - scroll.getBoundingClientRect().top;
      }
    }
  }
  $('form').onsubmit = e => { e.preventDefault(); search(input.value.trim()); };
  topics.forEach(button => button.onclick = () => search(button.textContent));

  mic.onclick = () => {
    if (recording) return recording.stop();
    if (!Speech || !window.isSecureContext) {
      status('Dictation needs a supported browser and a secure connection. You can type instead.');
      return;
    }
    const prefix = input.value.trim();
    const speech = recording = new Speech();
    speech.lang = 'en-AU';
    speech.interimResults = true;
    speech.continuous = false;
    let error = '';
    speech.onresult = e => {
      if (recording!==speech) return;
      const text = Array.from(e.results,r => r[0].transcript).join(' ');
      input.value = [prefix,text].filter(Boolean).join(' ').slice(0,input.maxLength);
      update();
    };
    function finish() {
      if (recording!==speech) return;
      recording = null;
      update();
      status(error || 'Check your text before sending.');
      if (dialog.open) input.focus({preventScroll:true});
    }
    speech.onerror = e => {
      error = e.error==='not-allowed' ? 'Microphone access was blocked. Allow access or type your topic.' :
        'Dictation didn’t work. Try again or type your topic.';
      finish();
    };
    speech.onend = finish;
    update();
    status('Listening… Tap the microphone to stop.');
    try { speech.start(); } catch { speech.onerror({}); }
  };
})();
