#!/usr/bin/env python3
"""Hämtar TCDAT25h-schemat från TimeEdit (iCal-prenumeration) och bygger site/index.html.

Prenumerationslänken läses från miljövariabeln TIMEEDIT_ICS_URL, annars från filen .ics-url
bredvid skriptet. Med --ics FIL läses en redan nedladdad .ics-fil i stället.
Bara Pythons standardbibliotek används.
"""
import argparse
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
TZ = ZoneInfo("Europe/Stockholm")

# Kursnamn från utbildningsinfo.mau.se. Okända koder visas bara som kod.
COURSES = {
    "CM143A": "Analys II",
    "CD133A": "Människa-datorinteraktion",
    "CD131A": "Datakommunikation",
    "CM132A": "Tillämpad fysik",
}

ROOM_RE = re.compile(
    r"id: (?P<id>.+?)\. Lokaltyp: (?P<kind>.+?)\. Byggnad: (?P<building>[^.]+?)"
    r"(?:\. (?P<floor>\d+))?"
    r"(?:\. Tillgänglighet: (?P<access>.+?))?"
    r"(?:\. Mazemap: (?P<map>\S+))?\s*$"
)
URL_RE = re.compile(r"https://\S+")


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "tcdat25h-schema/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        if r.status != 200:
            raise RuntimeError(f"TimeEdit svarade {r.status}")
        return r.read().decode("utf-8")


def unescape(s: str) -> str:
    return s.replace("\\n", "\n").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\").strip()


def parse_dt(v: str) -> datetime:
    if v.endswith("Z"):
        return datetime.strptime(v, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    return datetime.strptime(v, "%Y%m%dT%H%M%S").replace(tzinfo=TZ)


def course_code(full: str) -> str:
    return full.split("-")[0].strip()


def parse_event(block: str) -> dict:
    props = {}
    for line in block.split("\n"):
        m = re.match(r"^([A-Z-]+)(?:;[^:]*)?:(.*)$", line)
        if m:
            props[m.group(1)] = m.group(2)

    kurser, grupper, larare, other = [], [], [], []
    # Dela på escapade kommatecken så att text med vanliga komman hålls ihop.
    for part in re.split(r"\\, ?", props.get("SUMMARY", "")):
        part = unescape(part)
        if not part:
            continue
        key, _, val = part.partition(": ")
        if key == "Kurs":
            kurser.append(val)
        elif key == "Grupp":
            grupper.append(val)
        elif key == "Lärare":
            larare.append(val)
        elif key == "Program":
            pass
        else:
            other.append(part)

    links = []
    notes = []
    for o in other:
        url = URL_RE.search(o)
        if url:
            label = o[: url.start()].rstrip(" :!") or "Länk"
            links.append({"label": label, "url": url.group(0)})
        else:
            notes.append(o)

    if any("tentamen" in n.lower() for n in notes + [l["label"] for l in links]):
        kind = "Omtentamen" if any(n.lower().startswith("omtentamen") for n in notes) else "Tentamen"
        details = [n for n in notes if not n.lower().startswith("omtentamen")]
    else:
        kind = notes[-1] if notes else "Aktivitet"
        details = notes[:-1]

    codes = [course_code(k) for k in kurser] + [course_code(g) for g in grupper]
    known = [c for c in codes if c in COURSES]
    code = (known or codes or [""])[0]

    moment = ""
    rooms = []
    for seg in unescape(props.get("LOCATION", "")).split("\n"):
        seg = seg.strip()
        if seg.startswith("Momenttext:"):
            moment = seg.split(":", 1)[1].strip()
            continue
        m = ROOM_RE.match(seg)
        if m:
            d = m.groupdict()
            rid = d["id"]
            rooms.append({
                "id": rid.split(":", 1)[1] if ":" in rid else rid,
                "kind": d["kind"],
                "building": "" if d["building"] == "All" else d["building"],
                "floor": d["floor"] or "",
                "access": d["access"] or "",
                "map": d["map"] or "",
            })
        elif seg:
            rooms.append({"id": seg, "kind": "", "building": "", "floor": "", "access": "", "map": ""})

    return {
        "uid": props.get("UID", ""),
        "start": parse_dt(props["DTSTART"]).isoformat(),
        "end": parse_dt(props["DTEND"]).isoformat(),
        "kind": kind,
        "course": code,
        "courseName": COURSES.get(code, ""),
        "groups": [g for g in grupper],
        "teachers": larare,
        "moment": moment,
        "details": details,
        "links": links,
        "rooms": rooms,
    }


def parse_ics(text: str) -> tuple[dict, list]:
    text = text.replace("\r\n", "\n").replace("\n ", "").replace("\n\t", "")
    head = text.split("BEGIN:VEVENT", 1)[0]
    cal = {}
    for key in ("X-WR-CALNAME", "X-WR-CALDESC"):
        m = re.search(rf"^{key}:(.*)$", head, re.M)
        cal[key] = unescape(m.group(1)) if m else ""
    events = [parse_event(b.split("END:VEVENT")[0]) for b in text.split("BEGIN:VEVENT")[1:]]
    return cal, events


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ics", help="läs en lokal .ics-fil i stället för att hämta")
    ap.add_argument("--out", default=str(HERE / "site" / "index.html"))
    ap.add_argument("--bare", action="store_true", help="utan <!doctype>/<head>-skal (för claude.ai-artifact)")
    args = ap.parse_args()

    if args.ics:
        text = Path(args.ics).read_text(encoding="utf-8")
    else:
        url = os.environ.get("TIMEEDIT_ICS_URL", "").strip()
        if not url and (HERE / ".ics-url").exists():
            url = (HERE / ".ics-url").read_text().strip()
        if not url:
            print("Ingen prenumerationslänk: sätt TIMEEDIT_ICS_URL eller skapa .ics-url", file=sys.stderr)
            return 1
        text = fetch(url)

    if "BEGIN:VCALENDAR" not in text:
        print("Svaret från TimeEdit var ingen kalender (fel länk eller utgången prenumeration?)", file=sys.stderr)
        return 1

    cal, events = parse_ics(text)
    # Behåll allt från början av dagens datum och framåt.
    today = datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    events = [e for e in events if datetime.fromisoformat(e["end"]) >= today]
    events.sort(key=lambda e: (e["start"], e["course"]))

    data = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "calendar": cal.get("X-WR-CALNAME", ""),
        "courses": COURSES,
        "events": events,
    }
    payload = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    html = (HERE / "template.html").read_text(encoding="utf-8").replace("__SCHEDULE_DATA__", payload)
    if not args.bare:
        html = (
            '<!doctype html>\n<html lang="sv">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
            "</head>\n<body>\n" + html + "\n</body>\n</html>\n"
        )

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"{len(events)} händelser -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
