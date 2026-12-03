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
# TimeEdit-id per rum, för direktlänk till bokningen av just det rummet.
TE_ID = {"NI:A0301": "50464.4", "NI:A0304": "50437.4", "NI:A0305": "50444.4", "NI:A0322": "50466.4", "NI:A0401": "50458.4", "NI:A0422": "50430.4", "NI:A0515": "50481.4", "NI:A0614": "50486.4", "NI:B0303": "50467.4", "NI:B0305": "50468.4", "NI:B0314": "50470.4", "NI:B0317": "50438.4", "NI:B0321": "50439.4", "NI:C0205": "50463.4", "NI:C0301": "50440.4", "NI:C0305": "50441.4", "NI:C0306": "50442.4", "NI:C0309": "50443.4", "NI:C0312": "50454.4", "NI:C0325": "50457.4", "NI:C0401": "50471.4", "NI:C0402": "50472.4", "OR:B230a": "50504.4", "OR:B231a": "50505.4", "OR:B338": "50526.4", "OR:B422": "50581.4", "OR:C232": "50510.4", "OR:C235": "50512.4", "OR:C236": "50513.4", "OR:C331": "50624.4", "OR:C332": "50625.4", "OR:C477": "50590.4", "OR:D429": "50592.4", "OR:D430": "50593.4", "OR:D431": "50594.4", "OR:D432": "50634.4", "OR:D436": "50596.4", "OR:D438": "50597.4", "OR:E235": "50519.4", "OR:E336": "50552.4", "OR:E337": "50553.4", "OR:F416": "50612.4", "OR:B532": "50296.4", "OR:B533": "50302.4", "OR:B534": "50303.4", "OR:B535": "50304.4", "OR:B536": "50305.4", "OR:B537": "50306.4", "OR:B538": "50307.4", "OR:C574": "50314.4", "OR:D574": "50315.4", "OR:E532": "50316.4", "OR:E533": "50317.4", "OR:E534": "50318.4", "OR:E535": "50319.4", "OR:E536": "50320.4", "OR:E537": "50323.4", "OR:E538": "50324.4", "OR:E539": "50325.4", "OR:E540": "50370.4", "OR:E541": "50371.4"}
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
        rooms.append({"id": rid, "area": area_of(rid), "floor": floor_of(rid), "seats": seats, "map": maps.get(rid, ""), "te": TE_ID.get(rid, "")})
    keep = {}
    for rid, lst in busy.items():
        lst = sorted({tuple(x) for x in lst if datetime.fromisoformat(x[1]) > start and datetime.fromisoformat(x[0]) < end})
        keep[rid] = [list(x) for x in lst]
    st = re.search(r"^DTSTAMP:(\d{8}T\d{6}Z)", text, re.M)   # när TimeEdit senast gjorde om flödet
    stamp = datetime.strptime(st.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).isoformat(timespec="seconds") if st else None
    data = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "stamp": stamp, "rooms": rooms, "busy": keep,
            "book": BOOK, "rules": RULES}
    (outdir / "rooms.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Grupprum: {len(rooms)} rum, {sum(len(v) for v in keep.values())} bokningar -> rooms.json")
