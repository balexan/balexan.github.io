#!/usr/bin/env python3
"""
Generate the XMLTV schedule viewer (Program_TV_xmltv.html).

Unlike build_schedule_html.py, this page embeds *no* data. It is a static shell
that, at runtime, fetches the split JSON produced by split_xmltv.py:

    data_xml/channels.json      -> the channel picker (all channels + icon path)
    data_xml/<id>.json          -> fetched lazily, only when a channel is picked

Because it uses fetch(), the page must be opened over http, not file:// — run a
local server from the project root, e.g.:

    python3 -m http.server 8000
    # then open http://localhost:8000/Program_TV_xmltv.html

Clicking "Program TV" opens a searchable list of every channel; the chosen set
renders as columns and is saved in localStorage. The look (CSS) is shared with
build_schedule_html.py so both pages stay identical.

Usage:
    python3 build_schedule_xmltv.py        # writes Program_TV_xmltv.html
"""

import os

import build_schedule_html as V  # reuse the shared CSS

HERE = os.path.dirname(os.path.abspath(__file__))

# Reuse the exact CSS block from the main viewer (its PAGE uses doubled braces
# for str.format; we don't format here, so turn them back into single braces).
_SHARED_CSS = (
    V.PAGE[V.PAGE.index("<style>") + len("<style>"):V.PAGE.index("</style>")]
    .replace("{{", "{").replace("}}", "}")
)

PICKER_CSS = """
  /* Hide scrollbars on the program lists (and the horizontal column strip)
     while keeping them scrollable — matches the clean rail look. */
  .board, ul.shows { scrollbar-width: none; -ms-overflow-style: none; }
  .board::-webkit-scrollbar, ul.shows::-webkit-scrollbar { display: none; }
  .epg-title { flex: 0 0 auto; margin: 0; font-size: 20px; font-weight: 750; }
  .more-link { flex: 0 0 auto; border: 0; background: none; padding: 0 4px;
    color: var(--accent); font: inherit; font-size: 13px; font-weight: 650;
    cursor: pointer; white-space: nowrap; text-decoration: underline;
    text-underline-offset: 2px; display: inline-flex; align-items: center; }
  .more-link:hover { color: var(--text); }
  .hint { padding: 16px 24px; color: var(--muted); font-size: 15px; }
  .picker { position: fixed; inset: 0; background: rgba(0,0,0,.35);
    display: flex; align-items: flex-start; justify-content: center; z-index: 50; }
  .picker.hidden { display: none; }
  .picker-box { background: #fff; margin-top: 40px; width: min(720px, 92vw);
    max-height: 84vh; display: flex; flex-direction: column; border-radius: 10px;
    overflow: hidden; box-shadow: 0 10px 40px rgba(0,0,0,.3); }
  .picker-head { display: flex; gap: 8px; align-items: center; padding: 12px;
    border-bottom: 1px solid var(--line); }
  .picker-head input { flex: 1 1 auto; min-width: 0; padding: 7px 10px;
    border: 1px solid #a9b6c7; border-radius: 8px; font: inherit; }
  .picker-head button { flex: 0 0 auto; padding: 7px 12px; border: 1px solid var(--accent);
    background: #fff; color: var(--accent); border-radius: 8px; font: inherit; cursor: pointer; }
  .picker-head #pick-close { background: var(--accent); color: #fff; }
  .picker-count { flex: 0 0 auto; color: var(--muted); font-size: 13px; }
  .picker-list { list-style: none; margin: 0; padding: 6px; overflow-y: auto;
    display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: 2px; }
  .pick-item label { display: flex; align-items: center; gap: 8px; padding: 6px 8px;
    border-radius: 6px; cursor: pointer; }
  .pick-item label:hover { background: var(--bar-soft); }
  .pick-item input { flex: 0 0 auto; }
  .pick-logo { flex: 0 0 auto; width: 28px; height: 20px; object-fit: contain; background: #fff; }
  .pick-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .pick-item.hide { display: none; }

  /* FILM / SERIAL badges: a small box under the start time tagging the genre.
     Rows carrying a badge get a two-line min-height so the box has room. */
  .time { display: flex; flex-direction: column; }
  .film-badge, .serial-badge { align-self: flex-start; margin-top: 2px;
    color: #fff; font-size: 13px; font-weight: 600; line-height: 1;
    letter-spacing: .02em; padding: 2px 4px; border-radius: 2px; }
  .film-badge { background: #e5007d; }
  .serial-badge { background: #5bb0e6; }
  li.show:has(.film-badge), li.show:has(.serial-badge) { min-height: 2.8em; }
  .pick-group { grid-column: 1 / -1; padding: 9px 8px 4px; margin-top: 2px;
    font-weight: 900; text-transform: uppercase; letter-spacing: .03em;
    font-size: 12px; color: var(--accent); cursor: pointer; border-top: 1px solid var(--line); }
  .pick-group:first-child { border-top: 0; margin-top: 0; }
  .pick-group:hover { color: var(--text); }
  .pick-group.hide { display: none; }

  /* ---- first-line redesign ------------------------------------------------
     Round "AZI" toggle, a divider after the "la TV" label, category icons,
     and a little triangle tail under the active category chip. */
  .day-toggle { width: 46px; height: 46px; padding: 0; border-radius: 50%;
    display: inline-flex; align-items: center; justify-content: center;
    font-size: 14px; font-weight: 900; letter-spacing: .02em; }
  .day-toggle.is-date { width: auto; min-width: 46px; padding: 0 18px; border-radius: 999px; }
  .firstline .sep { flex: 0 0 auto; width: 2px; height: 26px; margin: 0 2px;
    background: #aab8cb; border-radius: 2px; }
  .st-btn { position: relative; display: inline-flex; align-items: center; gap: 6px; }
  .st-ico { width: 15px; height: 15px; flex: 0 0 auto; display: block; }
  /* Triangle tail at the header's bottom edge, pointing down at the schedule,
     centred under the active category chip (positioned by JS so it can sit
     below the horizontally-scrolling chip strip without being clipped). */
  header.page { position: relative; }
  .cat-pointer { position: absolute; bottom: 0; width: 0; height: 0;
    transform: translateX(-50%); border: 8px solid transparent;
    border-top-color: var(--accent); pointer-events: none;
    transition: left .12s ease; }
  .cat-pointer.hidden { display: none; }

  /* Print: the app is a fixed-height, internally-scrolling layout, so by
     default only the visible viewport prints (one page). For print we unclip
     everything so the whole active day's schedule flows across pages. */
  @media print {
    @page { margin: 8mm; }
    html, body { height: auto; display: block; overflow: visible; background: #fff; }
    header.page, #hint, #picker, .rail { display: none !important; }
    .boards { display: block; height: auto; min-height: 0; overflow: visible; }
    .board.hidden { display: none !important; }
    .board:not(.hidden) { display: flex; height: auto; overflow: visible;
      padding: 0; gap: 6px; align-items: flex-start; }
    .col { height: auto; overflow: visible; min-width: 0; max-width: none;
      border: 1px solid #bbb; }
    ul.shows { display: block; height: auto; overflow: visible; }
    li.spacer { display: none !important; }
    li.show { break-inside: avoid; }
    .col-head { break-inside: avoid; }
    * { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  }
"""

BODY = """
<body>
<header class="page">
  <div class="firstline">
    <button type="button" id="day-toggle" class="day-toggle">AZI</button>
    <h1 class="epg-title">la TV</h1>
    <span class="sep" aria-hidden="true"></span>
    <div class="stations"></div>
    <div class="days hidden"></div>
  </div>
  <span class="cat-pointer hidden" aria-hidden="true"></span>
</header>
<div class="hint" id="hint">Apasă „Mai multe” ca să alegi canale.</div>
<div class="boards" id="boards"></div>

<div id="picker" class="picker hidden">
  <div class="picker-box">
    <div class="picker-head">
      <input id="picker-search" type="search" placeholder="Caută canal…" autocomplete="off">
      <span class="picker-count" id="picker-count"></span>
      <button type="button" id="pick-none">Niciunul</button>
      <button type="button" id="pick-cancel">Anulare</button>
      <button type="button" id="pick-close">OK</button>
    </div>
    <ul id="picker-list" class="picker-list"></ul>
  </div>
</div>
<script>
__SCRIPT__
</script>
</body>
</html>
"""

SCRIPT = r"""
(function () {
  var DATA_DIR = 'data_xml/';
  var SEL_KEY = 'tvmania-xml-selection';
  var TZ_KEY = 'tvmania-tz';
  var DAY_START = 6 * 60;

  var channels = [], chById = {}, days = [], dayNames = {};
  var progCache = {};            // id -> { date: [ [min, title, details], ... ] }
  var selection = [];                     // array of channel ids the user picked
  var hasSaved = false;                   // did a saved selection exist in localStorage?
  var activeCat = null;                   // category radio filter; null = Toate (all shown)
  var currentHour = null, activeDate = null, tz = defaultTz();

  // A manually chosen offset (saved) always wins over the auto-detected default.
  try { var s = localStorage.getItem(TZ_KEY); if (s !== null) tz = clamp(parseInt(s, 10) || 0); } catch (e) {}
  // A saved selection (even an empty one) wins; only fall back to the favourites
  // (favourites.json, fetched at runtime) when the user has never chosen.
  try { var ss = localStorage.getItem(SEL_KEY); if (ss !== null) { selection = JSON.parse(ss) || []; hasSaved = true; } } catch (e) {}

  var boardsEl = document.getElementById('boards');
  var hintEl = document.getElementById('hint');
  var dayToggle = document.getElementById('day-toggle');
  var daysSel = document.querySelector('.days');
  var stationsRow = document.querySelector('.stations');

  function clamp(v) { return Math.max(-12, Math.min(12, v)); }
  function pad2(n) { return (n < 10 ? '0' : '') + n; }
  function tvMin(m) { return (m - DAY_START + 1440) % 1440; }
  function addDays(iso, n) {
    var d = new Date(iso + 'T00:00:00Z'); d.setUTCDate(d.getUTCDate() + n);
    return d.toISOString().slice(0, 10);
  }
  function roParts() {
    var o = {};
    try {
      new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/Bucharest',
        year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', hour12: false })
        .formatToParts(new Date()).forEach(function (p) { o[p.type] = p.value; });
    } catch (e) {
      var n = new Date();
      o.year = n.getFullYear(); o.month = pad2(n.getMonth() + 1);
      o.day = pad2(n.getDate()); o.hour = pad2(n.getHours());
    }
    return o;
  }
  function tvTodayIso() {
    var o = roParts(); var iso = o.year + '-' + o.month + '-' + o.day;
    return (parseInt(o.hour, 10) % 24) < 6 ? addDays(iso, -1) : iso;
  }
  function nowHourRo() { return parseInt(roParts().hour, 10) % 24; }

  // Default tz offset = the browser's own hour difference from Romanian time,
  // computed live (DST-safe) so e.g. a Central-European viewer gets -1 and a
  // UK viewer -2 automatically. Falls back to -1 if Intl is unavailable.
  function defaultTz() {
    try {
      var now = new Date(), p = {};
      new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/Bucharest',
        year: 'numeric', month: '2-digit', day: '2-digit',
        hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false })
        .formatToParts(now).forEach(function (x) { p[x.type] = x.value; });
      var roUTC = Date.UTC(+p.year, +p.month - 1, +p.day, (+p.hour) % 24, +p.minute, +p.second);
      var localUTC = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate(),
        now.getHours(), now.getMinutes(), now.getSeconds());
      return clamp(Math.round((localUTC - roUTC) / 3600000));
    } catch (e) { return -1; }
  }

  // ---- boot: load the index (+ favourites default), then render ------------
  Promise.all([
    fetch(DATA_DIR + 'channels.json').then(function (r) { return r.json(); }),
    hasSaved ? Promise.resolve([])
             : fetch('favourites.json').then(function (r) { return r.json(); }).catch(function () { return []; })
  ]).then(function (res) {
    var idx = res[0];
    channels = idx.channels; days = idx.days; dayNames = idx.day_names;
    channels.forEach(function (c) { chById[c.id] = c; });
    if (!hasSaved) selection = res[1] || [];      // favourites as the default pick
    activeDate = pickActiveDate();
    selection = selection.filter(function (id) { return chById[id] && chById[id].count; });
    currentHour = nowHourRo();
    buildDayControls();
    buildPicker();
    renderSelection();
  }).catch(function (e) {
    hintEl.textContent = 'Nu pot încărca data_xml/channels.json — rulează scriptul printr-un server web.';
  });

  function pickActiveDate() {
    var t = tvTodayIso();
    if (days.indexOf(t) >= 0) return t;
    for (var i = 0; i < days.length; i++) if (days[i] >= t) return days[i];
    return days[0];
  }

  // ---- per-channel data (lazy) ---------------------------------------------
  function ensureData(ids) {
    var need = ids.filter(function (id) { return !progCache[id] && chById[id] && chById[id].file; });
    return Promise.all(need.map(function (id) {
      return fetch(DATA_DIR + chById[id].file).then(function (r) { return r.json(); })
        .then(function (j) {
          var out = {};
          Object.keys(j.dates).forEach(function (d) {
            out[d] = j.dates[d].map(function (p) {
              var hm = p.time.split(':');
              return [(+hm[0]) * 60 + (+hm[1]), p.title, p.details || '', !!p.film, !!p.serial];
            });
          });
          progCache[id] = out;
        }).catch(function () { progCache[id] = {}; });
    }));
  }

  function tvDay(id, date) {
    var byd = progCache[id] || {}, next = addDays(date, 1);
    var out = [];
    (byd[date] || []).forEach(function (p) { if (p[0] >= DAY_START) out.push(p); });
    (byd[next] || []).forEach(function (p) { if (p[0] < DAY_START) out.push(p); });
    return out;
  }

  // ---- rendering ------------------------------------------------------------
  function selectedChannels() {
    var set = {}; selection.forEach(function (id) { set[id] = 1; });
    return channels.filter(function (c) { return set[c.id]; });
  }

  function renderSelection() {
    saveSelection();
    var chs = selectedChannels();
    hintEl.style.display = chs.length ? 'none' : '';
    ensureData(chs.map(function (c) { return c.id; })).then(function () {
      buildBoards(chs);
      buildStationChips();
      applyTz();
      applyFilter();
      scrollColumnsTo(activeBoard(), currentHour);
    });
  }

  // ---- top chip strip: category quick-filter over the selected channels ----
  function presentCats() {
    var set = {};
    selectedChannels().forEach(function (c) { set[c.category || 'Generale'] = 1; });
    var ordered = GROUP_ORDER.filter(function (g) { return set[g]; });
    Object.keys(set).forEach(function (g) { if (ordered.indexOf(g) < 0) ordered.push(g); });
    return ordered;
  }

  function buildStationChips() {
    var cats = presentCats();
    if (activeCat && cats.indexOf(activeCat) < 0) activeCat = null;
    stationsRow.innerHTML = '';
    if (cats.length) {
      var all = document.createElement('button');
      all.type = 'button'; all.className = 'st-btn'; all.dataset.all = '';
      chipContent(all, '__all__', 'Toate');
      all.addEventListener('click', showAll);
      stationsRow.appendChild(all);
      cats.forEach(function (cat) {
        var b = document.createElement('button');
        b.type = 'button'; b.className = 'st-btn'; b.dataset.cat = cat;
        chipContent(b, cat, cat);
        b.addEventListener('click', function () { clickCat(cat); });
        stationsRow.appendChild(b);
      });
    }
    var more = document.createElement('button');            // opens the channel picker
    more.type = 'button'; more.className = 'more-link';
    more.textContent = 'Mai multe…';
    more.addEventListener('click', function () { openPicker(); });
    stationsRow.appendChild(more);
  }

  function clickCat(cat) {                                   // radio: show only this group
    activeCat = cat;
    applyFilter(); scrollColumnsTo(activeBoard(), currentHour);
  }

  function showAll() {
    activeCat = null;
    applyFilter(); scrollColumnsTo(activeBoard(), currentHour);
  }

  function applyFilter() {
    document.querySelectorAll('.col').forEach(function (c) {
      c.classList.toggle('hidden', !!activeCat && c.dataset.cat !== activeCat);
    });
    document.querySelectorAll('.st-btn[data-cat]').forEach(function (b) {
      b.classList.toggle('active', b.dataset.cat === activeCat);
    });
    var allBtn = stationsRow.querySelector('.st-btn[data-all]');
    if (allBtn) allBtn.classList.toggle('active', activeCat === null);
    positionCatPointer();
  }

  // Place the triangle tail under the active chip, at the header's bottom edge.
  function positionCatPointer() {
    var pointer = document.querySelector('.cat-pointer');
    if (!pointer) return;
    var active = stationsRow.querySelector('.st-btn.active');
    if (!active || stationsRow.classList.contains('hidden')) { pointer.classList.add('hidden'); return; }
    var hr = document.querySelector('header.page').getBoundingClientRect();
    var ar = active.getBoundingClientRect();
    pointer.style.left = (ar.left + ar.width / 2 - hr.left) + 'px';
    pointer.classList.remove('hidden');
  }

  function railHours() { var h = []; for (var i = 6; i < 30; i++) h.push(i % 24); return h; }

  function buildRail() {
    var aside = document.createElement('aside'); aside.className = 'rail';
    aside.innerHTML = '<header class="rail-head" title="Setează fusul orar (−12 … +12)">' +
      '<span class="tz-ora">Ora</span><span class="tz-label"></span></header>';
    var ul = document.createElement('ul'); ul.className = 'hours';
    railHours().forEach(function (h) {
      var li = document.createElement('li'); li.dataset.hour = h;
      var b = document.createElement('button'); b.type = 'button'; b.textContent = pad2(h);
      li.appendChild(b); ul.appendChild(li);
    });
    aside.appendChild(ul);
    aside.querySelector('.rail-head').addEventListener('click', setTz);
    ul.querySelectorAll('li').forEach(function (li) {
      li.addEventListener('click', function () {
        currentHour = parseInt(li.dataset.hour, 10);
        scrollColumnsTo(li.closest('.board'), currentHour);
      });
    });
    return aside;
  }

  function buildColumn(ch, date) {
    var sec = document.createElement('section'); sec.className = 'col';
    sec.dataset.station = ch.id; sec.dataset.cat = ch.category || 'Generale';
    var head = document.createElement('header'); head.className = 'col-head';
    var h2 = document.createElement('h2'); h2.textContent = ch.name; head.appendChild(h2);
    if (ch.icon) { var img = document.createElement('img'); img.className = 'col-logo'; img.src = ch.icon; img.alt = ''; head.appendChild(img); }
    sec.appendChild(head);
    var ul = document.createElement('ul'); ul.className = 'shows';
    tvDay(ch.id, date).forEach(function (p) {
      var li = document.createElement('li'); li.className = 'show';
      li.dataset.hour = Math.floor(p[0] / 60); li.dataset.min = p[0];
      var t = document.createElement('div'); t.className = 'time';
      var tv = document.createElement('span'); tv.className = 'time-val'; t.appendChild(tv);
      if (p[3]) { var fb = document.createElement('span'); fb.className = 'film-badge'; fb.textContent = 'FILM'; t.appendChild(fb); }
      else if (p[4]) { var sb = document.createElement('span'); sb.className = 'serial-badge'; sb.textContent = 'S'; t.appendChild(sb); }
      var body = document.createElement('div'); body.className = 'body';
      var ti = document.createElement('div'); ti.className = 'title'; ti.textContent = p[1]; body.appendChild(ti);
      if (p[2]) { var de = document.createElement('div'); de.className = 'details'; de.textContent = p[2]; body.appendChild(de); }
      li.appendChild(t); li.appendChild(body); ul.appendChild(li);
    });
    var sp = document.createElement('li'); sp.className = 'spacer'; sp.setAttribute('aria-hidden', 'true');
    ul.appendChild(sp);
    sec.appendChild(ul);
    return sec;
  }

  function buildBoards(chs) {
    boardsEl.innerHTML = '';
    days.forEach(function (date) {
      var board = document.createElement('section');
      board.className = 'board' + (date === activeDate ? '' : ' hidden');
      board.dataset.day = date;
      board.appendChild(buildRail());
      chs.forEach(function (ch) { board.appendChild(buildColumn(ch, date)); });
      boardsEl.appendChild(board);
    });
  }

  function activeBoard() { return document.querySelector('.board:not(.hidden)'); }

  // ---- timezone labels ------------------------------------------------------
  function applyTz() {
    document.querySelectorAll('li.show').forEach(function (li) {
      var m = parseInt(li.dataset.min, 10);
      if (isNaN(m)) return;
      var h = (Math.floor(m / 60) + tz + 24) % 24;
      var t = li.querySelector('.time-val');
      if (t) t.textContent = h + '.' + pad2(m % 60);
    });
    document.querySelectorAll('.hours li').forEach(function (li) {
      var h = (parseInt(li.dataset.hour, 10) + tz + 24) % 24;
      var b = li.querySelector('button'); if (b) b.textContent = pad2(h);
    });
    document.querySelectorAll('.tz-label').forEach(function (el) {
      el.textContent = tz === 0 ? '' : (tz > 0 ? '+' + tz : '' + tz);
    });
  }
  function setTz() {
    var input = prompt('Fus orar față de ora României (-12 … +12):', tz);
    if (input === null) return;
    var v = parseInt(input, 10); if (isNaN(v)) return;
    tz = clamp(v);
    try { localStorage.setItem(TZ_KEY, tz); } catch (e) {}
    applyTz();
  }

  // ---- scroll columns to the hour on air ------------------------------------
  function scrollColumnsTo(board, hour) {
    if (!board || hour === null) return;
    var targetTv = tvMin(hour * 60);
    board.querySelectorAll('.col:not(.hidden) .shows').forEach(function (shows) {
      var items = shows.querySelectorAll('li.show'), target = null;
      for (var i = 0; i < items.length; i++) {
        var m = parseInt(items[i].dataset.min, 10);
        if (isNaN(m)) continue;
        if (tvMin(m) <= targetTv) target = items[i]; else break;
      }
      if (!target && items.length) target = items[0];
      if (target) shows.scrollTop = target.offsetTop;
    });
    board.querySelectorAll('.hours li').forEach(function (li) {
      li.classList.toggle('active', li.dataset.hour === String(hour));
    });
    var rail = board.querySelector('.hours');
    var active = rail && rail.querySelector('li[data-hour="' + hour + '"]');
    if (active) rail.scrollTop = active.offsetTop;
  }

  // ---- day controls ---------------------------------------------------------
  function dayLabel(date) { return dayNames[date] + ' ' + parseInt(date.slice(8, 10), 10); }

  function buildDayControls() {
    daysSel.innerHTML = '';
    var today = tvTodayIso();
    days.forEach(function (date) {
      var b = document.createElement('button'); b.type = 'button';
      b.className = 'day-btn' + (date === activeDate ? ' active' : '');
      b.dataset.day = date; b.textContent = dayLabel(date);
      if (date === today) b.dataset.today = '';
      b.addEventListener('click', function () {
        showDay(date); closeSelector();
        var isToday = (this.dataset.today !== undefined);
        dayToggle.textContent = isToday ? 'AZI' : this.textContent;
        dayToggle.classList.toggle('is-date', !isToday);
      });
      daysSel.appendChild(b);
    });
    var todayNow = (activeDate === today);
    dayToggle.textContent = todayNow ? 'AZI' : dayLabel(activeDate);
    dayToggle.classList.toggle('is-date', !todayNow);
  }

  function showDay(date) {
    activeDate = date;
    document.querySelectorAll('.board').forEach(function (b) {
      b.classList.toggle('hidden', b.dataset.day !== date);
    });
    document.querySelectorAll('.day-btn').forEach(function (b) {
      b.classList.toggle('active', b.dataset.day === date);
    });
    scrollColumnsTo(activeBoard(), currentHour);
  }

  function openSelector() { daysSel.classList.remove('hidden'); stationsRow.classList.add('hidden'); positionCatPointer(); }
  function closeSelector() { daysSel.classList.add('hidden'); stationsRow.classList.remove('hidden'); positionCatPointer(); }
  dayToggle.addEventListener('click', function () {
    if (daysSel.classList.contains('hidden')) openSelector(); else closeSelector();
  });

  // ---- channel picker -------------------------------------------------------
  var picker = document.getElementById('picker');
  var pickerList = document.getElementById('picker-list');
  var pickerCount = document.getElementById('picker-count');
  var selectionSnapshot = null;   // selection when the picker was opened (for Anulare)

  function saveSelection() {
    try { localStorage.setItem(SEL_KEY, JSON.stringify(selection)); } catch (e) {}
    if (pickerCount) pickerCount.textContent = selection.length + ' alese';
  }

  var GROUP_ORDER = ['Generale', 'Știri', 'Sport', 'Filme', 'Filme & seriale',
                     'Documentare', 'Muzică', 'Copii', 'Adult'];

  // Category chip icons (inline SVG, inherit the chip's text colour).
  function svgIcon(inner) {
    return '<svg class="st-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor"' +
      ' stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">' + inner + '</svg>';
  }
  var CAT_ICONS = {
    '__all__': svgIcon('<rect x="2.5" y="4.5" width="19" height="13" rx="1.5"/><path d="M8.5 20.5h7"/>'),
    '__default__': svgIcon('<rect x="4" y="4.5" width="16" height="15" rx="1.5"/>'),
    'Generale': svgIcon('<path d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8L3.5 9.7l5.9-.9z"/>'),
    'Știri': svgIcon('<path d="M4 5.5h12v13H5.5a1.5 1.5 0 0 1-1.5-1.5z"/><path d="M16 9h3.5v7.5a2 2 0 0 1-2 2H16"/><path d="M6.5 8.5h7M6.5 11.5h7M6.5 14.5h4"/>'),
    'Sport': svgIcon('<circle cx="12" cy="12" r="8.5"/><path d="M12 3.5v17M3.5 12h17M6 6l12 12M18 6L6 18"/>'),
    'Filme': svgIcon('<rect x="3.5" y="4.5" width="17" height="15" rx="1.5"/><path d="M8 4.5v15M16 4.5v15M3.5 9.5h4.5M3.5 14.5h4.5M16 9.5h4.5M16 14.5h4.5"/>'),
    'Filme & seriale': svgIcon('<path d="M3.5 9h17v9a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 18z"/><path d="M4 9l1-3.5 15.5-.5.5 4z"/><path d="M8 9l1-3.8M13 9l1-3.9"/>'),
    'Documentare': svgIcon('<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17"/><path d="M12 3.5c2.5 2.6 2.5 14.4 0 17M12 3.5c-2.5 2.6-2.5 14.4 0 17"/>'),
    'Muzică': svgIcon('<path d="M9 17V5.5l10-2V15"/><circle cx="6.3" cy="17" r="2.7"/><circle cx="16.3" cy="15" r="2.7"/>'),
    'Copii': svgIcon('<circle cx="12" cy="12" r="8.5"/><path d="M8.5 14.5a4.5 4.5 0 0 0 7 0"/><circle cx="9" cy="10" r=".6" fill="currentColor" stroke="none"/><circle cx="15" cy="10" r=".6" fill="currentColor" stroke="none"/>'),
    'Adult': svgIcon('<rect x="4.5" y="10" width="15" height="9.5" rx="1.5"/><path d="M8 10V7.5a4 4 0 0 1 8 0V10"/>')
  };
  function catIcon(cat) { return CAT_ICONS[cat] || CAT_ICONS['__default__']; }

  // Build a category chip: icon + label span.
  function chipContent(btn, iconKey, label) {
    btn.innerHTML = CAT_ICONS[iconKey] || catIcon(iconKey);
    var sp = document.createElement('span'); sp.textContent = label; btn.appendChild(sp);
  }

  function buildPicker() {
    pickerList.innerHTML = '';
    var byGroup = {};
    channels.forEach(function (c) {
      if (!c.count) return;
      (byGroup[c.category] = byGroup[c.category] || []).push(c);
    });
    var groups = GROUP_ORDER.filter(function (g) { return byGroup[g]; })
      .concat(Object.keys(byGroup).filter(function (g) { return GROUP_ORDER.indexOf(g) < 0; }).sort());
    groups.forEach(function (g) {
      var h = document.createElement('li');
      h.className = 'pick-group'; h.dataset.group = g;
      h.textContent = g + ' (' + byGroup[g].length + ')';
      h.title = 'Comută tot grupul';
      h.addEventListener('click', function () { toggleGroup(g); });
      pickerList.appendChild(h);
      byGroup[g].forEach(function (c) {
        var li = document.createElement('li'); li.className = 'pick-item';
        li.dataset.name = c.name.toLowerCase(); li.dataset.group = g;
        var lab = document.createElement('label');
        var cb = document.createElement('input'); cb.type = 'checkbox'; cb.value = c.id;
        cb.checked = selection.indexOf(c.id) >= 0;
        cb.addEventListener('change', function () { toggleChannel(c.id, cb.checked); });
        lab.appendChild(cb);
        if (c.icon) { var img = document.createElement('img'); img.className = 'pick-logo'; img.src = c.icon; img.alt = ''; lab.appendChild(img); }
        var sp = document.createElement('span'); sp.className = 'pick-name'; sp.textContent = c.name;
        lab.appendChild(sp); li.appendChild(lab); pickerList.appendChild(li);
      });
    });
    saveSelection();
  }

  function toggleGroup(g) {
    var ids = channels.filter(function (c) { return c.count && c.category === g; })
      .map(function (c) { return c.id; });
    var allSel = ids.every(function (id) { return selection.indexOf(id) >= 0; });
    ids.forEach(function (id) {
      var i = selection.indexOf(id);
      if (allSel) { if (i >= 0) selection.splice(i, 1); }
      else if (i < 0) selection.push(id);
    });
    pickerList.querySelectorAll('.pick-item[data-group="' + CSS.escape(g) + '"] input')
      .forEach(function (cb) { cb.checked = !allSel; });
    renderSelection();
  }

  function toggleChannel(id, on) {
    var i = selection.indexOf(id);
    if (on && i < 0) selection.push(id);
    else if (!on && i >= 0) selection.splice(i, 1);
    renderSelection();
  }

  function clearAll() {                                   // "Niciunul"
    selection = [];
    pickerList.querySelectorAll('input[type=checkbox]').forEach(function (cb) { cb.checked = false; });
    renderSelection();
  }
  function openPicker() { selectionSnapshot = selection.slice(); picker.classList.remove('hidden'); }
  function closePicker() { picker.classList.add('hidden'); }      // "OK" — keep live changes
  function cancelPicker() {                               // "Anulare" — revert to snapshot
    selection = (selectionSnapshot || selection).slice();
    pickerList.querySelectorAll('.pick-item input').forEach(function (cb) {
      cb.checked = selection.indexOf(cb.value) >= 0;
    });
    renderSelection();
    closePicker();
  }

  document.getElementById('pick-close').addEventListener('click', closePicker);
  picker.addEventListener('click', function (e) { if (e.target === picker) closePicker(); });
  document.getElementById('pick-none').addEventListener('click', clearAll);
  document.getElementById('pick-cancel').addEventListener('click', cancelPicker);
  document.getElementById('picker-search').addEventListener('input', function () {
    var q = this.value.trim().toLowerCase();
    var seen = {};
    pickerList.querySelectorAll('.pick-item').forEach(function (li) {
      var show = !q || li.dataset.name.indexOf(q) >= 0;
      li.classList.toggle('hide', !show);
      if (show) seen[li.dataset.group] = true;
    });
    pickerList.querySelectorAll('.pick-group').forEach(function (h) {
      h.classList.toggle('hide', !!q && !seen[h.dataset.group]);
    });
  });

  stationsRow.addEventListener('scroll', positionCatPointer);
  window.addEventListener('resize', positionCatPointer);
  window.addEventListener('load', function () { scrollColumnsTo(activeBoard(), currentHour); });
})();
"""


def main():
    # The page embeds no data AND no favourites default: it fetches data_xml/
    # and favourites.json at runtime. This build step is now needed only when
    # the shell's own CSS/JS changes — never for data or favourites.
    page = (
        "<!DOCTYPE html>\n<html lang=\"ro\">\n<head>\n"
        "<meta charset=\"utf-8\">\n"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
        "<title>Program TV — XMLTV</title>\n"
        "<link rel=\"preconnect\" href=\"https://fonts.googleapis.com\">\n"
        "<link rel=\"preconnect\" href=\"https://fonts.gstatic.com\" crossorigin>\n"
        "<link href=\"https://fonts.googleapis.com/css2?family=Roboto+Condensed:wght@400;700;900&display=swap\" rel=\"stylesheet\">\n"
        "<style>" + _SHARED_CSS + PICKER_CSS + "</style>\n</head>"
        + BODY.replace("__SCRIPT__", SCRIPT)
    )
    out = os.path.join(HERE, "Program_TV_xmltv.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(page)
    print("Wrote Program_TV_xmltv.html (static shell; fetches data_xml/ and "
          "favourites.json at runtime — no data or favourites baked in).")
    print("Serve it, then open the printed URL:")
    print("  python3 -m http.server 8000")
    print("  http://localhost:8000/Program_TV_xmltv.html")


if __name__ == "__main__":
    main()
