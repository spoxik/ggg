// ==UserScript==
// @name         M3U/M3U8 Finder (Polon Alfa / WebToLearn)
// @namespace    local.m3u-finder
// @version      1.1
// @description  Wykrywa playlisty .m3u / .m3u8 ladowane przez strone (fetch, XHR, zasoby, DOM, iframe'y) i pokazuje je w panelu z gotowymi komendami yt-dlp / ffmpeg.
// @match        *://*.polon-alfa.com/*
// @match        *://polon-alfa.com/*
// @match        *://*.webtolearn.pl/*
// @match        *://webtolearn.pl/*
// @match        *://*.webtolearn.com/*
// @match        *://*.mediadelivery.net/*
// @run-at       document-start
// @grant        unsafeWindow
// @grant        GM_setValue
// @grant        GM_getValue
// @grant        GM_addValueChangeListener
// @grant        GM_setClipboard
// @grant        GM_download
// ==/UserScript==

(function () {
  'use strict';

  const STORE_KEY = 'm3u_found';
  const RE = /\.m3u8?(\?|#|$)/i;
  const RE_TEXT = /https?:\/\/[^\s"'<>\\]+?\.m3u8?(?:\?[^\s"'<>\\]*)?/gi;
  const isTop = window.top === window.self;
  const W = typeof unsafeWindow !== 'undefined' ? unsafeWindow : window;

  // ---------- zapis znalezisk (wspolny dla wszystkich ramek i domen) ----------
  const seenLocal = new Set();

  function add(rawUrl, source) {
    let url;
    try { url = new URL(rawUrl, location.href).href; } catch (e) { return; }
    if (!RE.test(url) || seenLocal.has(url)) return;
    seenLocal.add(url);

    const list = GM_getValue(STORE_KEY, []);
    if (list.some(x => x.url === url)) return;
    list.push({
      url,
      source,
      frame: location.href,
      title: (isTop ? document.title : '') || '',
      time: new Date().toISOString(),
    });
    GM_setValue(STORE_KEY, list);
    console.log('[M3U Finder]', source, url);
  }

  // ---------- 1. przechwytywanie fetch ----------
  try {
    const origFetch = W.fetch;
    if (origFetch) {
      W.fetch = function (input, init) {
        try { add(typeof input === 'string' ? input : (input && input.url), 'fetch'); } catch (e) {}
        const p = origFetch.apply(this, arguments);
        p.then(r => { try { add(r.url, 'fetch-response'); } catch (e) {} }).catch(() => {});
        return p;
      };
    }
  } catch (e) {}

  // ---------- 2. przechwytywanie XMLHttpRequest ----------
  try {
    const XHR = W.XMLHttpRequest;
    const origOpen = XHR.prototype.open;
    XHR.prototype.open = function (method, url) {
      try { add(String(url), 'xhr'); } catch (e) {}
      this.addEventListener('load', () => { try { add(this.responseURL, 'xhr-response'); } catch (e) {} });
      return origOpen.apply(this, arguments);
    };
  } catch (e) {}

  // ---------- 3. Resource Timing (lapie tez to, co zaladowalo sie zanim skrypt wystartowal) ----------
  try {
    performance.getEntriesByType('resource').forEach(en => add(en.name, 'resource'));
    new PerformanceObserver(list => list.getEntries().forEach(en => add(en.name, 'resource')))
      .observe({ type: 'resource', buffered: true });
  } catch (e) {}

  // ---------- 4. skan DOM (video/source/a/iframe + tekst skryptow) ----------
  function scanDom() {
    document.querySelectorAll('video, source, a[href], iframe, embed, object, [data-src], [data-url], [data-hls]')
      .forEach(el => {
        ['src', 'href', 'data', 'data-src', 'data-url', 'data-hls', 'currentSrc'].forEach(a => {
          const v = a === 'currentSrc' ? el.currentSrc : el.getAttribute && el.getAttribute(a);
          if (v) add(v, 'dom');
        });
      });
    document.querySelectorAll('script:not([src])').forEach(s => {
      const m = s.textContent.match(RE_TEXT);
      if (m) m.forEach(u => add(u.replace(/\\\//g, '/'), 'inline-script'));
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    scanDom();
    new MutationObserver(() => { clearTimeout(scanDom._t); scanDom._t = setTimeout(scanDom, 500); })
      .observe(document.documentElement, { childList: true, subtree: true, attributes: true, attributeFilter: ['src', 'href'] });
  });

  // ---------- 5. panel (tylko w gornej ramce) ----------
  if (!isTop) return;

  const sanitize = s => (s || 'video').replace(/[\\/:*?"<>|]+/g, '_').replace(/\s+/g, ' ').trim().slice(0, 120);
  const origin = u => { try { return new URL(u).origin; } catch (e) { return ''; } };

  function ytdlpCmd(item) {
    const ref = item.frame || location.href;
    return `yt-dlp --referer "${ref}" --add-header "Origin: ${origin(ref)}" -o "${sanitize(item.title || document.title)}.%(ext)s" "${item.url}"`;
  }
  function ffmpegCmd(item) {
    const ref = item.frame || location.href;
    return `ffmpeg -headers "Referer: ${ref}\\r\\nOrigin: ${origin(ref)}\\r\\n" -i "${item.url}" -c copy "${sanitize(item.title || document.title)}.mp4"`;
  }

  function buildPanel() {
    const box = document.createElement('div');
    box.id = 'm3u-finder-panel';
    box.innerHTML = `
      <style>
        #m3u-finder-panel{position:fixed;right:12px;bottom:12px;z-index:2147483647;width:460px;max-height:60vh;
          background:#1e1e1e;color:#eee;font:12px/1.4 system-ui,sans-serif;border-radius:8px;box-shadow:0 4px 20px #0008;display:flex;flex-direction:column}
        #m3u-finder-panel header{display:flex;align-items:center;gap:6px;padding:8px 10px;background:#2d2d2d;border-radius:8px 8px 0 0;cursor:pointer}
        #m3u-finder-panel header b{flex:1}
        #m3u-finder-panel button{background:#3a3a3a;color:#eee;border:1px solid #555;border-radius:4px;padding:2px 7px;cursor:pointer;font-size:11px}
        #m3u-finder-panel button:hover{background:#4a4a4a}
        #m3u-finder-panel .list{overflow:auto;padding:6px 10px}
        #m3u-finder-panel .item{border-bottom:1px solid #333;padding:6px 0}
        #m3u-finder-panel .url{word-break:break-all;color:#8cf}
        #m3u-finder-panel .meta{color:#888;font-size:10px;margin:2px 0 4px}
        #m3u-finder-panel.min .list{display:none}
      </style>
      <header><b>M3U Finder: <span class="cnt">0</span></b>
        <button data-act="all">Kopiuj yt-dlp (wszystkie)</button>
        <button data-act="clear">Wyczysc</button>
        <button data-act="min">_</button>
      </header>
      <div class="list"></div>`;
    document.documentElement.appendChild(box);

    box.querySelector('header').addEventListener('click', e => {
      const act = e.target.dataset && e.target.dataset.act;
      const list = GM_getValue(STORE_KEY, []);
      if (act === 'all') { GM_setClipboard(list.map(ytdlpCmd).join('\n')); flash(e.target); }
      else if (act === 'clear') { GM_setValue(STORE_KEY, []); seenLocal.clear(); }
      else if (act === 'min' || e.target.tagName !== 'BUTTON') box.classList.toggle('min');
    });

    box.querySelector('.list').addEventListener('click', e => {
      const btn = e.target.closest('button');
      if (!btn) return;
      const item = GM_getValue(STORE_KEY, [])[+btn.dataset.i];
      if (!item) return;
      const act = btn.dataset.act;
      if (act === 'url') GM_setClipboard(item.url);
      if (act === 'yt') GM_setClipboard(ytdlpCmd(item));
      if (act === 'ff') GM_setClipboard(ffmpegCmd(item));
      if (act === 'open') window.open(item.url, '_blank');
      if (act === 'dl') GM_download({ url: item.url, name: sanitize(item.title || document.title) + '.m3u8',
        headers: { Referer: item.frame || location.href } });
      flash(btn);
    });
    return box;
  }

  function flash(btn) { const t = btn.textContent; btn.textContent = 'OK'; setTimeout(() => btn.textContent = t, 800); }

  function render(box) {
    const list = GM_getValue(STORE_KEY, []);
    box.querySelector('.cnt').textContent = list.length;
    const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
    box.querySelector('.list').innerHTML = list.length ? list.map((it, i) => `
      <div class="item">
        <div class="url">${esc(it.url)}</div>
        <div class="meta">${esc(it.source)} · ${esc(it.title || '')} · ${esc(new URL(it.frame).host)}</div>
        <button data-i="${i}" data-act="url">URL</button>
        <button data-i="${i}" data-act="yt">yt-dlp</button>
        <button data-i="${i}" data-act="ff">ffmpeg</button>
        <button data-i="${i}" data-act="dl">Pobierz .m3u8</button>
        <button data-i="${i}" data-act="open">Otworz</button>
      </div>`).join('') : '<i style="color:#888">Uruchom odtwarzacz wideo – playlisty pojawia sie tutaj.</i>';
  }

  function init() {
    const box = buildPanel();
    // uzupelnij tytul lekcji wpisami z iframe'ow (one nie znaja tytulu strony glownej)
    const fixTitles = () => {
      const list = GM_getValue(STORE_KEY, []);
      let changed = false;
      list.forEach(it => { if (!it.title) { it.title = document.title; changed = true; } });
      if (changed) GM_setValue(STORE_KEY, list);
    };
    fixTitles();
    render(box);
    GM_addValueChangeListener(STORE_KEY, () => { fixTitles(); render(box); });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
