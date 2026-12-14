#!/usr/bin/env python3
"""
Build a single HTML page showing every station's program for a whole week,
side by side in columns, with:

  * a top row of DAY buttons (Azi + each weekday) to switch the day,
  * a second row of STATION buttons (All + each station) to filter columns,
  * a clickable HOUR rail on the left that aligns all columns to an hour.

It reads every Program_<Station>_<Day>_<date>.json in the current directory
(produced by tvr_program.py) and embeds them all into one self-contained file.

Usage:
    python3 build_schedule_html.py
    -> Program_TV_saptamana.html
"""

import base64
import glob
import html
import json
import os
import unicodedata
from datetime import date, datetime, timedelta


DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")
ICON_MIME = {".svg": "image/svg+xml", ".png": "image/png",
             ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


WEEKDAY_ORDER = ["Luni", "Marți", "Miercuri", "Joi",
                 "Vineri", "Sâmbătă", "Duminică"]
WEEKDAY_INDEX = {name: i for i, name in enumerate(WEEKDAY_ORDER)}

# Preferred left-to-right column order; unknown stations fall after, alpha.
# Derived from the shared stations.json registry (the single source of truth,
# also used by the scraper) so adding a station there updates both scripts.
STATIONS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stations.json")

with open(STATIONS_FILE, encoding="utf-8") as _f:
    STATION_ORDER = [entry["name"] for entry in json.load(_f).values()]


def strip_diacritics(text):
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c)).strip().lower()


def slug(text):
    return strip_diacritics(text).replace(" ", "-")


def parse_hm(t):
    parts = (t or "").split(":")
    if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
        return int(parts[0]), int(parts[1])
    return None


def minutes(prog):
    hm = parse_hm(prog.get("time", ""))
    return hm[0] * 60 + hm[1] if hm else 1 << 30


# A "TV day" runs 06:00 -> 06:00 the next calendar day, so 06:00 is the start
# of the listing and 05:59 the end. DAY_START_MIN is that boundary in minutes.
DAY_START_MIN = 6 * 60


def tv_today():
    """Current TV-day date in Romanian time.

    A TV day starts at 06:00, so before 06:00 Romanian time we are still in
    yesterday's TV night and "Azi" must be the previous calendar date.
    """
    try:
        from zoneinfo import ZoneInfo
        now = datetime.now(ZoneInfo("Europe/Bucharest"))
    except Exception:
        now = datetime.now()  # fall back to local wall clock if no tz database
    today = now.date()
    if now.hour * 60 + now.minute < DAY_START_MIN:
        today -= timedelta(days=1)
    return today


def tv_order(prog):
    """Sort key placing 06:00 first and 05:59 last within a TV day."""
    m = minutes(prog)
    if m >= (1 << 30):
        return m  # unparseable times sort to the very end
    return (m - DAY_START_MIN) % (24 * 60)


def station_sort_key(name):
    return (STATION_ORDER.index(name) if name in STATION_ORDER else len(STATION_ORDER),
            name)


def icon_data_uri(name):
    """Return a base64 data: URI for a station's logo, or None if we have none.

    Logos live in icons/<slug>.<ext>; embedding them keeps the page a single
    self-contained file that works over file:// with no external requests.
    """
    base = slug(name)
    for ext in (".svg", ".png", ".jpg", ".jpeg", ".webp"):
        path = os.path.join(ICON_DIR, base + ext)
        if os.path.exists(path):
            with open(path, "rb") as f:
                b64 = base64.b64encode(f.read()).decode("ascii")
            return f"data:{ICON_MIME[ext]};base64,{b64}"
    return None


def load_data():
    """Load all JSON files into date-keyed structures.

    Returns:
        by_station_date: {station: {date_iso: [programs sorted by clock time]}}
        date_to_day:     {date_iso: day_name}
        stations:        set of all station names seen
    """
    by_station_date = {}
    date_to_day = {}
    stations = set()
    for path in glob.glob(os.path.join(DATA_DIR, "Program_*.json")):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        day = data.get("day")
        station = data.get("station")
        date_str = data.get("date")
        progs = data.get("programs", [])
        if not day or not station or not date_str or not progs:
            continue
        by_station_date.setdefault(station, {})[date_str] = sorted(progs, key=minutes)
        date_to_day[date_str] = day
        stations.add(station)
    return by_station_date, date_to_day, stations


def tv_day_programs(by_station_date, station, date_iso):
    """Programs airing in station's TV day starting 06:00 on date_iso.

    That is this date's 06:00..23:59 followed by the next calendar day's
    00:00..05:59, which together are already in TV-day order.
    """
    next_iso = (date.fromisoformat(date_iso) + timedelta(days=1)).isoformat()
    by_date = by_station_date.get(station, {})
    cur = by_date.get(date_iso, [])
    nxt = by_date.get(next_iso, [])
    evening = [p for p in cur if minutes(p) >= DAY_START_MIN]
    early = [p for p in nxt if minutes(p) < DAY_START_MIN]
    return evening + early


def render_column(name, programs):
    rows = []
    for p in programs:
        hm = parse_hm(p.get("time", ""))
        hour = hm[0] if hm else ""
        mins = hm[0] * 60 + hm[1] if hm else ""
        time = f"{hm[0]}.{hm[1]:02d}" if hm else html.escape(p.get("time", ""))
        title = html.escape(p.get("title", ""))
        details = html.escape(p.get("details", "") or "")
        details_html = (
            f'<div class="details">{details}</div>' if details.strip() else ""
        )
        rows.append(
            f'<li class="show" data-hour="{hour}" data-min="{mins}">'
            f'<div class="time">{time}</div>'
            f'<div class="body"><div class="title">{title}</div>{details_html}</div>'
            f"</li>"
        )
    rows.append('<li class="spacer" aria-hidden="true"></li>')
    uri = icon_data_uri(name)
    logo = f'<img class="col-logo" src="{uri}" alt="">' if uri else ""
    return (
        f'<section class="col" data-station="{slug(name)}">'
        f'<header class="col-head"><h2>{html.escape(name)}</h2>{logo}</header>'
        f'<ul class="shows">{"".join(rows)}</ul>'
        "</section>"
    )


def render_rail(hours):
    items = [
        f'<li data-hour="{h}"><button type="button">{h:02d}</button></li>'
        for h in hours
    ]
    return (
        '<aside class="rail">'
        '<header class="rail-head" title="Setează fusul orar (−12 … +12)">'
        '<span class="tz-ora">Ora</span><span class="tz-label"></span></header>'
        f'<ul class="hours">{"".join(items)}</ul></aside>'
    )


def render_board(day_id, station_progs, active):
    """station_progs: {station_name: [programs]} already in TV-day order.

    day_id is the ISO date (unique per column), used as the board's identity so
    two same-weekday dates in the window (e.g. two Sundays) never collide.
    """
    hours = sorted(
        {parse_hm(p["time"])[0]
         for progs in station_progs.values() for p in progs
         if parse_hm(p.get("time", ""))},
        key=lambda h: (h - DAY_START_MIN // 60) % 24,
    )
    cols = "".join(
        render_column(name, station_progs[name])
        for name in sorted(station_progs, key=station_sort_key)
    )
    cls = "board" if active else "board hidden"
    return f'<section class="{cls}" data-day="{html.escape(day_id)}">{render_rail(hours)}{cols}</section>'


def render_day_controls(ordered_ids, today_id, active_id, label_map):
    """Return (toggle_button, date_selector).

    Days are identified by ISO date (`ordered_ids`); `label_map` gives each the
    visible "<Weekday> <day-of-month>" text. The toggle sits in the first row
    and opens the date selector (which replaces the station chips). It shows
    "Azi" for today, else the selected date's label.
    """
    def label_for(day_id):
        return label_map.get(day_id, day_id)

    toggle_text = "Azi" if active_id == today_id else label_for(active_id)
    toggle = (
        '<button type="button" id="day-toggle" class="day-toggle">'
        f"{html.escape(toggle_text)}</button>"
    )

    btns = []
    for day_id in ordered_ids:
        active = " active" if day_id == active_id else ""
        today_attr = " data-today" if day_id == today_id else ""
        btns.append(
            f'<button type="button" class="day-btn{active}" '
            f'data-day="{html.escape(day_id)}"{today_attr}>{html.escape(label_for(day_id))}</button>'
        )
    selector = '<div class="days hidden">' + "".join(btns) + "</div>"
    return toggle, selector


def render_station_buttons(stations):
    btns = ['<button type="button" class="st-btn active" data-all>Toate</button>']
    for name in sorted(stations, key=station_sort_key):
        btns.append(
            f'<button type="button" class="st-btn active" data-station="{slug(name)}">{html.escape(name)}</button>'
        )
    return '<div class="stations">' + "".join(btns) + "</div>"


PAGE = """<!DOCTYPE html>
<html lang="ro">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Program TV — săptămâna</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Roboto+Condensed:wght@400;700;900&display=swap" rel="stylesheet">
<style>
  :root {{
    --bg: #c9d6e5; --panel: #ffffff; --bar: #3B86C9; --bar-soft: #d4ecfa;
    --text: #15191f; --muted: #5d6673; --title: #000000;
    --accent: #1f6fb2; --line: #e2e7ee; --active: #3f9bd6;
    --head-h: 34px;
  }}
  * {{ box-sizing: border-box; }}
  html, body {{ height: 100%; }}
  body {{
    margin: 0; background: var(--bg); color: var(--text);
    display: flex; flex-direction: column;
    font: 15px/1.4 "Roboto Condensed", system-ui, -apple-system, "Segoe UI", Arial, sans-serif;
  }}
  header.page {{ flex: 0 0 auto; padding: 14px 24px 6px; }}
  header.page h1 {{ margin: 0; font-size: 20px; font-weight: 750; flex: 0 0 auto; }}
  .firstline {{ display: flex; flex-wrap: nowrap; align-items: center; gap: 10px; margin-bottom: 8px; }}
  .day-toggle {{
    flex: 0 0 auto; white-space: nowrap; cursor: pointer; font: inherit; font-size: 13px;
    font-weight: 650; padding: 6px 15px; border-radius: 999px;
    border: 1px solid var(--accent); background: var(--accent); color: #fff;
  }}
  .firstline .stations, .firstline .days {{
    margin-bottom: 0; flex: 1 1 auto; min-width: 0;
    flex-wrap: nowrap; overflow-x: auto; overflow-y: hidden;
    scrollbar-width: none; -ms-overflow-style: none;
  }}
  .firstline .stations::-webkit-scrollbar, .firstline .days::-webkit-scrollbar {{ display: none; }}
  .firstline .stations .st-btn, .firstline .days .day-btn {{ flex: 0 0 auto; white-space: nowrap; }}
  .stations.hidden, .days.hidden {{ display: none; }}

  .days, .stations {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 8px; }}
  .day-btn, .st-btn {{
    padding: 6px 13px; border: 1px solid #a9b6c7; border-radius: 999px;
    background: var(--panel); color: var(--muted); font: inherit; font-size: 13px;
    cursor: pointer;
  }}
  .day-btn:hover, .st-btn:hover {{ color: var(--text); }}
  .day-btn.active {{ background: var(--accent); border-color: var(--accent); color: #fff; font-weight: 650; }}
  .st-btn.active {{ background: var(--active); border-color: var(--active); color: #fff; }}
  .stations .st-btn {{ font-size: 12px; }}

  .boards {{ flex: 1 1 auto; min-height: 0; display: flex; }}
  .board {{
    flex: 1 1 auto; min-height: 0; width: 100%; background: #fff;
    display: flex; gap: 4px; padding: 4px 24px 18px;
    overflow-x: auto; align-items: stretch;
  }}
  .board.hidden {{ display: none; }}
  .rail, .col {{
    display: flex; flex-direction: column; min-height: 0; height: 100%;
    background: var(--panel); overflow: hidden;
  }}
  .rail {{ flex: 0 0 40px; }}
  .col {{ flex: 1 1 0; min-width: 190px; max-width: 400px; }}
  .col.hidden {{ display: none; }}

  .col-head, .rail-head {{
    flex: 0 0 auto; height: var(--head-h);
    background: var(--bar); color: #fff; padding: 0 4px 0 4px; overflow: hidden;
    display: flex; align-items: center; gap: 6px;
  }}
  .col-logo {{
    flex: 0 0 auto; margin-left: auto; height: 30px; width: 48px;
    object-fit: contain; background: #fff; border-radius: 3px; padding: 0;
  }}
  .col-head h2 {{ margin: 0; font-size: 15px; font-weight: 800; line-height: 1.1;
    text-transform: uppercase; letter-spacing: .02em; overflow: hidden;
    text-overflow: ellipsis; white-space: nowrap; }}
  .rail-head {{ flex-direction: column; justify-content: center; gap: 0;
    line-height: 1; font-weight: 900; text-transform: uppercase; cursor: pointer; }}
  .rail-head .tz-label {{ font-size: 10px; font-weight: 700; }}
  .rail-head .tz-label:empty {{ display: none; }}

  ul.shows, ul.hours {{
    flex: 1 1 auto; min-height: 0; overflow-y: auto; position: relative;
    list-style: none; margin: 0; padding: 2px 0; scroll-behavior: smooth;
  }}
  ul.hours {{ scrollbar-width: none; -ms-overflow-style: none; }}
  ul.hours::-webkit-scrollbar {{ display: none; }}
  li.spacer {{ height: 80vh; }}

  li.show {{ display: flex; align-items: stretch; line-height: 1.08; }}
  .time {{ flex: 0 0 auto; width: 44px; background: var(--bar-soft);
    border-left: 2px solid var(--bar); color: var(--title);
    font-variant-numeric: tabular-nums; font-weight: 900;
    padding: 0 3px; text-align: left; }}
  .body {{ flex: 1 1 auto; min-width: 0; padding: 0 10px; }}
  .title {{ color: var(--title); font-weight: 900; }}
  .details {{ color: var(--title); font-size: 14px; font-weight: 400; }}

  ul.hours li button {{
    width: 100%; padding: 4px 2px; border: 0; background: transparent;
    color: var(--muted); font: inherit; font-weight: 900; line-height: 1.1;
    font-variant-numeric: tabular-nums; cursor: pointer;
  }}
  ul.hours li button:hover {{ color: var(--text); background: var(--bar-soft); }}
  ul.hours li.active button {{ color: #fff; background: var(--active); font-weight: 900; }}
</style>
</head>
<body>
<header class="page">
  <div class="firstline"><h1>Program TV</h1>{daytoggle}{stations}{days}</div>
</header>
<div class="boards">
{boards}
</div>
<script>
(function () {{
  var hidden = new Set();
  var currentHour = null;

  // Timezone offset (hours, -12..+12) relative to Romanian time. All program
  // data stays in Romanian time internally (data-min / data-hour); the offset
  // only shifts the *labels* shown for program times and the hour rail, so the
  // hour-click alignment keeps working unchanged. Default: -1 (one hour behind
  // Romania); a saved choice overrides it.
  var tz = -1;
  try {{
    var saved = localStorage.getItem('tvmania-tz');
    if (saved !== null) tz = Math.max(-12, Math.min(12, parseInt(saved, 10) || 0));
  }} catch (e) {{}}

  function pad2(n) {{ return (n < 10 ? '0' : '') + n; }}

  function applyTz() {{
    document.querySelectorAll('li.show').forEach(function (li) {{
      var m = parseInt(li.dataset.min, 10);
      if (isNaN(m)) return;  // leave unparseable times as rendered
      var h = (Math.floor(m / 60) + tz + 24) % 24;
      var t = li.querySelector('.time');
      if (t) t.textContent = h + '.' + pad2(m % 60);
    }});
    document.querySelectorAll('.hours li').forEach(function (li) {{
      var h = (parseInt(li.dataset.hour, 10) + tz + 24) % 24;
      var b = li.querySelector('button');
      if (b) b.textContent = pad2(h);
    }});
    document.querySelectorAll('.tz-label').forEach(function (el) {{
      el.textContent = tz === 0 ? '' : (tz > 0 ? '+' + tz : '' + tz);
    }});
  }}

  function setTz() {{
    var input = prompt('Fus orar față de ora României (-12 … +12):', tz);
    if (input === null) return;
    var v = parseInt(input, 10);
    if (isNaN(v)) return;
    tz = Math.max(-12, Math.min(12, v));
    try {{ localStorage.setItem('tvmania-tz', tz); }} catch (e) {{}}
    applyTz();
  }}

  function activeBoard() {{ return document.querySelector('.board:not(.hidden)'); }}

  function showDay(day) {{
    document.querySelectorAll('.board').forEach(function (b) {{
      b.classList.toggle('hidden', b.dataset.day !== day);
    }});
    document.querySelectorAll('.day-btn').forEach(function (b) {{
      b.classList.toggle('active', b.dataset.day === day);
    }});
    scrollColumnsTo(activeBoard(), currentHour);
  }}

  function applyFilter() {{
    document.querySelectorAll('.col').forEach(function (c) {{
      c.classList.toggle('hidden', hidden.has(c.dataset.station));
    }});
    document.querySelectorAll('.st-btn[data-station]').forEach(function (b) {{
      b.classList.toggle('active', !hidden.has(b.dataset.station));
    }});
    var all = document.querySelector('.st-btn[data-all]');
    if (all) all.classList.toggle('active', hidden.size === 0);
    scrollColumnsTo(activeBoard(), currentHour);
  }}

  // Minutes since 06:00, wrapping the TV day: 06:00 -> 0, 05:59 -> 1439.
  function tvMin(clockMin) {{ return (clockMin - 6 * 60 + 1440) % 1440; }}

  function scrollColumnsTo(board, hour) {{
    if (!board || hour === null) return;
    var targetTv = tvMin(hour * 60);  // the selected hour, on the dot
    board.querySelectorAll('.col:not(.hidden) .shows').forEach(function (shows) {{
      var items = shows.querySelectorAll('li.show');
      // Show the program on air at hour:00 -> the last one that started at or
      // before it. Items are in TV-day order, so this is the last item whose
      // tv-minute is <= the target.
      var target = null;
      for (var i = 0; i < items.length; i++) {{
        var m = parseInt(items[i].dataset.min, 10);
        if (isNaN(m)) continue;
        if (tvMin(m) <= targetTv) target = items[i];
        else break;
      }}
      if (!target && items.length) target = items[0];  // nothing earlier -> first
      if (target) shows.scrollTop = target.offsetTop;
    }});
    board.querySelectorAll('.hours li').forEach(function (li) {{
      li.classList.toggle('active', li.dataset.hour === String(hour));
    }});
    var rail = board.querySelector('.hours');
    var active = rail.querySelector('li[data-hour="' + hour + '"]');
    if (active) rail.scrollTop = active.offsetTop;
  }}

  // "Azi" toggle opens/closes the date selector (which replaces the chips).
  var dayToggle = document.getElementById('day-toggle');
  var daysSel = document.querySelector('.days');
  var stationsRow = document.querySelector('.stations');
  function openSelector() {{ daysSel.classList.remove('hidden'); stationsRow.classList.add('hidden'); }}
  function closeSelector() {{ daysSel.classList.add('hidden'); stationsRow.classList.remove('hidden'); }}
  dayToggle.addEventListener('click', function () {{
    if (daysSel.classList.contains('hidden')) openSelector(); else closeSelector();
  }});

  document.querySelectorAll('.day-btn').forEach(function (b) {{
    b.addEventListener('click', function () {{
      showDay(b.dataset.day);
      dayToggle.textContent = (b.dataset.today !== undefined) ? 'Azi' : b.textContent;
      closeSelector();
    }});
  }});
  document.querySelector('.st-btn[data-all]').addEventListener('click', function () {{
    var stations = [].map.call(
      document.querySelectorAll('.st-btn[data-station]'),
      function (b) {{ return b.dataset.station; }}
    );
    if (hidden.size === 0) {{
      stations.forEach(function (s) {{ hidden.add(s); }});  // all on -> all off
    }} else {{
      hidden.clear();                                        // otherwise -> all on
    }}
    applyFilter();
  }});
  document.querySelectorAll('.st-btn[data-station]').forEach(function (b) {{
    b.addEventListener('click', function () {{
      var s = b.dataset.station;
      if (hidden.size === 0) {{
        // All shown ("Toate" on) -> isolate: show only the clicked channel.
        document.querySelectorAll('.st-btn[data-station]').forEach(function (o) {{
          if (o.dataset.station !== s) hidden.add(o.dataset.station);
        }});
      }} else if (hidden.has(s)) {{
        hidden.delete(s);
      }} else {{
        hidden.add(s);
      }}
      applyFilter();
    }});
  }});
  document.querySelectorAll('.hours li[data-hour]').forEach(function (li) {{
    li.addEventListener('click', function () {{
      currentHour = parseInt(li.dataset.hour, 10);
      scrollColumnsTo(li.closest('.board'), currentHour);
    }});
  }});
  document.querySelectorAll('.rail-head').forEach(function (h) {{
    h.addEventListener('click', setTz);
  }});

  applyTz();  // reflect any saved offset on load

  // Open on the hour that is on air *now*. Program data is in Romanian time,
  // so we select the current hour in Europe/Bucharest (Intl handles DST); the
  // rail still labels it shifted by the tz offset, so it reads as the viewer's
  // local hour. Re-run on window load so logo images can't leave stale scroll.
  function nowHourRo() {{
    try {{
      return parseInt(new Intl.DateTimeFormat('en-GB', {{
        timeZone: 'Europe/Bucharest', hour: '2-digit', hour12: false
      }}).format(new Date()), 10) % 24;
    }} catch (e) {{ return new Date().getHours(); }}
  }}
  currentHour = nowHourRo();
  scrollColumnsTo(activeBoard(), currentHour);
  window.addEventListener('load', function () {{ scrollColumnsTo(activeBoard(), currentHour); }});
}})();
</script>
</body>
</html>
"""


def build_page(by_station_date, date_to_day, stations):
    """Render the full self-contained HTML string from the loaded data.

    Shared by this scraper-fed viewer and the XMLTV-fed one
    (build_schedule_xmltv.py). Returns (html_string, day_count).
    """
    # Display one TV day (06:00 -> 06:00) per calendar date, in chronological
    # order starting at today. Days are identified by ISO date (unique) rather
    # than weekday name, so an 8-day window with two same-weekday dates (e.g.
    # two Sundays) doesn't collide.
    all_dates = sorted(date_to_day)
    today_iso = tv_today().isoformat()
    ordered_dates = [d for d in all_dates if d >= today_iso] or all_dates
    active_date = today_iso if today_iso in ordered_dates else ordered_dates[0]

    # Visible label per date: "<Weekday> <day-of-month>".
    day_label = {d: f"{date_to_day[d]} {date.fromisoformat(d).day}" for d in ordered_dates}

    # Stitch each date's TV day; drop stations with nothing to show that day.
    boards = []
    for d in ordered_dates:
        station_progs = {}
        for name in stations:
            progs = tv_day_programs(by_station_date, name, d)
            if progs:
                station_progs[name] = progs
        boards.append(
            render_board(d, station_progs, active=(d == active_date))
        )
    boards = "\n".join(boards)

    daytoggle, days = render_day_controls(ordered_dates, today_iso, active_date, day_label)
    page = PAGE.format(
        daytoggle=daytoggle,
        days=days,
        stations=render_station_buttons(stations),
        boards=boards,
    )
    return page, len(ordered_dates)


def main():
    by_station_date, date_to_day, stations = load_data()
    if not date_to_day:
        raise SystemExit(
            "No Program_*.json files found. Run tvr_program.py first."
        )

    page, ndays = build_page(by_station_date, date_to_day, stations)

    out = "Program_TV_saptamana.html"
    with open(out, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"Wrote {out} ({ndays} days, {len(stations)} stations)")


if __name__ == "__main__":
    main()
