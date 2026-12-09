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
import shutil
import sys
import time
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
    "CM123A": "Linjär algebra",
    # VT2027. Elektronik läggs till när den dyker upp i TimeEdit.
    "CD141A": "Programvaruutveckling och projekt",
    "CD142A": "Digital- och datorteknik",
}

ROOM_RE = re.compile(
    r"id: (?P<id>.+?)\. Lokaltyp: (?P<kind>.+?)\. Byggnad: (?P<building>[^.]+?)"
    r"(?:\. (?P<floor>\d+))?"
    r"(?:\. Tillgänglighet: (?P<access>.+?))?"
    r"(?:\. Mazemap: (?P<map>\S+))?\s*$"
)
URL_RE = re.compile(r"https://\S+")


def fetch(url: str) -> str:
    # TimeEdit svarar ibland 502/503 en kort stund – försök igen några gånger innan vi ger upp.
    req = urllib.request.Request(url, headers={"User-Agent": "tcdat25h-schema/1.0"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                if r.status != 200:
                    raise RuntimeError(f"TimeEdit svarade {r.status}")
                return r.read().decode("utf-8")
        except Exception as err:
            if attempt == 4:
                raise
            wait = 15 * (attempt + 1)
            print(f"TimeEdit: {type(err).__name__} ({err}), försöker igen om {wait} s")
            time.sleep(wait)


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
        "retake": next((int(m.group(1)) for n in notes for m in [re.match(r"omtentamen\s*(\d+)", n, re.I)] if m), 0),
        "term": next((f"{m.group(1)}{m.group(2)}" for s in kurser + grupper for m in [re.search(r"-(HT|VT)(\d{4})", s)] if m), ""),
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


# ---------------------------------------------------------------- iCal-export

SITE_URL = os.environ.get("SITE_URL", "https://an3218.github.io/tcdat25h-schema/")
# Adressen till Wordle-topplistans Google Apps Script-webbapp (tom = topplistan döljs).
WORDLE_API = os.environ.get("WORDLE_API", "https://script.google.com/macros/s/AKfycbzHdeKMXs1YUW9K-VKmeLDFtB6mHxa4FDVB-cola1haEzhqydM8fUCcOWCk5myoSSrm0Q/exec")
# Kurser där man väljer grupp (seminarier m.m.). Övriga kurser visar alla grupper.
GROUP_COURSES = {"CM143A"}
SHORT = {"CM143A": "Analys II", "CD133A": "MDI", "CD131A": "Datakom", "CM132A": "Tillämpad fysik", "CM123A": "Linjär algebra", "CD141A": "Projekt", "CD142A": "Digitalteknik"}
ICS_BASE = "tcdat25h"


def group_no(g: str) -> str:
    m = re.search(r"-(\d+)$", g)
    return m.group(1) if m else ""


def group_courses(events: list) -> dict:
    """Kurser som har minst två grupper -> sorterade gruppnummer."""
    out = {}
    for e in events:
        for g in e["groups"]:
            n = group_no(g)
            if n and e["course"]:
                out.setdefault(e["course"], set()).add(n)
    return {c: sorted(ns) for c, ns in sorted(out.items()) if len(ns) > 1 and c in GROUP_COURSES}


def ics_name(choice: dict) -> str:
    """Samma namnregel som sidans JavaScript: tcdat25h[-kurs-gN...].ics"""
    parts = [f"-{c.lower()}-g{n}" for c, n in sorted(choice.items()) if n]
    return ICS_BASE + "".join(parts) + ".ics"


def ics_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def ics_fold(line: str) -> str:
    out, cur = [], b""
    for ch in line:
        b = ch.encode("utf-8")
        if len(cur) + len(b) > (75 if not out else 74):
            out.append(cur.decode("utf-8"))
            cur = b""
        cur += b
    out.append(cur.decode("utf-8"))
    return "\r\n ".join(out)


def ics_time(iso: str) -> str:
    return datetime.fromisoformat(iso).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def to_ics(events: list, title: str, stamp: str) -> str:
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//tcdat25h-schema//SV", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
        f"X-WR-CALNAME:{ics_escape(title)}", "X-WR-TIMEZONE:Europe/Stockholm",
        "REFRESH-INTERVAL;VALUE=DURATION:PT1H", "X-PUBLISHED-TTL:PT1H",
    ]
    for e in events:
        name = SHORT.get(e["course"], e["courseName"] or e["course"])
        if re.search("tentamen", e["kind"], re.I):
            summary = f"{e['kind']} {e['courseName'] or name}"
        else:
            summary = f"{name}: {e['kind']}" + (f" – {e['moment']}" if e["moment"] else "")
        rooms = []
        for r in e["rooms"]:
            rooms.append(r["id"] + (f" ({r['building']}" + (f" pl. {r['floor']}" if r["floor"] else "") + ")" if r["building"] else ""))
        desc = []
        if e["courseName"]:
            desc.append(f"Kurs: {e['courseName']} ({e['course']})")
        if e["moment"]:
            desc.append(f"Moment: {e['moment']}")
        if e["groups"]:
            desc.append("Grupp: " + ", ".join("Grupp " + group_no(g) for g in e["groups"] if group_no(g)))
        if e["teachers"]:
            desc.append("Lärare: " + ", ".join(e["teachers"]))
        desc += e["details"]
        desc += [f"{l['label']}: {l['url']}" for l in e["links"]]
        desc += [f"Karta {r['id']}: {r['map']}" for r in e["rooms"] if r["map"]]
        desc.append(f"Schema: {SITE_URL}")
        maps = [r["map"] for r in e["rooms"] if r["map"]]
        lines += [
            "BEGIN:VEVENT",
            f"UID:{e['uid'] or e['start'] + e['course']}",
            f"DTSTAMP:{stamp}",
            f"DTSTART:{ics_time(e['start'])}",
            f"DTEND:{ics_time(e['end'])}",
            f"SUMMARY:{ics_escape(summary)}",
            f"LOCATION:{ics_escape(', '.join(rooms))}",
            f"DESCRIPTION:{ics_escape(chr(10).join(desc))}",
        ]
        if maps:
            lines.append(f"URL:{maps[0]}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(ics_fold(l) for l in lines) + "\r\n"


def write_ics_files(events: list, outdir: Path, stamp: str) -> list:
    combos = [{}]  # en kalender för alla: hela klassens schema, alla grupper
    names = []
    for choice in combos:
        def keep(e):
            want = choice.get(e["course"])
            return not (want and e["groups"]) or any(group_no(g) == want for g in e["groups"])
        label = ", ".join(f"{SHORT.get(c, c)} grp {n}" for c, n in sorted(choice.items()) if n)
        title = "TCDAT25h" + (f" ({label})" if label else "")
        name = ics_name(choice)
        (outdir / name).write_text(to_ics([e for e in events if keep(e) and not e.get("cancelled")], title, stamp), encoding="utf-8", newline="")
        names.append(name)
    return names


def merge_exports(live: list) -> list:
    """Fyller på med manuellt exporterade TimeEdit-filer i extra/*.ics.

    Prenumerationen gäller alltid: exporterade pass används bara för dagar EFTER
    prenumerationens sista pass. När prenumerationen rullar fram tar den över av sig själv,
    så flyttade eller inställda pass rättas automatiskt.
    """
    files = sorted((HERE / "extra").glob("*.ics"))
    if not files:
        return live
    day = lambda iso: datetime.fromisoformat(iso).astimezone(TZ).date()
    cutoff = max((day(e["start"]) for e in live), default=datetime.now(TZ).date())
    uids = {e["uid"] for e in live}
    added = 0
    for f in files:
        _, extra = parse_ics(f.read_text(encoding="utf-8"))
        for e in extra:
            if e["uid"] in uids or day(e["start"]) <= cutoff:
                continue
            live.append(e)
            uids.add(e["uid"])
            added += 1
    print(f"Export: {added} pass efter {cutoff} lagda till från {', '.join(f.name for f in files)}")
    return live


# Canvas-sida per kurs (visas i detaljrutan när man klickar på ett pass).
CANVAS = {
    "CM143A": "https://mau.instructure.com/courses/24243",
    "CD133A": "https://mau.instructure.com/courses/20906",
    "CM132A": "https://mau.instructure.com/courses/21195",
    "CD131A": "https://mau.instructure.com/courses/20905",
    "CM123A": "https://mau.instructure.com/courses/21194",
}

CHANGE_DAYS = 3  # hur länge "Ändrat"/"Inställt" syns


def fetch_previous() -> dict:
    """Förra publicerade schedule.json (för historik, ändringar och kursnamn). Tom om den saknas."""
    try:
        req = urllib.request.Request(SITE_URL + "schedule.json", headers={"User-Agent": "tcdat25h-schema/1.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as err:
        print(f"Förra versionen kunde inte läsas ({err})")
        return {}


def term_key(term: str):
    m = re.fullmatch(r"(HT|VT)(\d{4})", term or "")
    return int(m.group(2)) * 2 + (m.group(1) == "HT") if m else None


def hide_future_terms(events: list) -> list:
    """Nästa termins kurser visas först när TimeEdit har deras riktiga schema, dvs. när kursen har ett pass
    inom 30 dagar. Innan dess ligger bara enstaka pass långt fram (demodag, tentagenomgång) och de döljs."""
    now = datetime.now(TZ)
    cur = now.year * 2 + 1 if now.month >= 8 else ((now.year - 1) * 2 + 1 if now.month == 1 and now.day < 15 else now.year * 2)
    soon = now + timedelta(days=30)
    later = {e["course"] for e in events if (term_key(e.get("term")) or 0) > cur}
    shown = {c for c in later if any(e["course"] == c and datetime.fromisoformat(e["start"]) <= soon for e in events)}
    hidden = later - shown
    if hidden:
        print("Döljer kommande kurser tills schemat finns:", ", ".join(sorted(hidden)))
    return [e for e in events if e.get("course") not in hidden]


def mark_changes(live: list, prev: dict) -> list:
    """Jämför prenumerationen med förra versionen och markerar flyttade, salsbytta och inställda pass."""
    now = datetime.now(timezone.utc)
    stamp = now.isoformat(timespec="seconds")
    fresh = lambda ch: ch and (now - datetime.fromisoformat(ch["at"])) < timedelta(days=CHANGE_DAYS)
    prev_events = [e for e in prev.get("events", []) if e.get("uid")]
    by_uid = {e["uid"]: e for e in prev_events if not e.get("cancelled")}
    rooms = lambda e: ", ".join(r["id"] for r in e.get("rooms", []))
    changed = 0
    for e in live:
        p = by_uid.get(e["uid"])
        if not p:
            continue
        moved = p["start"] != e["start"] or p["end"] != e["end"]
        room = rooms(p) != rooms(e)
        if moved or room:
            e["change"] = {"at": stamp, "time": moved, "room": room,
                           "fromStart": p["start"], "fromEnd": p["end"], "fromRooms": rooms(p)}
            changed += 1
        elif fresh(p.get("change")):
            e["change"] = p["change"]
    # Inställda: fanns i förra versionen, ligger fortfarande framåt och inom prenumerationens fönster, men saknas nu.
    live_uids = {e["uid"] for e in live}
    last_live = max((e["start"] for e in live), default="")
    future_prev = [e for e in prev_events if datetime.fromisoformat(e["start"]) > now]
    safe = live and len([e for e in live if datetime.fromisoformat(e["start"]) > now]) >= 0.5 * len([e for e in future_prev if not e.get("cancelled")])
    cancelled = 0
    for p in future_prev:
        if p["uid"] in live_uids or p["start"] > last_live:
            continue
        if p.get("cancelled"):
            if fresh(p.get("change")):
                live.append(p)
            continue
        if safe:
            live.append({**p, "cancelled": True, "change": {"at": stamp, "cancelled": True}})
            cancelled += 1
    print(f"Ändringar: {changed} flyttade/salsbyten, {cancelled} nya inställda")
    return live


def lookup_course_names(events: list, known: dict) -> dict:
    """Slår upp namn för okända kurskoder på utbildningsinfo.mau.se (benämning i kursplanen)."""
    import html as _html
    found = {}
    todo = {}
    for e in events:
        c = e.get("course")
        if c and c not in known and c not in todo:
            todo[c] = e.get("term", "")
    for code, term in todo.items():
        sems = []
        m = re.match(r"(HT|VT)(\d{4})", term or "")
        if m:
            sems.append(m.group(2) + ("2" if m.group(1) == "HT" else "1"))
        y = datetime.now(TZ).year
        sems += [f"{y}2", f"{y + 1}1", f"{y}1", f"{y - 1}2"]
        for sem in dict.fromkeys(sems):
            try:
                req = urllib.request.Request(f"https://utbildningsinfo.mau.se/kurs/kursplan/{code.lower()}/{sem}", headers={"User-Agent": "tcdat25h-schema/1.0"})
                with urllib.request.urlopen(req, timeout=10) as r:
                    txt = _html.unescape(re.sub(r"<[^>]+>", "\n", r.read().decode("utf-8", "replace")))
                lines = [l.strip() for l in txt.split("\n") if l.strip()]
                if "Benämning" in lines:
                    name = lines[lines.index("Benämning") + 1]
                    if name and len(name) < 80:
                        found[code] = name
                        break
            except Exception:
                continue
    if found:
        print("Kursnamn hittade: " + ", ".join(f"{c}={n}" for c, n in found.items()))
    return found


def keep_week_history(live: list, prev: dict | None = None) -> list:
    """Behåller veckans redan avslutade pass.

    TimeEdit-prenumerationen tar bort pass när de är slut. För att visa hela den aktuella
    veckan läser vi förra publicerade schedule.json (och manuella exporter) och behåller
    pass som redan har slutat, från måndag denna vecka. Nästa vecka faller de bort av sig själva.
    """
    now = datetime.now(TZ)
    monday = (now - timedelta(days=now.weekday())).date()
    day = lambda iso: datetime.fromisoformat(iso).astimezone(TZ).date()
    candidates = [e for e in (prev or {}).get("events", []) if not e.get("cancelled")]
    for f in sorted((HERE / "extra").glob("*.ics")):
        candidates += parse_ics(f.read_text(encoding="utf-8"))[1]
    uids = {e["uid"] for e in live}
    kept = 0
    for e in candidates:
        if e.get("uid") in uids:
            continue
        if monday <= day(e["start"]) and datetime.fromisoformat(e["end"]) <= now:
            live.append(e)
            uids.add(e["uid"])
            kept += 1
    print(f"Historik: {kept} avslutade pass från veckan (från {monday}) behållna")
    return live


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
    prev = fetch_previous()
    events = mark_changes(events, prev)
    events = merge_exports(events)
    events = keep_week_history(events, prev)
    events = hide_future_terms(events)
    names = {**COURSES, **{c: n for c, n in (prev.get("courses") or {}).items() if c not in COURSES}}
    names.update(lookup_course_names(events, names))
    for e in events:
        if not e.get("courseName") and names.get(e.get("course")):
            e["courseName"] = names[e["course"]]
    # Behåll allt från måndag den här veckan och framåt (förra veckan faller bort).
    now = datetime.now(TZ)
    monday = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    events = [e for e in events if datetime.fromisoformat(e["start"]) >= monday]
    events.sort(key=lambda e: (e["start"], e["course"]))

    now_utc = datetime.now(timezone.utc)
    data = {
        "generated": now_utc.isoformat(timespec="seconds"),
        "calendar": cal.get("X-WR-CALNAME", ""),
        "courses": names,
        "canvas": CANVAS,
        "events": events,
        "siteUrl": SITE_URL,
        "wordleApi": WORDLE_API,
        "icsBase": ICS_BASE,
        "icsGroups": group_courses(events),
        # Svensk namnsdagslängd, "MM-DD" -> namn (källa: sholiday.faboul.se)
        "namnsdagar": json.loads((HERE / "namnsdagar.json").read_text(encoding="utf-8")),
    }
    payload = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    html = (HERE / "template.html").read_text(encoding="utf-8").replace("__SCHEDULE_DATA__", payload)
    if not args.bare:
        html = (
            '<!doctype html>\n<html lang="sv">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
            '<link rel="manifest" href="manifest.webmanifest">\n'
            '<link rel="icon" type="image/png" sizes="32x32" href="favicon-32.png">\n'
            '<link rel="apple-touch-icon" href="apple-touch-icon.png">\n'
            '<meta name="theme-color" content="#ffffff">\n'
            '<meta name="mobile-web-app-capable" content="yes">\n'
            '<meta name="apple-mobile-web-app-capable" content="yes">\n'
            '<meta name="apple-mobile-web-app-title" content="Schema">\n'
            '<meta name="apple-mobile-web-app-status-bar-style" content="default">\n'
            "</head>\n<body>\n" + html + "\n</body>\n</html>\n"
        )

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"{len(events)} händelser -> {out}")
    if not args.bare:
        for f in (HERE / "static").glob("*"):
            if f.is_file():
                shutil.copyfile(f, out.parent / f.name)
        (out.parent / "schedule.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        import importlib.util as _ilu
        _spec = _ilu.spec_from_file_location("rooms", HERE / "rooms.py"); _rooms = _ilu.module_from_spec(_spec); _spec.loader.exec_module(_rooms)
        _rooms.build(out.parent, SITE_URL)
        names = write_ics_files(events, out.parent, now_utc.strftime("%Y%m%dT%H%M%SZ"))
        print(f"{len(names)} kalenderfiler: {', '.join(names)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
