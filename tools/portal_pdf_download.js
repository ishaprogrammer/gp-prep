// GP Academy portal - PDF downloader (paste into DevTools Console on https://www.gpacademy.com.au/portal/user)
// Saves PDF items (AJGP, H.Book, G/L ...) into <chosen folder>/data/<subject>/<item>/<file>.pdf
// Skips [VIDEO], V.Check and [SLIDES] items, external-site links and videos (only real PDFs are saved).
// Buttons: 1. Choose folder (pick gp-prep-samples)  2. Scan (lists what it finds, downloads nothing)  3. Download  Stop
(() => {
  const SETTINGS = { includeSlides: false, pause: 1500, expandWait: 4000 };

  // portal section -> subject folder (same ids as the website's data/subjects.json)
  const SUBJECT = {
    'pre-course 1': 'urology-sexual-travel', 'pre-course 2': 'neurology',
    'session 1': 'respiratory', 'session 2': 'heart-cancer', 'session 3': 'womens-health-medicolegal',
    'session 4': 'dermatology-1', 'session 5': 'musculoskeletal', 'session 6': 'endocrinology',
    'session 7': 'ent', 'session 8': 'eye-abdomen', 'session 9': 'ecg-renal',
    'session 10': 'rheumatology-first-nations', 'session 11': 'paediatrics', 'session 12': 'dermatology-2',
    'session 13': 'mental-health', 'session 14': 'accident-emergency',
  };
  const SECTION = /^(pre-course\s*\d+|session\s*\d+)\s*:/i;
  const OTHER_SECTION = /^(welcome!?|course essentials|old v\.?\s?checks)/i;
  const SKIP = [/^\[video\]/i, /^v\.?\s?check/i];
  if (!SETTINGS.includeSlides) SKIP.push(/^\[slides\]/i);

  let root = null, stopNow = false, manifest = null;
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const slug = s => clean(s).toLowerCase().replace(/&/g, ' and ').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'item';
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const visible = el => el.getClientRects().length > 0;

  // ---------- panel ----------
  document.getElementById('gp-pdf-panel')?.remove();
  const panel = document.createElement('div');
  panel.id = 'gp-pdf-panel';
  panel.style.cssText = 'position:fixed;top:12px;right:12px;z-index:2147483647;background:#13304d;color:#fff;padding:12px;border-radius:8px;font:13px sans-serif;width:330px;box-shadow:0 4px 16px rgba(0,0,0,.3)';
  panel.innerHTML = '<b>Portal PDF downloader</b><div style="margin:8px 0;display:flex;gap:6px;flex-wrap:wrap">' +
    '<button data-a="folder">1. Choose folder</button><button data-a="scan">2. Scan</button>' +
    '<button data-a="download">3. Download</button><button data-a="stop">Stop</button></div>' +
    '<div id="gp-pdf-status" style="white-space:pre-wrap;max-height:220px;overflow:auto;background:#0b2033;padding:6px;border-radius:4px">Pick the gp-prep-samples folder first.</div>';
  document.body.appendChild(panel);
  const statusEl = panel.querySelector('#gp-pdf-status');
  const log = (...a) => { console.log('[pdf]', ...a); statusEl.textContent = a.join(' ') + '\n' + statusEl.textContent.slice(0, 3000); };

  // stop item links from navigating away while we click them open (page JS still runs)
  const blockNav = e => {
    const a = e.target.closest && e.target.closest('a[href]');
    if (a && !panel.contains(a)) { const h = a.getAttribute('href') || ''; if (!h.startsWith('#') && !h.startsWith('javascript')) e.preventDefault(); }
  };

  // ---------- find sections and items ----------
  function readPage() {
    const anchors = [...document.querySelectorAll('a')].filter(a => !panel.contains(a) && visible(a) && clean(a.textContent));
    const titles = new Set(anchors);
    const items = [];
    let subject = null;
    for (const a of anchors) {
      const t = clean(a.textContent).replace(/^[\s*]+/, '');
      const m = t.match(SECTION);
      if (m) { subject = SUBJECT[m[1].toLowerCase().replace(/\s+/g, ' ').replace('pre-course ', 'pre-course ')] || slug(t); continue; }
      if (OTHER_SECTION.test(t)) { subject = null; continue; }
      if (!subject) continue;
      if (SKIP.some(r => r.test(t))) continue;
      // item box = biggest ancestor that holds only this title
      let box = a;
      while (box.parentElement && box.parentElement !== document.body &&
             ![...titles].some(o => o !== a && box.parentElement.contains(o))) box = box.parentElement;
      items.push({ subject, title: t, folder: slug(t.replace(/^\[slides\]\s*/i, '')), a, box });
    }
    return items;
  }

  function findUrls(item) {
    const pdfs = new Set(), other = new Set();
    const add = u => {
      if (!u) return;
      u = u.replace(/&amp;/g, '&');
      try { u = new URL(u, location.href).href; } catch { return; }
      try { // pdf viewers: viewer.html?file=..., docs viewer ?url=...
        const p = new URL(u);
        for (const k of ['file', 'url', 'src']) { const v = p.searchParams.get(k); if (v && /\.pdf/i.test(v)) { u = new URL(v, u).href; break; } }
      } catch {}
      if (/\.pdf(\?|#|$)/i.test(u)) pdfs.add(u.split('#')[0]);
      else if (/^https?:/i.test(u) && !u.startsWith(location.href.split('#')[0] + '#')) other.add(u);
    };
    const els = [item.a, ...item.box.querySelectorAll('a[href],iframe[src],embed[src],object[data],[data-src],[data-url],[data-file],[data-href]')];
    for (const el of els) ['href', 'src', 'data', 'data-src', 'data-url', 'data-file', 'data-href'].forEach(k => add(el.getAttribute(k)));
    for (const m of item.box.innerHTML.matchAll(/(?:https?:\/\/|\/)[^"'\s<>()]+?\.pdf(?:\?[^"'\s<>()]*)?/gi)) add(m[0]);
    return { pdfs: [...pdfs], other: [...other] };
  }

  async function openItem(item) {
    const toggle = item.box.querySelector('[aria-expanded],[data-toggle],[data-bs-toggle],[class*=chevron],[class*=caret],[class*=toggle],[class*=arrow]');
    (toggle && toggle !== item.box ? toggle : item.a).click();
  }

  async function scanItem(item) {
    let r = findUrls(item);
    if (r.pdfs.length) return r;
    await openItem(item);
    const end = Date.now() + SETTINGS.expandWait;
    while (Date.now() < end && !stopNow) { await sleep(300); r = findUrls(item); if (r.pdfs.length) break; }
    await openItem(item); // close it again
    return r;
  }

  async function scan() {
    stopNow = false;
    const items = readPage();
    if (!items.length) { log('No items found. Open the sections (Pre-Course 1 ... Session 14) so they show their items, then Scan again.'); return null; }
    log('Found', items.length, 'non-video items. Checking each one for PDFs...');
    const startUrl = location.href;
    document.addEventListener('click', blockNav, true);
    const out = [];
    try {
      for (const [i, item] of items.entries()) {
        if (stopNow) break;
        const r = await scanItem(item);
        if (location.href !== startUrl) { log('Page moved to', location.href, '- stopping. Go back and tell Claude which item did it:', item.title); break; }
        out.push({ subject: item.subject, item: item.title, folder: item.folder, pdfs: r.pdfs, other: r.other });
        log(`${i + 1}/${items.length} ${item.subject} | ${item.title}: ${r.pdfs.length} PDF${r.pdfs.length === 1 ? '' : 's'}`);
      }
    } finally { document.removeEventListener('click', blockNav, true); }
    const withPdf = out.filter(o => o.pdfs.length);
    console.table(out.map(o => ({ subject: o.subject, item: o.item, pdfs: o.pdfs.length, first: o.pdfs[0] || o.other[0] || '' })));
    log(`Scan done: ${withPdf.length} items with PDFs, ${withPdf.reduce((n, o) => n + o.pdfs.length, 0)} PDFs. Items without PDFs are listed in the console table.`);
    if (root) await writeJson('_portal_pdfs.json', out);
    return out;
  }

  // ---------- files ----------
  async function dataDir() { return root.getDirectoryHandle('data', { create: true }); }
  async function writeJson(name, obj) {
    const fh = await (await dataDir()).getFileHandle(name, { create: true });
    const w = await fh.createWritable(); await w.write(JSON.stringify(obj, null, 2)); await w.close();
  }
  async function exists(dir, name) { try { await dir.getFileHandle(name); return true; } catch { return false; } }
  function fileName(url, used) {
    let n = decodeURIComponent(new URL(url).pathname.split('/').pop() || 'file.pdf').replace(/[\\/:*?"<>|]+/g, '_').trim();
    if (!/\.pdf$/i.test(n)) n += '.pdf';
    let base = n, k = 2;
    while (used.has(n.toLowerCase())) n = base.replace(/\.pdf$/i, `-${k++}.pdf`);
    used.add(n.toLowerCase());
    return n;
  }
  async function getPdf(url) {
    const same = new URL(url).origin === location.origin;
    const r = await fetch(url, { credentials: same ? 'include' : 'omit' });
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const b = await r.blob();
    const head = String.fromCharCode(...new Uint8Array(await b.slice(0, 4).arrayBuffer()));
    if (head !== '%PDF') throw new Error('not a PDF (' + (r.headers.get('content-type') || '?') + ')');
    return b;
  }

  async function download() {
    if (!root) { log('Choose the folder first.'); return; }
    manifest = manifest || await scan();
    if (!manifest) return;
    stopNow = false;
    const data = await dataDir();
    const failed = [];
    let saved = 0, skipped = 0;
    for (const o of manifest.filter(x => x.pdfs.length)) {
      if (stopNow) break;
      const dir = await (await data.getDirectoryHandle(o.subject, { create: true })).getDirectoryHandle(o.folder, { create: true });
      const used = new Set();
      for (const url of o.pdfs) {
        if (stopNow) break;
        const name = fileName(url, used);
        if (await exists(dir, name)) { skipped++; continue; }
        try {
          const blob = await getPdf(url);
          const w = await (await dir.getFileHandle(name, { create: true })).createWritable();
          await w.write(blob); await w.close();
          saved++; log(`saved ${o.subject}/${o.folder}/${name}`);
        } catch (e) {
          failed.push({ ...o, url, error: String(e.message || e) });
          log(`FAILED ${o.item}: ${e.message || e}`);
        }
        await sleep(SETTINGS.pause);
      }
    }
    await writeJson('_failed_pdfs.json', failed);
    log(`Done: ${saved} saved, ${skipped} already there, ${failed.length} failed (see data/_failed_pdfs.json).`);
  }

  panel.addEventListener('click', async e => {
    const a = e.target.dataset && e.target.dataset.a;
    if (!a) return;
    try {
      if (a === 'folder') { root = await showDirectoryPicker({ mode: 'readwrite' }); log('Folder:', root.name, '- PDFs go into', root.name + '/data/<subject>/<item>/'); }
      if (a === 'scan') manifest = await scan();
      if (a === 'download') await download();
      if (a === 'stop') { stopNow = true; log('Stopping after the current step...'); }
    } catch (err) { console.error(err); log('Error:', err.message || err); }
  });
  log('Ready. 1. Choose folder -> 2. Scan -> check the list -> 3. Download.');
})();
