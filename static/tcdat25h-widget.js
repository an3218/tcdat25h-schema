// TCDAT25h-schema som hemskärmswidget för iPhone.
// Kräver appen Scriptable (gratis i App Store). Klistra in hela filen som ett nytt skript,
// lägg sedan till en Scriptable-widget på hemskärmen och välj det här skriptet.
//
// ---------- Inställningar ----------
// Din grupp per kurs: "" = alla grupper, "1" eller "2".
const GROUPS = { CM143A: "", CD133A: "" };
// Kurskoder som inte ska visas, t.ex. ["CM132A"].
const HIDE = [];
// ------------------------------------

const SITE = "https://an3218.github.io/tcdat25h-schema/";
const SHORT = { CM143A: "Analys II", CD133A: "MDI", CD131A: "Datakom", CM132A: "Tillämpad fysik" };

const C = {
  bg: Color.dynamic(new Color("#ffffff"), new Color("#1c1c1e")),
  text: Color.dynamic(new Color("#333333"), new Color("#f2f2f2")),
  muted: Color.dynamic(new Color("#777777"), new Color("#a0a0a0")),
  head: Color.dynamic(new Color("#336633"), new Color("#8fd18f")),
  room: Color.dynamic(new Color("#006699"), new Color("#5ab4e6")),
  exam: Color.dynamic(new Color("#a32020"), new Color("#ff7b7b")),
  yellow: new Color("#fed700"),
};

// ---------- data ----------
const fm = FileManager.local();
const cachePath = fm.joinPath(fm.cacheDirectory(), "tcdat25h-schedule.json");

async function loadData() {
  try {
    const req = new Request(SITE + "schedule.json");
    req.timeoutInterval = 15;
    const data = await req.loadJSON();
    if (!data || !Array.isArray(data.events)) throw new Error("ogiltig data");
    fm.writeString(cachePath, JSON.stringify(data));
    return { data, offline: false };
  } catch (e) {
    if (fm.fileExists(cachePath)) return { data: JSON.parse(fm.readString(cachePath)), offline: true };
    return { data: null, offline: true };
  }
}

const groupNo = g => (g.match(/-(\d+)$/) || [])[1];
const isExam = e => /tentamen/i.test(e.kind);
const isDeadline = e => /inlämning/i.test(e.kind);
function visible(e) {
  if (e.course && HIDE.includes(e.course)) return false;
  const want = GROUPS[e.course];
  if (want && e.groups && e.groups.length) return e.groups.some(g => groupNo(g) === want);
  return true;
}
function roomText(e) {
  if (!e.rooms || !e.rooms.length) return "";
  return e.rooms.map(r => (!r.building && /^(Digital|Canvas)$/.test(r.id)) ? (r.id === "Canvas" ? "Canvas" : "Digitalt") : r.id).join(", ");
}
function buildingText(e) {
  const b = [...new Set((e.rooms || []).map(r => r.building).filter(Boolean))];
  return b.join(", ");
}
const title = e => (isExam(e) ? e.kind + " " : "") + (SHORT[e.course] || e.courseName || e.course || e.kind);
const what = e => isExam(e) ? "" : (e.moment ? e.kind + ": " + e.moment : e.kind);

// ---------- dates ----------
const tf = new DateFormatter(); tf.locale = "sv_SE"; tf.dateFormat = "HH:mm";
const df = new DateFormatter(); df.locale = "sv_SE"; df.dateFormat = "EEE d MMM";
const hm = d => tf.string(d);
const dayKey = d => d.getFullYear() + "-" + (d.getMonth() + 1) + "-" + d.getDate();
function dayLabel(d, now) {
  const t = new Date(now); t.setHours(0, 0, 0, 0);
  const x = new Date(d); x.setHours(0, 0, 0, 0);
  const diff = Math.round((x - t) / 864e5);
  if (diff === 0) return "Idag";
  if (diff === 1) return "Imorgon";
  const s = df.string(d);
  return s.charAt(0).toUpperCase() + s.slice(1);
}
function rel(ms) {
  const m = Math.round(ms / 60000);
  if (m < 60) return m + " min";
  const h = Math.floor(m / 60), r = m % 60;
  if (h < 24) return h + " h" + (r ? " " + r + " min" : "");
  const d = Math.round(h / 24);
  return d + (d === 1 ? " dag" : " dagar");
}

// ---------- widget ----------
function addText(stack, text, font, color, lines) {
  const t = stack.addText(text);
  t.font = font; t.textColor = color;
  if (lines) t.lineLimit = lines;
  t.minimumScaleFactor = 0.8;
  return t;
}

function header(w, data, offline, now) {
  const row = w.addStack();
  row.centerAlignContent();
  addText(row, "TCDAT25h", Font.boldSystemFont(12), C.head);
  row.addSpacer();
  if (data && data.generated) {
    const age = now - new Date(data.generated);
    addText(row, (offline ? "offline · " : "") + hm(new Date(data.generated)), Font.systemFont(10), age > 26 * 3600e3 ? C.exam : C.muted);
  }
  const line = w.addStack();
  line.size = new Size(0, 2);
  line.backgroundColor = C.yellow;
  line.addSpacer();
  w.addSpacer(6);
}

function bigEvent(w, e, now) {
  const ongoing = e.s <= now && e.e > now;
  const label = ongoing ? "PÅGÅR · slutar " + hm(e.e) : "NÄSTA · " + dayLabel(e.s, now) + " " + hm(e.s) + " (om " + rel(e.s - now) + ")";
  addText(w, label, Font.semiboldSystemFont(9), ongoing ? C.head : C.muted, 1);
  w.addSpacer(2);
  addText(w, title(e), Font.boldSystemFont(15), isExam(e) ? C.exam : C.text, 1);
  const room = roomText(e);
  if (room) {
    const r = w.addStack();
    r.bottomAlignContent();
    addText(r, room, Font.boldSystemFont(20), C.room, 1);
    const b = buildingText(e);
    if (b) { r.addSpacer(4); addText(r, b, Font.systemFont(11), C.room, 1); }
  }
  addText(w, hm(e.s) + "–" + hm(e.e) + (what(e) ? " · " + what(e) : ""), Font.systemFont(11), C.muted, 2);
}

const wd = new DateFormatter(); wd.locale = "sv_SE"; wd.dateFormat = "EEE";
function row(w, e, now, withDay) {
  const r = w.addStack();
  r.centerAlignContent();
  const t = r.addStack();
  const otherDay = withDay && dayKey(e.s) !== dayKey(now);
  t.size = new Size(otherDay ? 70 : 42, 0);
  addText(t, (otherDay ? wd.string(e.s) + " " : "") + hm(e.s), Font.mediumMonospacedSystemFont(11), e.e <= now ? C.muted : C.text);
  r.addSpacer(4);
  addText(r, title(e), Font.semiboldSystemFont(12), isExam(e) ? C.exam : C.text, 1);
  r.addSpacer(6);
  const room = roomText(e);
  if (room) addText(r, room, Font.boldSystemFont(12), C.room, 1);
  r.addSpacer();
}

async function build() {
  const now = new Date();
  const { data, offline } = await loadData();
  const w = new ListWidget();
  w.backgroundColor = C.bg;
  w.setPadding(12, 14, 12, 14);
  w.url = SITE;
  w.refreshAfterDate = new Date(now.getTime() + 15 * 60e3);

  header(w, data, offline, now);
  if (!data) {
    addText(w, "Kunde inte hämta schemat. Kontrollera nätet.", Font.systemFont(12), C.muted);
    return w;
  }

  const evs = data.events.map(e => ({ ...e, s: new Date(e.start), e: new Date(e.end) }))
    .filter(e => visible(e) && !isDeadline(e) && e.e > now)
    .sort((a, b) => a.s - b.s);
  const fam = config.widgetFamily || "large";

  if (!evs.length) {
    addText(w, "Inga fler pass inlagda.", Font.semiboldSystemFont(13), C.text);
    addText(w, "Nya scheman dyker upp här automatiskt.", Font.systemFont(11), C.muted);
    return w;
  }

  bigEvent(w, evs[0], now);
  if (fam === "small") { w.addSpacer(); return w; }

  const rest = evs.slice(1, fam === "medium" ? 3 : 10);
  if (rest.length) {
    w.addSpacer(8);
    let lastDay = dayKey(evs[0].s);
    for (const e of rest) {
      const k = dayKey(e.s);
      if (k !== lastDay && fam !== "medium") {
        w.addSpacer(4);
        addText(w, dayLabel(e.s, now), Font.boldSystemFont(10), C.head);
        w.addSpacer(2);
        lastDay = k;
      } else if (k !== lastDay) lastDay = k;
      row(w, e, now, fam === "medium");
      w.addSpacer(3);
    }
  }
  w.addSpacer();
  return w;
}

const widget = await build();
if (config.runsInWidget) Script.setWidget(widget);
else await widget.presentLarge();
Script.complete();
