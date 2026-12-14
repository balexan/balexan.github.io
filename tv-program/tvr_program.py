#!/usr/bin/env python3
"""
Scrape a Romanian TV channel's program for a given day of the week
(named in Romanian) and save it to a JSON file.

Supported stations (CLI keys):
    happy       (Happy Channel)
    kanald      (Kanal D)
    protv       (PRO TV)
    tvr1, tvr2, tvr3   (any other TVR channel slug also works)
    epic        (Epic Drama)
    bbc         (BBC First)
    nostalgia   (Nostalgia TV)
    cinemaraton (Cinemaraton)

Usage:
    python3 tvr_program.py <day_in_romanian> [station]

With no station, every station in the registry is fetched.

Examples:
    python3 tvr_program.py luni               # all stations
    python3 tvr_program.py "sâmbătă" tvr1
    python3 tvr_program.py duminica tvr2
    python3 tvr_program.py duminica kanald
    python3 tvr_program.py duminica happy
    python3 tvr_program.py duminica protv

Output file:
    Program_<STATION>_<Day>_<YYYY-MM-DD>.json

Each program entry has: time, title, details.
"""

import json
import os
import re
import sys
import unicodedata
from datetime import date

import requests
from bs4 import BeautifulSoup

# Directory (relative to this script) where program JSON files are written.
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)

TVR_BASE_URL = "http://www.tvr.ro/program.html"
KANALD_BASE_URL = "https://www.kanald.ro"
HAPPY_URL = "https://tvhappy.ro/program-tv/"
PROTV_URL = "https://www.protv.ro/program"

# Central registry of every station the scraper downloads, loaded from the
# external stations.json (the single source of truth, shared with the viewer).
# Keyed by the CLI key; each value has the display name, the extractor type,
# and its params. Downloading "all" (no station argument) means every entry.
STATIONS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stations.json")

with open(STATIONS_FILE, encoding="utf-8") as _f:
    STATIONS = json.load(_f)

# Romanian weekday name -> Python weekday index (Monday=0 .. Sunday=6).
# Keys are stored without diacritics / lowercased so input is forgiving.
RO_WEEKDAYS = {
    "luni": 0,
    "marti": 1,
    "miercuri": 2,
    "joi": 3,
    "vineri": 4,
    "sambata": 5,
    "duminica": 6,
}

# Canonical, nicely accented names for output / filenames.
RO_WEEKDAY_NAMES = {
    0: "Luni",
    1: "Marți",
    2: "Miercuri",
    3: "Joi",
    4: "Vineri",
    5: "Sâmbătă",
    6: "Duminică",
}

# Diacritic-free slugs used in kanald.ro URLs (program-<slug>.html).
RO_WEEKDAY_SLUGS = {
    0: "luni",
    1: "marti",
    2: "miercuri",
    3: "joi",
    4: "vineri",
    5: "sambata",
    6: "duminica",
}

# Romanian month names -> month number, for parsing dates out of page titles.
RO_MONTHS = {
    "ianuarie": 1, "februarie": 2, "martie": 3, "aprilie": 4,
    "mai": 5, "iunie": 6, "iulie": 7, "august": 8,
    "septembrie": 9, "octombrie": 10, "noiembrie": 11, "decembrie": 12,
}


def strip_diacritics(text):
    """Lowercase and remove diacritics so 'Sâmbătă' -> 'sambata'."""
    nfkd = unicodedata.normalize("NFKD", text)
    no_marks = "".join(c for c in nfkd if not unicodedata.combining(c))
    return no_marks.strip().lower()


def date_from_day_month(day, month):
    """
    Build a date from a day+month when the year is missing, choosing the
    year (last/this/next) that lands nearest today. Handles Dec->Jan rollover.
    """
    today = date.today()
    candidates = []
    for year in (today.year - 1, today.year, today.year + 1):
        try:
            candidates.append(date(year, month, day))
        except ValueError:
            continue  # e.g. Feb 29 in a non-leap year
    return min(candidates, key=lambda d: abs((d - today).days))


def parse_day_argument(arg):
    """Turn a Romanian day name into a Python weekday index."""
    key = strip_diacritics(arg)
    if key not in RO_WEEKDAYS:
        valid = ", ".join(RO_WEEKDAYS)
        raise SystemExit(
            f"Unknown day: {arg!r}. Use a Romanian weekday name: {valid}."
        )
    return RO_WEEKDAYS[key]


def http_get(url, params=None):
    """GET a URL with a browser-like User-Agent and return decoded HTML."""
    resp = requests.get(
        url, params=params, headers={"User-Agent": USER_AGENT}, timeout=30
    )
    resp.raise_for_status()
    resp.encoding = "utf-8"
    return resp.text


def save_program(station, weekday, date_str, programs):
    """Write the shared JSON payload and return the filename."""
    day_name = RO_WEEKDAY_NAMES[weekday]
    payload = {
        "station": station,
        "day": day_name,
        "date": date_str,
        "program_count": len(programs),
        "programs": programs,
    }
    safe_station = station.replace(" ", "_")
    filename = f"Program_{safe_station}_{day_name}_{date_str}.json"
    os.makedirs(DATA_DIR, exist_ok=True)
    path = os.path.join(DATA_DIR, filename)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return path


# --------------------------------------------------------------------------- #
# TVR extractor
# --------------------------------------------------------------------------- #

def tvr_available_days(html):
    """Parse the TVR day selector into a list of (date_obj, weekday_index)."""
    soup = BeautifulSoup(html, "html.parser")
    days = []
    for item in soup.select("div.dayItem"):
        span = item.find("span")
        if not span:
            continue
        m = re.search(r"\d{4}-\d{2}-\d{2}", span.get_text())
        if not m:
            continue
        d = date.fromisoformat(m.group(0))
        days.append((d, d.weekday()))
    return days


def pick_date_for_weekday(days, weekday):
    """Pick the nearest available date (today or later preferred) for a weekday."""
    today = date.today()
    matches = sorted(d for d, wd in days if wd == weekday)
    if not matches:
        return None
    upcoming = [d for d in matches if d >= today]
    return upcoming[0] if upcoming else matches[-1]


def tvr_parse_programs(html):
    """Extract (time, title, details) from a TVR day page."""
    soup = BeautifulSoup(html, "html.parser")
    programs = []
    for row in soup.find_all("tr"):
        time_cell = row.find("td", class_="timeCell")
        content = row.find("div", class_="content")
        if not time_cell or not content:
            continue
        title_div = content.find("div", class_="title")
        if not title_div:
            continue
        title = title_div.get_text(" ", strip=True)
        if not title:
            continue
        time_text = time_cell.get_text(" ", strip=True)
        tm = re.search(r"(\d{1,2})\s*:\s*(\d{2})", time_text)
        time_val = f"{int(tm.group(1)):02d}:{tm.group(2)}" if tm else time_text
        details_div = content.find("div", class_="description")
        details = details_div.get_text("\n", strip=True) if details_div else ""
        programs.append({"time": time_val, "title": title, "details": details})
    return programs


def run_tvr(channel, weekday):
    base_html = http_get(TVR_BASE_URL, params={"channel_1": channel})
    days = tvr_available_days(base_html)
    target = pick_date_for_weekday(days, weekday)
    if target is None:
        raise SystemExit(
            f"No available date for {RO_WEEKDAY_NAMES[weekday]} on {channel}."
        )
    day_html = http_get(TVR_BASE_URL, params={"channel_1": channel,
                                              "day": target.isoformat()})
    programs = tvr_parse_programs(day_html)
    return channel.upper(), target.isoformat(), programs


# --------------------------------------------------------------------------- #
# Kanal D extractor
# --------------------------------------------------------------------------- #

def kanald_parse_date(html, weekday):
    """
    Read the date from the page <title>, e.g.
    'Program TV duminică, 13 decembrie 2026 | Kanal D Romania'.
    Falls back to the nearest upcoming matching weekday.
    """
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text() if soup.title else ""
    m = re.search(r"(\d{1,2})\s+([a-zăâîșţț]+)\s+(\d{4})", title, re.IGNORECASE)
    if m:
        month = RO_MONTHS.get(strip_diacritics(m.group(2)))
        if month:
            return date(int(m.group(3)), month, int(m.group(1)))
    # Fallback: compute nearest upcoming matching weekday from today.
    today = date.today()
    offset = (weekday - today.weekday()) % 7
    return date.fromordinal(today.toordinal() + offset)


def kanald_parse_programs(html):
    """Extract (time, title, details) from a Kanal D program page."""
    soup = BeautifulSoup(html, "html.parser")
    programs = []
    for item in soup.select("li.tv-schedule-item"):
        time_div = item.find(class_="show-time")
        title_el = item.find(class_="show-title")
        desc_el = item.find(class_="show-description")
        if not time_div or not title_el:
            continue
        time_text = time_div.get_text(" ", strip=True)
        tm = re.search(r"(\d{1,2})\s*:\s*(\d{2})", time_text)
        time_val = f"{int(tm.group(1)):02d}:{tm.group(2)}" if tm else time_text
        title = title_el.get_text(" ", strip=True)
        if not title:
            continue
        details = desc_el.get_text(" ", strip=True) if desc_el else ""
        programs.append({"time": time_val, "title": title, "details": details})
    return programs


def run_kanald(weekday):
    slug = RO_WEEKDAY_SLUGS[weekday]
    url = f"{KANALD_BASE_URL}/program-{slug}.html"
    html = http_get(url)
    target = kanald_parse_date(html, weekday)
    programs = kanald_parse_programs(html)
    return "Kanal D", target.isoformat(), programs


# --------------------------------------------------------------------------- #
# Happy Channel extractor
# --------------------------------------------------------------------------- #

def happy_find_day_block(html, weekday):
    """
    The Happy Channel page holds all 7 days as <div class="pgtv-item"> blocks,
    each starting with <h5><span>duminică, 13 decembrie</span></h5>.
    Return (date_obj, block) for the requested weekday, or (None, None).
    """
    soup = BeautifulSoup(html, "html.parser")
    want = RO_WEEKDAY_SLUGS[weekday]
    for block in soup.select("div.pgtv-item"):
        heading = block.find("h5")
        if not heading:
            continue
        text = heading.get_text(" ", strip=True)  # "duminică, 13 decembrie"
        name_part = strip_diacritics(text.split(",")[0])
        if name_part != want:
            continue
        m = re.search(r"(\d{1,2})\s+([a-zăâîșţț]+)", text, re.IGNORECASE)
        day_date = None
        if m:
            month = RO_MONTHS.get(strip_diacritics(m.group(2)))
            if month:
                day_date = date_from_day_month(int(m.group(1)), month)
        if day_date is None:
            day_date = date_from_day_month(date.today().day, date.today().month)
        return day_date, block
    return None, None


def happy_parse_programs(block):
    """Extract (time, title, details) from a Happy Channel day block.

    This listing has no per-show descriptions, so details is left empty.
    """
    programs = []
    for li in block.select("li"):
        ora = li.find(class_="ora")
        titlu = li.find(class_="titlu-show")
        if not ora or not titlu:
            continue
        time_text = ora.get_text(" ", strip=True)
        tm = re.search(r"(\d{1,2})\s*:\s*(\d{2})", time_text)
        time_val = f"{int(tm.group(1)):02d}:{tm.group(2)}" if tm else time_text
        title = titlu.get_text(" ", strip=True)
        if not title:
            continue
        programs.append({"time": time_val, "title": title, "details": ""})
    return programs


def run_happy(weekday):
    html = http_get(HAPPY_URL)
    target, block = happy_find_day_block(html, weekday)
    if block is None:
        raise SystemExit(
            f"No program block for {RO_WEEKDAY_NAMES[weekday]} on Happy Channel."
        )
    programs = happy_parse_programs(block)
    return "Happy Channel", target.isoformat(), programs


# --------------------------------------------------------------------------- #
# PRO TV group extractor (PRO TV, ACASĂ, PRO ARENA, ACASĂ GOLD, PRO Cinema)
# --------------------------------------------------------------------------- #

def protv_extract_pagedata(html):
    """Pull the `var PageData = {...};` JSON blob embedded in the page."""
    m = re.search(r"var PageData = (\{.*?\});\s*\n", html, re.DOTALL)
    if not m:
        raise SystemExit("ProTV: could not find PageData in the page.")
    return json.JSONDecoder().raw_decode(m.group(1))[0]


def protv_pick_day(program, weekday):
    """Pick the day entry whose date matches weekday (nearest today/future)."""
    today = date.today()
    dated = []
    for day in program:
        day_date = date.fromisoformat(day["id"][:10])
        if day_date.weekday() == weekday:
            dated.append((day_date, day))
    if not dated:
        return None, None
    dated.sort(key=lambda x: x[0])
    upcoming = [x for x in dated if x[0] >= today]
    return (upcoming[0] if upcoming else dated[-1])


def protv_parse_programs(day_entry, channel_id):
    """Flatten a channel's morning/day/evening segments into program rows."""
    programs = []
    channel = next(
        (c for c in day_entry["channels"] if c.get("id") == channel_id), None
    )
    if not channel:
        return programs
    for segment in channel.get("segments", []):
        for item in segment.get("items", []):
            start = item.get("start_at", "")
            m = re.search(r"T(\d{2}):(\d{2})", start)
            time_val = f"{m.group(1)}:{m.group(2)}" if m else ""
            title = (item.get("title") or "").strip()
            if not title:
                continue
            details = (item.get("description")
                       or item.get("short_description") or "").strip()
            episode = ((item.get("episode") or {}).get("title") or "").strip()
            # Use episode as details only when it adds info beyond the title.
            if not details and episode and strip_diacritics(episode) != strip_diacritics(title):
                details = episode
            programs.append({"time": time_val, "title": title, "details": details})
    return programs


def run_protv(weekday, channel_id):
    html = http_get(PROTV_URL, params={"channel": channel_id})
    data = protv_extract_pagedata(html)
    names = {c["id"]: c["title"] for c in data.get("channels", [])}
    station = names.get(channel_id, f"PRO channel {channel_id}")
    target, day_entry = protv_pick_day(data.get("program", []), weekday)
    if day_entry is None:
        raise SystemExit(
            f"No available date for {RO_WEEKDAY_NAMES[weekday]} on {station}."
        )
    programs = protv_parse_programs(day_entry, channel_id)
    return station, target.isoformat(), programs


# --------------------------------------------------------------------------- #
# programetv.ro extractor (Epic Drama, BBC First, ...)
# --------------------------------------------------------------------------- #

def _programetv_pagedata(html):
    m = re.search(r"var pageData = (\{.*?\});\s*\n", html, re.DOTALL)
    if not m:
        raise SystemExit("programetv.ro: could not find pageData in the page.")
    return json.JSONDecoder().raw_decode(m.group(1))[0]


def _programetv_programs(data):
    programs = []
    for show in data.get("shows", []):
        tm = re.search(r"T(\d{2}):(\d{2})", show.get("start", ""))
        time_val = f"{tm.group(1)}:{tm.group(2)}" if tm else ""
        title = (show.get("title") or "").strip()
        if not title:
            continue
        details = (show.get("desc") or "").strip()
        programs.append({"time": time_val, "title": title, "details": details})
    return programs


def run_programetv(weekday, station_slug, fallback_name):
    # programetv.ro publishes only a few days ahead and its weekday slugs can
    # point at the wrong week, so resolve the target date via the base page's
    # controls (date -> url) instead of trusting the slug.
    base_url = f"https://www.programetv.ro/program-tv/{station_slug}/"
    base = _programetv_pagedata(http_get(base_url))
    station = base.get("station", {}).get("displayName", fallback_name)

    today = date.today()
    offset = (weekday - today.weekday()) % 7          # nearest upcoming occurrence
    target = date.fromordinal(today.toordinal() + offset).isoformat()

    if base.get("date") == target:
        data = base
    else:
        controls = base.get("controls ") or base.get("controls") or []
        url = next((c.get("url") for c in controls if c.get("date") == target), None)
        if not url:
            return station, target, []                # not published for that day
        data = _programetv_pagedata(http_get(url))
        if data.get("date") != target:
            return station, target, []                # slug resolved to another day

    return station, data.get("date", target), _programetv_programs(data)


# --------------------------------------------------------------------------- #
# Dispatch / CLI
# --------------------------------------------------------------------------- #

def run_entry(entry, weekday):
    """Run the extractor for a registry entry; return (station, date, programs)."""
    t = entry["type"]
    if t == "tvr":
        return run_tvr(entry["channel"], weekday)
    if t == "kanald":
        return run_kanald(weekday)
    if t == "happy":
        return run_happy(weekday)
    if t == "protv":
        return run_protv(weekday, entry["channel_id"])
    if t == "programetv":
        return run_programetv(weekday, entry["slug"], entry["name"])
    raise SystemExit(f"Unknown station type: {t!r}")


def find_station(station_arg):
    """Look a CLI station argument up in the registry (forgiving match)."""
    key = strip_diacritics(station_arg).replace(" ", "").replace("-", "")
    return STATIONS.get(key)


def download_one(entry, weekday):
    """Fetch and save one station; print the result. Returns programs count."""
    station, date_str, programs = run_entry(entry, weekday)
    filename = save_program(station, weekday, date_str, programs)
    print(f"Saved {len(programs):>3} programs to {filename}")
    return len(programs)


def main(argv):
    if len(argv) < 2:
        raise SystemExit(
            "Usage: python3 tvr_program.py <day_in_romanian> [station]\n"
            "With no station, downloads all stations for that day.\n"
            "Stations: " + ", ".join(STATIONS) + "\n"
            "Examples:\n"
            "  python3 tvr_program.py duminica            # all stations\n"
            "  python3 tvr_program.py duminica protv      # one station"
        )

    weekday = parse_day_argument(argv[1])

    if len(argv) > 2:
        entry = find_station(argv[2])
        if entry is None:
            # Unknown slug -> treat it as a raw TVR channel (tvri, tvr-cultural…).
            entry = {"name": argv[2].upper(), "type": "tvr", "channel": argv[2]}
        targets = [entry]
    else:
        targets = list(STATIONS.values())

    for entry in targets:
        try:
            download_one(entry, weekday)
        except Exception as exc:  # keep going if one station fails
            print(f"!   {entry['name']}: {exc}")


if __name__ == "__main__":
    main(sys.argv)
