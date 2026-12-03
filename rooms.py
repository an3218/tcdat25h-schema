"""Grupprum i Niagara, Orkanen och Orkanenbiblioteket: bygger site/rooms.json med bara upptaget/ledigt.

Källa: en TimeEdit-prenumeration (rullande 4 veckor) för de 61 grupprummen, i miljövariabeln
ROOMS_ICS_URL eller filen .rooms-url. Inga namn, kurser eller lärare sparas – bara tider.
"""
import json
import os
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
TZ = ZoneInfo("Europe/Stockholm")

# Rum -> antal platser. "lib" = Orkanenbiblioteket (egen bokningssida och regler).
ROOMS = {
    "NI:A0301": 16, "NI:A0304": 10, "NI:A0305": 10, "NI:A0322": 15, "NI:A0401": 16, "NI:A0422": 16, "NI:A0515": 10,
    "NI:A0614": 12, "NI:B0303": 10, "NI:B0305": 15, "NI:B0314": 20, "NI:B0317": 20, "NI:B0321": 6, "NI:C0205": 20,
    "NI:C0301": 20, "NI:C0305": 10, "NI:C0306": 16, "NI:C0309": 16, "NI:C0312": 16, "NI:C0325": 6, "NI:C0401": 10,
    "NI:C0402": 10,
    "OR:B230a": 16, "OR:B231a": 10, "OR:B338": 20, "OR:B422": 16, "OR:C232": 20, "OR:C235": 12, "OR:C236": 12,
    "OR:C331": 5, "OR:C332": 5, "OR:C477": 20, "OR:D429": 6, "OR:D430": 4, "OR:D431": 4, "OR:D432": 4, "OR:D436": 8,
    "OR:D438": 6, "OR:E235": 12, "OR:E336": 12, "OR:E337": 18, "OR:F416": 16,
}
LIB = {"OR:B532": 4, "OR:B533": 4, "OR:B534": 4, "OR:B535": 4, "OR:B536": 4, "OR:B537": 4, "OR:B538": 10,
       "OR:C574": 5, "OR:D574": 5, "OR:E532": 4, "OR:E533": 4, "OR:E534": 4, "OR:E535": 4, "OR:E536": 4,
       "OR:E537": 4, "OR:E538": 4, "OR:E539": 4, "OR:E540": 4, "OR:E541": 6}
BOOK = {
    "Niagara": "https://cloud.timeedit.net/se_mau/web/student/ri1Q1.html",
    "Orkanen": "https://cloud.timeedit.net/se_mau/web/student/ri1Q1.html",
    "Orkanenbiblioteket": "https://cloud.timeedit.net/se_mau/web/student/ri1Q2.html",
}
RULES = {
    "Niagara": "Max 3 h 45 min per 48 h. Checka in ±15 min.",
    "Orkanen": "Max 3 h 45 min per 48 h. Checka in ±15 min.",
    "Orkanenbiblioteket": "Max 2 h per dag, en vecka i förväg. Checka in ±15 min.",
}
ROOM_RE = re.compile(r"id: ([A-Z]{2}:[A-Za-z0-9]+)\. Lokaltyp: [^.]+\. Byggnad: [^.]+?(?:\. Våning: \d+)?(?:\. Mazemap: (https://\S+))?(?=\s|\\n|$)")


def area_of(rid: str) -> str:
    return "Orkanenbiblioteket" if rid in LIB else ("Niagara" if rid.startswith("NI:") else "Orkanen")


def floor_of(rid: str) -> str:
    m = re.match(r"[A-Z]{2}:[A-Z](\d)", rid)
    if not m:
        return ""
    if rid.startswith("NI:"):
        m2 = re.match(r"NI:[A-Z]0?(\d)", rid)
        return m2.group(1) if m2 else ""
    return m.group(1)


def parse(text: str) -> tuple[dict, dict]:
    text = text.replace("\r\n", "\n").replace("\n ", "")
    maps, busy = {}, {}
    for block in text.split("BEGIN:VEVENT")[1:]:
        p = dict(re.findall(r"^([A-Z-]+)(?:;[^:]*)?:(.*)$", block, re.M))
        try:
            s = datetime.strptime(p["DTSTART"], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            e = datetime.strptime(p["DTEND"], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        except (KeyError, ValueError):
            continue
        kind = "s" if "Studentbokning" in p.get("SUMMARY", "") else "u"   # s = studentbokning, u = undervisning/övrigt
        for rid, mp in ROOM_RE.findall(p.get("LOCATION", "")):
            if rid not in ROOMS and rid not in LIB:
                continue
            if mp:
                maps[rid] = mp
            busy.setdefault(rid, []).append([s.isoformat(timespec="minutes"), e.isoformat(timespec="minutes"), kind])
    return maps, busy


def build(outdir: Path, site_url: str) -> None:
    url = os.environ.get("ROOMS_ICS_URL", "").strip()
    if not url and (HERE / ".rooms-url").exists():
        url = (HERE / ".rooms-url").read_text().strip()
    if not url:
        print("Grupprum: ingen ROOMS_ICS_URL, hoppar över")
        return
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "tcdat25h-schema/1.0"})
        with urllib.request.urlopen(req, timeout=40) as r:
            text = r.read().decode("utf-8")
        if "BEGIN:VCALENDAR" not in text:
            raise ValueError("ingen kalender")
    except Exception as err:
        # Behåll förra versionen hellre än att visa allt som ledigt.
        print(f"Grupprum: kunde inte hämta ({err}), försöker behålla förra rooms.json")
        try:
            with urllib.request.urlopen(site_url + "rooms.json", timeout=20) as r:
                (outdir / "rooms.json").write_bytes(r.read())
        except Exception:
            pass
        return
    maps, busy = parse(text)
    now = datetime.now(TZ)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=9)
    rooms = []
    for rid, seats in list(ROOMS.items()) + list(LIB.items()):
        rooms.append({"id": rid, "area": area_of(rid), "floor": floor_of(rid), "seats": seats, "map": maps.get(rid, "")})
    keep = {}
    for rid, lst in busy.items():
        lst = sorted({tuple(x) for x in lst if datetime.fromisoformat(x[1]) > start and datetime.fromisoformat(x[0]) < end})
        keep[rid] = [list(x) for x in lst]
    data = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "rooms": rooms, "busy": keep,
            "book": BOOK, "rules": RULES}
    (outdir / "rooms.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Grupprum: {len(rooms)} rum, {sum(len(v) for v in keep.values())} bokningar -> rooms.json")
