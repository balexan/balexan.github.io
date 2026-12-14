# tvmania — Romanian TV program scraper + viewer

A two-part tool: a Python scraper that downloads Romanian TV schedules to JSON,
and a generator that builds a single self-contained HTML page showing every
station's program for a week, side by side.

/ No build system, no dependencies beyond `requests` + `beautifulsoup4`
(both installed for the system `python3`, which is 3.9). Not a git repo.

## Files

- `tvr_program.py` — the scraper. Downloads one station (or all) for a given
  weekday and writes `data/Program_<Station>_<Day>_<YYYY-MM-DD>.json`.
- `build_schedule_html.py` — the (frozen) scraper-fed viewer generator. Reads
  every `data/Program_*.json` and writes `Program_TV_saptamana.html` in the
  project root (opens directly over `file://`, no server).
- `split_xmltv.py` — splits an XMLTV EPG (`ro.xml`) into `data_xml/` per-channel
  JSON + `channels.json` index, downloading icons to `icons_xmltv/`. **(active)**
- `build_schedule_xmltv.py` — generates `Program_TV_xmltv.html`, a static shell
  that fetches `data_xml/` at runtime (needs a web server). **(active — the
  version under development; see "XMLTV pipeline" below).**
- `stations.json` — the scraper's station registry (single source of truth),
  loaded by the scraper + the frozen JSON viewer. See below.
- `data/` — all scraped JSON (one file per station per day).
- `data_xml/` — per-channel JSON + `channels.json`, produced by `split_xmltv.py`.
- `icons/` — scraper station logos (embedded base64). `icons_xmltv/` — XMLTV
  channel logos (referenced by path from `channels.json`).
- `ro.xml` — the XMLTV EPG source (not committed as code; ~14 MB).
- `Program_TV_saptamana.html` / `Program_TV_xmltv.html` — generated pages
  (regenerate; don't hand-edit).

## Everyday workflow

```bash
# Download every station for a day (no station arg = all):
python3 tvr_program.py duminica
# Refresh the whole week:
for d in luni marti miercuri joi vineri sambata duminica; do python3 tvr_program.py "$d"; done
# One station only:
python3 tvr_program.py duminica protv
# Rebuild the page after scraping:
python3 build_schedule_html.py
```

Days are Romanian weekday names; diacritics optional (`sambata` or `sâmbătă`).
Verify visual changes by opening the HTML in Chrome (DevTools MCP was used
during development for screenshots).

## Scraper (`tvr_program.py`)

### Station registry — the single source of truth

The registry lives in `stations.json` (project root) and is loaded by **both**
scripts: `tvr_program.py` reads it into `STATIONS`, and
`build_schedule_html.py` derives `STATION_ORDER` from it (entry order = column
order). It is one JSON object keyed by CLI key. Each value: `name` (display
name used in the JSON + filename), `type` (which extractor), and type-specific
params. There are **no aliases** and **no "default set" flag** — "all"
literally means every entry in the file.

```json
{
    "happy":       {"name": "Happy Channel", "type": "happy"},
    "kanald":      {"name": "Kanal D", "type": "kanald"},
    "protv":       {"name": "PRO TV", "type": "protv", "channel_id": 1},
    "tvr1/2/3":    {"name": "TVR1…", "type": "tvr", "channel": "tvr1"},
    "epic":        {"name": "Epic Drama", "type": "programetv", "slug": "epic-drama"},
    "bbc":         {"name": "BBC First", "type": "programetv", "slug": "bbc-first"},
    "nostalgia":   {"name": "Nostalgia TV", "type": "programetv", "slug": "nostalgia-tv"},
    "cinemaraton": {"name": "Cinemaraton", "type": "programetv", "slug": "cinemaraton"}
}
```

`run_entry(entry, weekday)` dispatches on `type`. `find_station(arg)` normalizes
(strip diacritics, drop spaces/hyphens) and looks up the dict. An **unknown
slug falls back to being treated as a raw TVR channel** (e.g. `tvri`,
`tvr-cultural`). With no station arg, `main` iterates `STATIONS.values()`,
catching per-station errors so one failure doesn't abort the rest.

To add a station: add **one line to `stations.json`** (JSON dict order is the
column order), and optionally drop in a logo — see below. No code change needed
in either script.

### Output JSON shape (shared by every extractor)

```json
{ "station": "PRO TV", "day": "Duminică", "date": "2026-12-13",
  "program_count": 20,
  "programs": [ { "time": "20:00", "title": "...", "details": "..." }, ... ] }
```

`time` is `HH:MM`. `details` may be empty (Happy Channel has none).

### Per-source extraction notes

- **TVR (tvr1/2/3, any `tvr*` slug)** — `http://www.tvr.ro/program.html?channel_1=<slug>`.
  Parse `div.dayItem` to get available dates, pick the nearest upcoming date for
  the requested weekday, refetch with `&day=YYYY-MM-DD`, parse `tr` rows:
  `td.timeCell` + `div.content > div.title` + `div.description`.
- **Kanal D** — `https://www.kanald.ro/program-<slug>.html` (one page per day).
  Parse `li.tv-schedule-item` → `.show-time` / `.show-title` / `.show-description`.
  Date read from the `<title>` via a Romanian month map.
- **Happy Channel** — `https://tvhappy.ro/program-tv/` holds all 7 days as
  `div.pgtv-item`; match the day by name in `<h5>`. **No descriptions.**
- **PRO TV group** — `https://www.protv.ro/program?channel=<id>`. Data is an
  embedded `var PageData = {…};` JSON blob (parse with
  `json.JSONDecoder().raw_decode`). `program` = 15 days × channels × segments
  (morning/day/evening); time from `start_at` regex `T(\d{2}):(\d{2})`.
- **programetv.ro (epic / bbc / nostalgia / cinemaraton)** — generic extractor
  `run_programetv(weekday, slug, name)` at
  `https://www.programetv.ro/program-tv/<slug>/`. Data is `var pageData = {…};`.
  **Important:** weekday slugs point at the wrong week and only a few days are
  published ahead, so the target date is resolved via the base page's `controls`
  (date→url) map; returns empty programs if that date isn't published yet.

### Cloudflare — do not fight it

`cinemagia.ro` and `cinemaraton.ro` sit behind a Cloudflare "Just a moment…"
managed challenge. `requests` gets 403; it also would not clear in an automated
real browser. We do **not** build evasion/fingerprint-spoofing tooling (the user
agreed to abandon that approach). **Cinemaraton is therefore sourced through
programetv.ro, not cinemaraton.ro.** cinemagia was dropped entirely. If asked to
add a channel that's only on a Cloudflare-blocked site, check programetv.ro first
(it aggregates most Romanian channels and is not blocked).

## Viewer (`build_schedule_html.py`)

Self-contained HTML: all program data and all logos are embedded, so the file
opens over `file://` with no network and no CORS.

### The "TV day" model (06:00 → 06:00)  ← most important concept

Columns do **not** show a calendar day. A TV day runs **06:00 to 06:00 the next
calendar day**. For display date `d`, a station's column =
`d`'s programs at ≥ 06:00, followed by `d+1`'s programs at < 06:00 (stitched
from the next calendar day's JSON). See `tv_day_programs()` and
`DAY_START_MIN = 6*60`. Consequences:

- Each calendar program appears in exactly one TV-day column (no duplication).
- The **last displayed day has no after-midnight tail** (needs the following
  day's file, which the week doesn't include) — expected.
- **Today's own 00:00–05:59 is not shown anywhere** (by definition those shows
  belong to yesterday's TV night, which isn't displayed).
- Ordering uses `tv_order()` / tv-minutes: `(clockMinutes - 360) mod 1440`, so
  06:00 sorts first and 05:59 last.

### Rendering

- `load_data()` → `by_station_date = {station: {date_iso: [progs]}}`,
  `date_to_day`, and the station set. Empty program lists are skipped so no
  blank columns appear.
- Week is shown chronologically **starting at today**. The first row is:
  `Program TV` · **Azi toggle** · station chips (`Toate` + each station, in a
  horizontal scroll strip). The **Azi toggle** (`#day-toggle`, built by
  `render_day_controls`) opens a date selector that *replaces* the station chips;
  picking a date switches the day, closes the selector, and relabels the toggle
  to that date ("Azi" for today). Each weekday button is labeled
  `"<Name> <day-of-month>"`; the today button carries `data-today`.
- `STATION_ORDER` controls left-to-right column order (derived from
  `stations.json` entry order; currently: Happy Channel, Kanal D, PRO TV, TVR1,
  TVR2, TVR3, Epic Drama, BBC First, Nostalgia TV, Cinemaraton). Unknown
  stations sort after, alphabetically.
- Each `<li class="show" data-hour=H data-min=M>` carries both the hour and the
  full start-minute — the minute is needed for correct hour-click alignment.
- Hour rail is ordered 06,07…23,00…05 (sorted by `(h-6)%24`).

### Interaction (inline JS)

- **Hour rail click** → `scrollColumnsTo`: scrolls every visible column so the
  program **on air at HH:00** is at the top = the last program whose start time
  is ≤ HH:00 (uses `data-min` + `tvMin`). A show starting exactly at HH:00 wins;
  one starting later in the hour (e.g. 20:55) must NOT be chosen over a 19:45
  still airing. This was a specific bug fix — keep the minute-precise logic.
- `currentHour` is re-applied after day switch / filter change (layout reflow
  otherwise invalidates stale scroll positions). Big `li.spacer` (80vh) at the
  end lets late items scroll to the top.
- **On load** the page auto-selects the hour on air *now*: `nowHourRo()` reads
  the current hour in `Europe/Bucharest` (via `Intl`, DST-safe) since the data
  is Romanian-time, sets `currentHour`, and scrolls — re-run on `window.load`
  so logo images can't leave a stale position. With the tz offset the rail
  labels it as the viewer's local hour.
- **Timezone**: clicking the **Ora** rail header prompts for an offset
  (−12…+12) vs Romanian time; default **−1** (saved in localStorage). The offset
  only shifts the *labels* on program times and the hour rail (data stays in
  Romanian time, so alignment is unaffected); the value shows under "Ora".
- **"Toate" button** = toggle all stations on / all off.
- **Station chip** = if all are currently shown ("Toate" on), clicking a chip
  **isolates** it (show only that one); otherwise it toggles that chip. State is
  a `hidden` Set of station slugs; "Toate" is active when `hidden.size === 0`.

### Layout / styling decisions (the user iterated heavily — respect these)

- Newspaper look: white board, light-blue header bars, bold dotted times, bold
  titles, black descriptions.
- Font: **Roboto Condensed** (Google Fonts, weights 400;700;900). Titles, times,
  the "ORA" header, and all rail numbers are **900 (Black)**; descriptions 400.
  (A PT Sans experiment was tried and reverted — the user prefers Roboto.)
- `:root` colors: `--bar:#8fbada` (light blue header, matched to a reference
  clipping), `--bar-soft:#d4ecfa`, `--title:#000`, `--head-h:34px`.
- Show time: light-blue cell with a 2px `var(--bar)` left line.
- `.col { flex: 1 1 0; min-width: 190px; max-width: 400px; }`.
- Header bar: station name left, **logo on a white chip at the far right**
  (`margin-left:auto`), ~30×48px, 34px bar.
- Station-filter row: single row, **horizontal scroll, scrollbar hidden**
  (`.firstline .stations`, nowrap + overflow-x:auto + scrollbar hidden like the
  rail). Day buttons still wrap.
- All text is black; column drop-shadows were removed (flat on white board).

## XMLTV pipeline (the active version)

The XMLTV page is a **server-backed, data-driven** viewer (not a self-contained
file). It is now the version under active development — see the memory note; the
scraper + JSON viewer are frozen. Two steps:

### 1. Split — `split_xmltv.py`

```bash
python3 split_xmltv.py [ro.xml]     # -> data_xml/ (+ icons into icons_xmltv/)
```

Parses the XMLTV EPG (`ro.xml`: `<channel>` + `<programme start="YYYYMMDDhhmmss +ZZZZ">`
with `title`/`desc`/`category`; ~280 channels, 7 days; start is already Romanian
local time) with `ET.iterparse`, and writes into **`data_xml/`**:

- `<safe-id>.json` — **one file per channel** (`safe_id` = channel id with
  non-`[A-Za-z0-9._-]` → `_`, avoids slug collisions like CineMAX/Cinemax):
  `{id, name, slug, dates: {YYYY-MM-DD: [{time,title,details}]}}`. Only written
  for channels that have programmes.
- `channels.json` — the index: `{generated, days[], day_names{}, channels:[…]}`
  where each channel is `{id, name, slug, category, icon, file, count}`. **`icon`
  is a relative path** (`icons_xmltv/<safe-id>.<ext>`), *not* embedded base64 —
  that kept the index at ~40 KB instead of ~7 MB. Icons are downloaded once
  (threaded, cached in `icons_xmltv/`, type sniffed from magic bytes),
  continue-on-failure. **`category`** is a *heuristic* channel group (the feed
  has no channel category of its own) derived from the mix of that channel's
  programme `<category>` values: `channel_group()` buckets each programme
  (CAT_BUCKET) and names the channel by its dominant bucket, else `Generale`.
  Groups: Generale, Știri, Sport, Filme, Filme & seriale, Documentare, Muzică,
  Copii, Adult. Rough — many channels mislabel their own programmes (e.g.
  Cartoon Network's cartoons are tagged `Serial`, so it lands in Filme & seriale).

### 2. Build the shell — `build_schedule_xmltv.py`

```bash
python3 build_schedule_xmltv.py     # -> Program_TV_xmltv.html (static shell, ~20 KB)
```

Emits a **static HTML shell that embeds no data and no favourites**; at runtime
it `fetch()`es `data_xml/channels.json` (for the picker), `favourites.json` (the
default selection), and each `data_xml/<id>.json` **lazily, only when a channel
is selected**. Because it uses `fetch`, it must be opened over **http, not
`file://`**:

```bash
python3 -m http.server 8000
# open http://localhost:8000/Program_TV_xmltv.html
```

**This build step is rarely needed.** The shell contains no data and no
favourites, only CSS + JS, so you rebuild it **only when the shell's own CSS/JS
changes** — never after re-splitting `ro.xml` (just re-run `split_xmltv.py`) and
never after editing `favourites.json` (it's fetched at runtime). The generated
`Program_TV_xmltv.html` is effectively a fixed static asset.

CSS is sliced out of `build_schedule_html.PAGE` (doubled braces → single) so the
look stays identical; the JS (TV-day stitch, tz offset, hour rail, current-hour
scroll) is reimplemented client-side against the fetched data.

- **Channel picker:** opened by the **"Mai multe…"** button at the end of the
  category strip (the "Program TV" title is now just a label). The overlay lists
  every channel (icon + name + checkbox), **grouped by `category`** under
  clickable section headers (`GROUP_ORDER` in the JS; a header toggles the whole
  group on/off), with a live search box (hides empty groups) and the footer
  buttons **Niciunul** (clear all) / **Anulare** (revert to the selection as it
  was when the picker opened — snapshotted in `selectionSnapshot`) / **OK**
  (keep; changes apply live as you tick). Channels with `count: 0` are omitted.
- **Top category strip** (`.stations` in the first line): the channel
  **categories** present among the selected channels, as horizontally-scrolling
  chips + **Toate**, then the **"Mai multe…"** button (always shown, even when
  nothing is selected, so the picker is always reachable). The chips are a
  **radio** filter over the columns by group (single `activeCat`; `null` =
  Toate = all shown). Clicking a category shows only that group; **Toate** shows
  all. The picker changes *which channels exist*; the chips pick one category to
  view among them. The day selector replaces this strip while open.
- **Selection** is an array of channel ids in `localStorage['tvmania-xml-selection']`
  (tz still in `tvmania-tz`). **Default = the favourites** in `favourites.json`
  (project root): a plain JSON array of channel ids, **`fetch()`ed at runtime**
  (not baked into the shell) and used only when no saved selection exists. A
  *saved* selection (even an empty one) always wins; favourites apply only before
  the user has ever picked. `favourites.json` was derived from the user's
  set-top-box favourites (screenshots in `data_xml/myfavs/`), deduped across
  HD/source variants; **edit it and just reload** — no rebuild needed. Selected
  channels render as columns in `channels.json` order (alphabetical by name); the
  full 24-hour rail (06→05) is always shown.
- **Print** (`@media print` in the XMLTV CSS only): the app is a fixed-height,
  internally-scrolling layout, so without print styles only the viewport prints
  (one page). The print block unclips everything (heights auto, `overflow:
  visible`), hides the chrome (header, hint, picker, hour rail) and the 80vh
  spacer, keeps bar colors (`print-color-adjust: exact`), and avoids breaking
  inside a show. Only the active day's board prints. Columns stay side by side,
  so **many columns overflow the page width and get clipped** — filter to one
  category (and/or print landscape) before printing.

## Logos (`icons/` + `icon_data_uri`)

`icon_data_uri(name)` looks for `icons/<slug>.<ext>` (svg/png/jpg) where
`slug = strip-diacritics + spaces→hyphens` of the station name, and embeds it as
a base64 data URI in the column header. Missing logo → text-only header
(graceful).

Have logos: happy-channel, kanal-d, pro-tv (own-site CDNs), tvr1/2/3
(`http://www.tvr.ro/images/logo_stations_tvr{1,2,3}.png`), bbc-first (Wikimedia).

**Missing (Cloudflare-blocked CDN `static.cinemagia.ro`): epic-drama,
nostalgia-tv, cinemaraton.** They render as text. To add one, drop a file at
`icons/<slug>.(png|svg|jpg)` and rebuild — no code change needed. Download
tips: many station logos are on the station's own site (not blocked) or on
Wikimedia Commons; `static.cinemagia.ro` returns 403 and won't clear.

## User preferences observed

- Wants clean, minimal results; iterates on spacing/size precisely from
  screenshots — make the change, rebuild, screenshot, compare.
- Prefers Roboto Condensed Black for headings/times.
- Does not want bot-detection evasion built. Abandoned cinemagia for this reason.
