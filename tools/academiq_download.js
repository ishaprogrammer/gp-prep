// GP Prep - AcademiQ answer-slide downloader.
// Paste into the DevTools Console on any academiq.com.au page while logged in.
// A panel appears top-right: 1) Choose folder (pick gp-prep-samples)  2) Start.
// Saves to  AKT/<file>.pdf | KFP/<file>.pdf, or AKT/<Topic>/<file>.pdf when the quiz is named after a topic.
// Skips every question whose 4-digit ID is already in the folder, and quizzes listed in _done_quizzes_v2.json.
// Only 'Completed' attempts are used (Incomplete ones are skipped). Per-quiz counts go to _quiz_log.json.
// Stops by itself after SETTINGS.maxQuizzesPerRun quizzes, or as soon as the site refuses (403 / 429 / login lost).
(() => {
  const SETTINGS = { pause: 1500, maxQuizzesPerRun: 100, responseTimeout: 25000, pageTimeout: 45000 };
  const TOPIC = /\b(urolog|nephrolog|neurolog|respirat|asthma|copd|lung|heart|cardi|cancer|oncolog|women|gynae|obstet|medicolegal|derm|skin|musculo|msk|orthop|endocrin|diabet|thyroid|ent\b|ear\b|eye|ophthal|abdom|gastro|ecg|renal|kidney|rheumat|first nations|aborig|paediat|child|mental|psych|emergency|accident|sexual|travel|infect|haemat|blood|geriat|aged|palliat|pharmac)/i;

  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const log = (...a) => console.log('%c[GP]', 'color:#0f766e;font-weight:bold', ...a);
  const textOf = el => ((el && (el.innerText || el.textContent)) || '').replace(/\s+/g, ' ').trim();
  const safe = s => s.replace(/[<>:"/\\|?*\x00-\x1f]/g, '_').replace(/\s+/g, ' ').trim();

  let root = null, win = null, listIncomplete = false, stopped = false, refused = null, unauthorisedInARow = 0;
  const have = new Set();
  let doneQuizzes = [];
  const stats = { quizzes: 0, saved: 0, skipped: 0, failed: 0 };

  // ---------- panel ----------
  const panel = document.createElement('div');
  panel.style.cssText = 'position:fixed;top:12px;right:12px;z-index:2147483647;background:#13304d;color:#fff;padding:14px 16px;border-radius:10px;font:13px system-ui,sans-serif;width:330px;box-shadow:0 6px 24px rgba(0,0,0,.35)';
  panel.innerHTML = '<div style="font-weight:700;font-size:14px">GP Prep downloader</div>' +
    '<div id="gpStatus" style="margin:8px 0 10px;color:#c9d6e3;line-height:1.4">Step 1: choose your gp-prep-samples folder.</div>' +
    '<div id="gpStats" style="margin-bottom:10px;color:#8fd5cb"></div>' +
    '<button id="gpPick">1. Choose folder</button> <button id="gpStart" disabled>2. Start</button> <button id="gpStop" disabled>Stop</button>';
  panel.querySelectorAll('button').forEach(b => b.style.cssText = 'background:#0f766e;color:#fff;border:0;border-radius:6px;padding:6px 10px;cursor:pointer;font:inherit');
  document.body.appendChild(panel);
  const $ = id => panel.querySelector('#' + id);
  const status = t => { $('gpStatus').textContent = t; log(t); };
  const showStats = () => { $('gpStats').textContent = `Quizzes ${stats.quizzes} | saved ${stats.saved} | skipped (already have) ${stats.skipped} | failed ${stats.failed}`; };

  // ---------- folder ----------
  async function scan(dir, top) {
    for await (const [name, h] of dir.entries()) {
      if (h.kind === 'directory') {
        if (name !== 'json') await scan(h, top || name.toUpperCase());
      } else if (/\.pdf$/i.test(name)) {
        const m = name.match(/(\d{4})/);
        if (m) have.add(`${top}:${m[1]}`);
      }
    }
  }
  function folderFor(q) {
    const base = q.name.replace(/\((super|mini)[^)]*\)/ig, '').replace(/\s+/g, ' ').trim();
    return TOPIC.test(base) ? [q.type, safe(base)] : [q.type];
  }
  async function save(q, fileName, blob) {
    let dir = root;
    for (const part of folderFor(q)) dir = await dir.getDirectoryHandle(part, { create: true });
    const fh = await dir.getFileHandle(safe(fileName), { create: true });
    const w = await fh.createWritable();
    await w.write(blob);
    await w.close();
  }

  // one key per quiz (full name incl. "(Mini Quiz)" etc.) - repeated attempts of the same quiz share it
  const quizKey = q => q.type + '|' + q.name.replace(/\s+/g, ' ').trim().toLowerCase();
  // v2: a quiz only counts as done when every question on its result page was answered (older runs could stop half-way)
  const DONE_FILE = '_done_quizzes_v2.json';
  async function loadDone() {
    try { doneQuizzes = JSON.parse(await (await (await root.getFileHandle(DONE_FILE)).getFile()).text()); }
    catch (e) { doneQuizzes = []; }
  }
  let quizLog = [];
  async function saveLog(entry) {
    try { quizLog = JSON.parse(await (await (await root.getFileHandle('_quiz_log.json')).getFile()).text()); } catch (e) { quizLog = []; }
    quizLog.push(entry);
    const w = await (await root.getFileHandle('_quiz_log.json', { create: true })).createWritable();
    await w.write(JSON.stringify(quizLog, null, 2)); await w.close();
  }
  // remembers result ids already read from the list, so a re-run doesn't click every eye icon again
  let knownIds = {};
  async function loadIds() {
    try { knownIds = JSON.parse(await (await (await root.getFileHandle('_attempt_ids.json')).getFile()).text()); } catch (e) { knownIds = {}; }
  }
  async function saveIds() {
    const w = await (await root.getFileHandle('_attempt_ids.json', { create: true })).createWritable();
    await w.write(JSON.stringify(knownIds, null, 2));
    await w.close();
  }
  async function saveDone() {
    const fh = await root.getFileHandle(DONE_FILE, { create: true });
    const w = await fh.createWritable();
    await w.write(JSON.stringify(doneQuizzes, null, 2));
    await w.close();
  }

  // ---------- pop-up window helpers ----------
  async function waitFor(fn, timeout = SETTINGS.pageTimeout, step = 400) {
    const t0 = Date.now();
    while (Date.now() - t0 < timeout) {
      if (stopped) return null;
      try { const v = fn(); if (v) return v; } catch (e) {}
      await sleep(step);
    }
    return null;
  }
  const D = () => win.document;
  async function load(path) {
    // a new page always gets a new document object (a fresh pop-up may keep its window object)
    const want = path.split('?')[0];
    for (let attempt = 1; attempt <= 3 && !stopped; attempt++) {
      const oldDoc = win.document;
      win.location.href = path;
      await sleep(1500);
      const ok = await waitFor(() => win.location.pathname.startsWith(want) && D().readyState === 'complete' &&
        (win.document !== oldDoc || (want === '/attempts' ? tableRows() : true)), 30000);
      if (ok) return true;
      log(`Page did not load (try ${attempt}/3):`, path, 'pop-up is at', win.location.href);
    }
    return false;
  }

  // ---------- capture the page's own answer-attachments replies ----------
  let waiter = null, sentCount = 0;
  function deliver(body) {
    try {
      const j = typeof body === 'string' ? JSON.parse(body) : body;
      if (j && j.success && waiter) { const w = waiter; waiter = null; w(j.data || []); }
    } catch (e) {}
  }
  function watch(url, code) {
    // the site refreshes an expired login itself (one 401, then retry) - only stop when it really refuses
    if (code === 429) refused = 'rate limited (429)';
    else if (code === 403) refused = 'access refused (403)';
    else if (url.includes('refresh-token') && code >= 400) refused = `login refresh failed (${code})`;
    else if (url.includes('answer-attachments')) {
      unauthorisedInARow = code === 401 ? unauthorisedInARow + 1 : 0;
      if (unauthorisedInARow >= 3) refused = 'not authorised 3 times in a row (401)';
    }
    if (refused && !stopped) { stopped = true; status('STOPPED: the site said no - ' + refused + '. Do not retry today.'); }
  }
  function patch(w) {
    if (w.__gpPatched) return;
    w.__gpPatched = true;
    const X = w.XMLHttpRequest.prototype, oOpen = X.open, oSend = X.send;
    X.open = function (m, u, ...r) { this._gpUrl = String(u); if (this._gpUrl.includes('answer-attachments')) sentCount++; return oOpen.call(this, m, u, ...r); };
    X.send = function (...a) {
      this.addEventListener('load', () => {
        try {
          watch(this._gpUrl || '', this.status);
          if (this._gpUrl.includes('answer-attachments') && this.status === 200)
            deliver(!this.responseType || this.responseType === 'text' ? this.responseText : this.response);
        } catch (e) {}
      });
      return oSend.apply(this, a);
    };
    const oFetch = w.fetch.bind(w);
    w.fetch = async (...a) => {
      try { const u0 = typeof a[0] === 'string' ? a[0] : a[0].url; if (u0.includes('answer-attachments')) sentCount++; } catch (e) {}
      const res = await oFetch(...a);
      try {
        const u = typeof a[0] === 'string' ? a[0] : a[0].url;
        watch(u, res.status);
        if (u.includes('answer-attachments') && res.status === 200) res.clone().text().then(deliver);
      } catch (e) {}
      return res;
    };
  }

  // ---------- attempts list ----------
  const rangeInfo = () => {
    const m = textOf(D().body).match(/(\d+)\s*-\s*(\d+)\s*of\s*(\d+)/);
    return m ? { from: +m[1], to: +m[2], total: +m[3], text: m[0] } : null;
  };
  const tableRows = () => {
    const rows = [...D().querySelectorAll('tbody tr')].filter(r => r.querySelectorAll('td').length >= 6);
    return rows.length ? rows : null;
  };
  // the list shows "No Data / 1 - 0 of 0" while it loads - only trust it once real rows and a real total are there
  const listReady = before => {
    const r = rangeInfo();
    return r && r.total > 0 && r.to >= r.from && (before === undefined || r.text !== before) && tableRows() ? r : null;
  };
  async function setMaxPerPage() {
    const sel = D().querySelector('select');
    if (!sel) return;
    const best = [...sel.options].map(o => o.value).filter(v => /^\d+$/.test(v)).sort((a, b) => b - a)[0];
    if (!best || sel.value === best) return;
    const before = (rangeInfo() || {}).text;
    Object.getOwnPropertyDescriptor(win.HTMLSelectElement.prototype, 'value').set.call(sel, best);
    sel.dispatchEvent(new win.Event('change', { bubbles: true }));
    sel.dispatchEvent(new win.Event('input', { bubbles: true }));
    await waitFor(() => listReady(before), 15000);
    await sleep(800);
  }
  async function openAttemptsPage(p) {
    if (!await load('/attempts')) throw new Error('Attempts page did not load');
    if (!await waitFor(() => listReady())) throw new Error('Attempts list stayed empty ("No Data")');
    await setMaxPerPage();
    if (!await waitFor(() => listReady())) throw new Error('Attempts list stayed empty after changing page size');
    for (let k = 1; k < p; k++) {
      const before = rangeInfo().text;
      const next = [...D().querySelectorAll('button, a, li, span')].reverse().find(e => textOf(e) === '>' || e.getAttribute('aria-label') === 'Next page');
      if (!next) throw new Error('Next-page button not found on page ' + k);
      next.click();
      if (!await waitFor(() => listReady(before), 20000)) throw new Error('Page ' + (k + 1) + ' of the attempts list did not load');
      await sleep(500);
    }
    return tableRows();
  }
  async function collectAttempts() {
    const out = [];
    try { await collectInto(out); }
    catch (e) { listIncomplete = true; log('Attempts list stopped early (' + e.message + ') - downloading the', out.length, 'quizzes found so far.'); }
    return out;
  }
  async function collectInto(out) {
    let p = 1;
    while (!stopped) {
      let rows = await openAttemptsPage(p);
      if (!rows) break;
      const range = listReady();
      log(`Reading list ${range ? range.text : '(no range)'}`);
      let needReload = false;
      for (let i = 0; i < rows.length && !stopped; i++) {
        if (needReload) { rows = await openAttemptsPage(p); needReload = false; if (!rows || !rows[i]) break; }
        const cells = rows[i].querySelectorAll('td');
        const name = textOf(cells[0]), type = textOf(cells[1]).toUpperCase(), state = textOf(cells[3]);
        if (!/^completed$/i.test(state) || !/^(AKT|KFP)$/.test(type)) continue;
        // only one result per quiz is needed: skip repeats and quizzes already finished (no click, no reload)
        const k = quizKey({ name, type });
        if (doneQuizzes.includes(k) || out.some(o => quizKey(o) === k)) continue;
        const rowKey = textOf(rows[i]);
        let id = knownIds[rowKey] || null;
        const a = rows[i].querySelector('a[href*="quiz-result"]');
        if (id) {}
        else if (a) id = (a.getAttribute('href').match(/quiz-result\/(\d+)/) || [])[1];
        else {
          const cell = cells[cells.length - 1];
          const target = cell.querySelector('svg') || cell.querySelector('button, a, [role=button], img, i') || cell;
          target.dispatchEvent(new win.MouseEvent('click', { bubbles: true, cancelable: true }));
          id = await waitFor(() => (win.location.pathname.match(/quiz-result\/(\d+)/) || [])[1], 15000);
          needReload = true;
        }
        if (id) { out.push({ id, name, type }); if (!knownIds[rowKey]) { knownIds[rowKey] = id; await saveIds(); } }
        status(`Reading attempts list (${range ? range.text : ''})... ${out.length} new quizzes found`);
      }
      if (!range) throw new Error('list range not readable on page ' + p);
      if (range.to >= range.total) break;
      p++;
    }
    return out;
  }

  // ---------- one quiz ----------
  const answerLinks = () => [...D().querySelectorAll('div.cursor-pointer')]
    .filter(d => textOf(d).startsWith('Click here to see the Q&A Answer Slides'))
    .map(d => d.querySelector('div') || d);
  // highest "Question N" number shown on the result page (0 if the page doesn't number them)
  const questionCount = () => Math.max(0, ...[...textOf(D().body).matchAll(/Question\s+(\d{1,3})/gi)].map(m => +m[1]));

  // close the answer-slides window the page opened (close button, then Escape, then a click on the backdrop)
  async function closeViewer() {
    const btn = [...D().querySelectorAll('button, [role=button], [aria-label]')].find(e =>
      /^(close|×|x|✕)$/i.test(textOf(e)) || /close/i.test(e.getAttribute('aria-label') || ''));
    if (btn) btn.click();
    D().dispatchEvent(new win.KeyboardEvent('keydown', { key: 'Escape', code: 'Escape', keyCode: 27, bubbles: true }));
    D().body.dispatchEvent(new win.KeyboardEvent('keydown', { key: 'Escape', code: 'Escape', keyCode: 27, bubbles: true }));
    await sleep(400);
  }

  // load the result page, expand everything and wait until all answer links are there
  async function openQuizPage(q) {
    if (!await load('/quiz-result/' + q.id)) return null;
    const expand = await waitFor(() => [...D().querySelectorAll('button')].find(b => /expand all/i.test(textOf(b))));
    if (!expand) return null;
    patch(win);
    expand.click();
    let last = -1, steady = 0;
    const t0 = Date.now();
    while (!stopped && Date.now() - t0 < 60000) {
      win.scrollTo(0, D().body.scrollHeight);
      await sleep(800);
      const c = answerLinks().length;
      if (c > 0 && c === last) { if (++steady >= 4) break; } else { steady = 0; last = c; }
    }
    win.scrollTo(0, 0);
    return answerLinks();
  }

  // click one answer link and wait for the page's own answer-attachments reply
  async function askSlides(link) {
    const sentBefore = sentCount;
    const got = new Promise(r => { waiter = r; setTimeout(() => { if (waiter === r) { waiter = null; r(null); } }, SETTINGS.responseTimeout); });
    link.scrollIntoView({ block: 'center' });
    await sleep(300);
    link.click();
    const files = await got;
    return { files, sent: sentCount > sentBefore };
  }

  // returns true only when every question on the result page gave its answer slides
  async function processQuiz(q, n, total) {
    status(`Quiz ${n}/${total}: ${q.name} (${q.type})`);
    const rec = { quiz: q.name, type: q.type, id: q.id, links: 0, numbered: 0, saved: 0, alreadyHad: 0, failed: 0, reloads: 0, complete: false };
    try {
      let links = await openQuizPage(q);
      if (!links || !links.length) { log('no answer-slide links / page did not load', q); rec.failed++; stats.failed++; return false; }
      rec.links = links.length; rec.numbered = questionCount();
      log(`${q.name}: ${links.length} answer links on the page` + (rec.numbered ? ` (questions numbered up to ${rec.numbered})` : ''));
      for (let i = 0; i < rec.links && !stopped; i++) {
        let r = await askSlides(links[i]);
        // nothing came back: close any open window and try again, then reload the page and continue from this question
        if (!r.files || !r.files.length) { await closeViewer(); await sleep(1500); r = await askSlides(links[i]); }
        while ((!r.files || !r.files.length) && rec.reloads < 15 && !stopped) {
          rec.reloads++;
          log(`${q.name} Q${i + 1}: nothing back (${r.sent ? 'site sent no slides' : 'click did not reach the site'}) - reloading the page and continuing from Q${i + 1}`);
          await sleep(3000);
          const fresh = await openQuizPage(q);
          if (!fresh || fresh.length <= i) break;
          links = fresh;
          r = await askSlides(links[i]);
          if (r.files && r.files.length) break;
          if (r.sent) break; // the site really answered with nothing - reloading again won't help
        }
        let fetched = false;
        if (!r.files || !r.files.length) { log(`${q.name} Q${i + 1}: no slides returned (${r.sent ? 'site sent none' : 'no request sent'})`); rec.failed++; stats.failed++; }
        else {
          for (const f of r.files) {
            const fid = ((f.fileDisplayName || '').match(/\d{4}/) || [])[0];
            const key = `${q.type}:${fid || f.fileDisplayName}`;
            if (have.has(key)) { rec.alreadyHad++; stats.skipped++; continue; }
            try {
              fetched = true;
              const res = await fetch(f.signedUrl);
              watch('pdf-file', res.status);
              if (!res.ok) throw new Error('PDF download status ' + res.status);
              await save(q, f.fileDisplayName, await res.blob());
              have.add(key);
              rec.saved++; stats.saved++;
              log(`saved ${folderFor(q).join('/')}/${f.fileDisplayName}`);
            } catch (e) { log('download failed', f.fileDisplayName, e); rec.failed++; stats.failed++; }
          }
        }
        showStats();
        await closeViewer();
        await sleep(fetched ? SETTINGS.pause : 800);
      }
      rec.complete = !stopped && rec.failed === 0 && (!rec.numbered || rec.links >= rec.numbered);
      if (rec.numbered && rec.links < rec.numbered) log(`${q.name}: only ${rec.links} answer links for ${rec.numbered} questions - NOT marked done`);
      log(`${q.name}: ${rec.saved} new, ${rec.alreadyHad} already had (same question in an earlier quiz), ${rec.failed} failed, ${rec.reloads} page reloads`);
      return rec.complete;
    } finally { await saveLog(rec); }
  }

  // ---------- buttons ----------
  $('gpPick').onclick = async () => {
    try {
      root = await window.showDirectoryPicker({ mode: 'readwrite' });
      have.clear();
      await scan(root, '');
      await loadDone();
      await loadIds();
      status(`Folder "${root.name}": ${have.size} questions and ${doneQuizzes.length} finished quizzes already there. Step 2: Start.`);
      if (root.name !== 'gp-prep-samples') log('Note: the chosen folder is not called gp-prep-samples.');
      $('gpStart').disabled = false;
    } catch (e) { status('Folder not chosen: ' + e.message); }
  };
  $('gpStop').onclick = () => { stopped = true; status('Stopping after the current question...'); };
  $('gpStart').onclick = async () => {
    stopped = false; refused = null; unauthorisedInARow = 0; listIncomplete = false;
    win = window.open('/attempts', 'gpPrepWorker', 'width=1100,height=800');
    if (!win) { status('Pop-up blocked - allow pop-ups for academiq.com.au and press Start again.'); return; }
    $('gpStart').disabled = true; $('gpStop').disabled = false;
    try {
      await waitFor(() => win.document && win.document.readyState === 'complete');
      const attempts = await collectAttempts();
      const seen = new Set();
      const unique = attempts.filter(a => { const k = quizKey(a); if (seen.has(k)) return false; seen.add(k); return true; });
      const todo = unique.filter(q => !doneQuizzes.includes(quizKey(q)));
      const batch = todo.slice(0, SETTINGS.maxQuizzesPerRun);
      console.table(todo);
      status(`${unique.length} different quizzes, ${todo.length} not done yet. This run: ${batch.length}.`);
      for (let i = 0; i < batch.length && !stopped; i++) {
        if (await processQuiz(batch[i], i + 1, batch.length)) { doneQuizzes.push(quizKey(batch[i])); await saveDone(); }
        stats.quizzes++;
        showStats();
      }
      if (refused) status('STOPPED: the site said no - ' + refused + '. Do not retry today.');
      else if (stopped) status('Stopped. Press Start again later - finished quizzes and files are skipped.');
      else if (listIncomplete) status(`Done ${batch.length} quizzes, but the attempts list was NOT read to the end - press Start again to read the rest.`);
      else status(`Batch done (${batch.length} quizzes). ${Math.max(todo.length - batch.length, 0)} left - press Start again later for the next batch.`);
    } catch (e) {
      status('Error: ' + e.message + ' (see console)');
      console.error(e);
    }
    $('gpStart').disabled = false; $('gpStop').disabled = true;
    showStats();
  };
  log('Panel ready (top-right of the page).');
})();
