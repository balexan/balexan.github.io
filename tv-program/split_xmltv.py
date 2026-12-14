#!/usr/bin/env python3
"""
Split an XMLTV EPG file (default: ro.xml) into per-channel JSON files plus a
single index file listing every channel and its (embedded) icon.

Outputs into data_xml/:
    <safe-id>.json   one per channel:
        {"id","name","slug","dates": {"YYYY-MM-DD": [{"time","title","details"}]}}
    channels.json    the index:
        {"generated","days":[iso...],"day_names":{iso:ro_name},
         "channels":[{"id","name","slug","icon","file","count"}]}

Icons are downloaded once into icons_xmltv/ and referenced from channels.json
by relative path (not embedded), keeping the index small; a viewer can load
them locally via <img src="icons_xmltv/...">.

Usage:
    python3 split_xmltv.py [ro.xml]
"""

import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_XML = os.path.join(HERE, "ro.xml")
OUT_DIR = os.path.join(HERE, "data_xml")
ICON_CACHE = os.path.join(HERE, "icons_xmltv")

RO_WEEKDAYS = ["Luni", "Marți", "Miercuri", "Joi", "Vineri", "Sâmbătă", "Duminică"]
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".svg": "image/svg+xml", ".webp": "image/webp", ".gif": "image/gif"}


def slugify(text):
    import unicodedata
    nfkd = unicodedata.normalize("NFKD", text or "")
    base = "".join(c for c in nfkd if not unicodedata.combining(c)).strip().lower()
    return re.sub(r"\s+", "-", base)


def safe_id(cid):
    return re.sub(r"[^A-Za-z0-9._-]", "_", cid)


def clean_name(display_name, cid):
    name = (display_name or cid or "").strip()
    return name[5:].strip() if name.startswith("RO - ") else (name or cid)


def parse_xmltv(path):
    """Return (channels, programmes_by_id, days).

    channels: {id: {"name","slug","icon_url"}}
    programmes_by_id: {id: {date_iso: [ {time,title,details} ]}}
    """
    channels, progs, days = {}, {}, set()
    for _ev, el in ET.iterparse(path, events=("end",)):
        if el.tag == "channel":
            cid = el.get("id")
            name = clean_name(el.findtext("display-name"), cid)
            icon = el.find("icon")
            channels[cid] = {
                "name": name, "slug": slugify(name),
                "icon_url": icon.get("src") if icon is not None else None,
            }
            el.clear()
        elif el.tag == "programme":
            cid = el.get("channel")
            start = el.get("start", "")
            title = (el.findtext("title") or "").strip()
            if not (title and len(start) >= 12 and start[:12].isdigit()):
                el.clear()
                continue
            date_iso = f"{start[0:4]}-{start[4:6]}-{start[6:8]}"
            days.add(date_iso)
            progs.setdefault(cid, {}).setdefault(date_iso, []).append({
                "time": f"{start[8:10]}:{start[10:12]}",
                "title": title,
                "details": (el.findtext("desc") or "").strip(),
            })
            el.clear()
    # sort each day's programmes by clock time
    for by_date in progs.values():
        for d in by_date:
            by_date[d].sort(key=lambda p: p["time"])
    return channels, progs, sorted(days)


def _sniff_ext(data):
    if data[:8].startswith(b"\x89PNG"): return ".png"
    if data[:3] == b"\xff\xd8\xff": return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP": return ".webp"
    if data[:6] in (b"GIF87a", b"GIF89a"): return ".gif"
    head = data[:256].lstrip().lower()
    if head.startswith(b"<?xml") or head.startswith(b"<svg"): return ".svg"
    return None


def _cached_path(cid):
    for ext in MIME:
        p = os.path.join(ICON_CACHE, safe_id(cid) + ext)
        if os.path.exists(p):
            return p
    return None


def fetch_icon(cid, url, session):
    """Download+cache one icon; return its local path or None."""
    hit = _cached_path(cid)
    if hit or not url:
        return hit
    try:
        r = session.get(url, headers={"User-Agent": USER_AGENT}, timeout=20)
        r.raise_for_status()
        ext = _sniff_ext(r.content)
        if not ext:
            return None
        path = os.path.join(ICON_CACHE, safe_id(cid) + ext)
        with open(path, "wb") as f:
            f.write(r.content)
        return path
    except Exception:
        return None


def icon_rel(path):
    """Relative path (from project root) to a cached icon, or None."""
    return os.path.relpath(path, HERE) if path else None


def download_all_icons(channels):
    os.makedirs(ICON_CACHE, exist_ok=True)
    session = requests.Session()
    ids = list(channels)
    done = {"n": 0}

    def work(cid):
        p = fetch_icon(cid, channels[cid]["icon_url"], session)
        done["n"] += 1
        if done["n"] % 25 == 0:
            print(f"  icons: {done['n']}/{len(ids)}")
        return cid, p

    paths = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for cid, p in pool.map(work, ids):
            paths[cid] = p
    return paths


def main(argv):
    path = argv[1] if len(argv) > 1 else DEFAULT_XML
    if not os.path.exists(path):
        raise SystemExit(f"XMLTV file not found: {path}")

    print(f"Parsing {os.path.basename(path)} ...")
    channels, progs, days = parse_xmltv(path)
    print(f"  {len(channels)} channels, {sum(len(d) for d in progs.values())} "
          f"channel-days, {len(days)} dates")

    print("Downloading/embedding icons ...")
    icon_paths = download_all_icons(channels)
    got = sum(1 for p in icon_paths.values() if p)
    print(f"  {got}/{len(channels)} icons available")

    os.makedirs(OUT_DIR, exist_ok=True)
    index_channels = []
    for cid, meta in sorted(channels.items(), key=lambda kv: kv[1]["name"].lower()):
        by_date = progs.get(cid, {})
        count = sum(len(v) for v in by_date.values())
        fname = safe_id(cid) + ".json"
        if count:
            with open(os.path.join(OUT_DIR, fname), "w", encoding="utf-8") as f:
                json.dump({"id": cid, "name": meta["name"], "slug": meta["slug"],
                           "dates": by_date}, f, ensure_ascii=False)
        index_channels.append({
            "id": cid, "name": meta["name"], "slug": meta["slug"],
            "icon": icon_rel(icon_paths.get(cid)),
            "file": fname if count else None, "count": count,
        })

    index = {
        "generated": date.today().isoformat(),
        "days": days,
        "day_names": {d: RO_WEEKDAYS[date.fromisoformat(d).weekday()] for d in days},
        "channels": index_channels,
    }
    with open(os.path.join(OUT_DIR, "channels.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False)

    with_progs = sum(1 for c in index_channels if c["count"])
    print(f"Wrote {with_progs} per-channel JSON files + channels.json to "
          f"{os.path.relpath(OUT_DIR, HERE)}/")


if __name__ == "__main__":
    main(sys.argv)
