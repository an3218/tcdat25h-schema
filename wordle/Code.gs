// TCDAT25h-schema: Wordle-topplista + lediga grupprum + automatisk uppdatering av sidan.
// Klistras in i Apps Script (Tillägg → Apps Script i kalkylarket "Wordle-topplista").
//
// Inställningar (Projektinställningar ⚙ → Skriptegenskaper), inget av detta ligger i koden:
//   GROUP_CODE   gruppkoden för Wordle (samma som ni skriver in på sidan)
//   ROOMS_URL    TimeEdit-prenumerationen för grupprummen (.ics)
//   GH_TOKEN     GitHub-nyckel som bara får starta arbetsflödet i an3218/tcdat25h-schema
//
// Kör "setup" en gång efter att du klistrat in koden (ger behörighet och startar 30-minuterstriggern).

const PROPS = PropertiesService.getScriptProperties();
const GROUP_CODE = PROPS.getProperty("GROUP_CODE") || "BYT-TILL-ER-KOD";
const GH_REPO = "an3218/tcdat25h-schema";
const GH_WORKFLOW = "update.yml";

const SHEET = "Resultat";
const EPOCH = Date.UTC(2021, 5, 19); // Wordle nr 0

/** Kör en gång från editorn: skapar fliken, ger behörighet och startar triggern var 30:e minut. */
function setup() {
  sheet_();
  for (const t of ScriptApp.getProjectTriggers()) {
    if (t.getHandlerFunction() === "triggerBuild") ScriptApp.deleteTrigger(t);
  }
  ScriptApp.newTrigger("triggerBuild").timeBased().everyMinutes(30).create();
  Logger.log("Klart. Resultaten sparas i: " + spreadsheet_().getUrl());
  Logger.log("Trigger: bygger sidan var 30:e minut. Testkör: " + (triggerBuild() ? "OK" : "misslyckades, kontrollera GH_TOKEN"));
  Logger.log("Grupprum: " + (PROPS.getProperty("ROOMS_URL") ? Object.keys(JSON.parse(rooms_(true)).busy).length + " rum med bokningar" : "ROOMS_URL saknas"));
}

// ---------------------------------------------------------------- GitHub: bygg sidan var 30:e minut

/** Startar GitHub-arbetsflödet som hämtar från TimeEdit och publicerar sidan. Körs av triggern. */
function triggerBuild() {
  const token = PROPS.getProperty("GH_TOKEN");
  if (!token) return false;
  const res = UrlFetchApp.fetch("https://api.github.com/repos/" + GH_REPO + "/actions/workflows/" + GH_WORKFLOW + "/dispatches", {
    method: "post",
    contentType: "application/json",
    headers: { Authorization: "Bearer " + token, Accept: "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28" },
    payload: JSON.stringify({ ref: "main" }),
    muteHttpExceptions: true,
  });
  return res.getResponseCode() === 204;
}

// ---------------------------------------------------------------- Grupprum: bara upptaget/ledigt

/** Hämtar rumsflödet från TimeEdit och returnerar bara tider (inga namn, kurser eller texter). */
function rooms_(fresh) {
  const cache = CacheService.getScriptCache();
  const hit = cache.get("rooms");
  if (hit && !fresh) return hit;
  if (hit && fresh) {
    // "Uppdatera" får hämta nytt högst var 30:e sekund, så att TimeEdit inte belastas.
    const age = Date.now() - new Date(JSON.parse(hit).generated).getTime();
    if (age < 30000) return hit;
  }
  const url = PROPS.getProperty("ROOMS_URL");
  if (!url) return JSON.stringify({ error: "ROOMS_URL saknas" });
  const text = UrlFetchApp.fetch(url, { muteHttpExceptions: true }).getContentText("UTF-8");
  const json = JSON.stringify(parseRooms_(text, Date.now()));
  cache.put("rooms", json, 120); // 2 minuter
  return json;
}

function parseRooms_(text, nowMs) {
  const t = text.replace(/\r\n/g, "\n").replace(/\n[ \t]/g, "");
  const iso = v => v.replace(/^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})\d{2}Z$/, "$1-$2-$3T$4:$5+00:00");
  const from = nowMs - 36e5 * 24, to = nowMs + 36e5 * 24 * 9;
  const busy = {};
  for (const block of t.split("BEGIN:VEVENT").slice(1)) {
    const get = k => { const m = block.match(new RegExp("^" + k + "(?:;[^:]*)?:(.*)$", "m")); return m ? m[1] : ""; };
    const s = get("DTSTART"), e = get("DTEND");
    if (!/^\d{8}T\d{6}Z$/.test(s) || !/^\d{8}T\d{6}Z$/.test(e)) continue;
    const S = iso(s), E = iso(e);
    if (new Date(E).getTime() < from || new Date(S).getTime() > to) continue;
    const kind = /Studentbokning/.test(get("SUMMARY")) ? "s" : "u";
    const ids = get("LOCATION").match(/id: ([A-Z]{2}:[A-Za-z0-9]+)/g) || [];
    for (const raw of ids) {
      const id = raw.slice(4);
      (busy[id] = busy[id] || []).push([S, E, kind]);
    }
  }
  // DTSTAMP = när TimeEdit senast gjorde om flödet (sker ungefär var 30:e minut för alla länkar).
  const st = t.match(/^DTSTAMP:(\d{8}T\d{6}Z)$/m);
  return { generated: new Date(nowMs).toISOString(), stamp: st ? iso(st[1]) : null, busy };
}

// ---------------------------------------------------------------- Wordle

// Fungerar både när skriptet ligger i ett kalkylark och när det skapats fristående
// på script.google.com (då skapas kalkylarket "Wordle-topplista" i din Drive).
function spreadsheet_() {
  const active = SpreadsheetApp.getActiveSpreadsheet();
  if (active) return active;
  const id = PROPS.getProperty("SHEET_ID");
  if (id) return SpreadsheetApp.openById(id);
  const ss = SpreadsheetApp.create("Wordle-topplista");
  PROPS.setProperty("SHEET_ID", ss.getId());
  return ss;
}

function sheet_() {
  const ss = spreadsheet_();
  let sh = ss.getSheetByName(SHEET);
  if (!sh) {
    sh = ss.insertSheet(SHEET);
    sh.appendRow(["Tid", "Namn", "Wordle", "Försök (7 = X)", "Rutnät"]);
    sh.setFrozenRows(1);
  }
  return sh;
}

function todayNumber_() {
  const d = Utilities.formatDate(new Date(), "Europe/Stockholm", "yyyy-MM-dd").split("-").map(Number);
  return Math.round((Date.UTC(d[0], d[1] - 1, d[2]) - EPOCH) / 864e5);
}

function out_(obj) {
  return ContentService.createTextOutput(typeof obj === "string" ? obj : JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

function list_(sh) {
  const rows = sh.getDataRange().getValues().slice(1);
  return {
    today: todayNumber_(),
    results: rows
      .filter(r => String(r[1]).trim() !== "" && Number(r[2]) > 0)
      .map(r => ({
        name: String(r[1]).replace(/^'/, ""),
        n: Number(r[2]),
        g: Number(r[3]),
        grid: String(r[4] || ""),
        ts: r[0] instanceof Date ? r[0].toISOString() : String(r[0]),
      })),
  };
}

function doGet(e) {
  const p = (e && e.parameter) || {};
  if (p.action === "rooms") {
    try { return out_(rooms_(p.fresh === "1")); } catch (err) { return out_({ error: "Kunde inte hämta grupprummen." }); }
  }
  return out_({ ok: true, service: "wordle-topplista", today: todayNumber_() });
}

function doPost(e) {
  let req;
  try {
    req = JSON.parse(e.postData.contents);
  } catch (err) {
    return out_({ ok: false, error: "Ogiltig förfrågan." });
  }
  if (String(req.code || "").trim().toLowerCase() !== GROUP_CODE.trim().toLowerCase()) {
    return out_({ ok: false, error: "Fel gruppkod.", badCode: true });
  }
  const sh = sheet_();

  if (req.action === "submit") {
    const name = String(req.name || "").replace(/\s+/g, " ").trim();
    // Bokstäver/siffror först (inga formler som =, +, -, @), max 20 tecken.
    if (!/^[\p{L}\p{N}][\p{L}\p{N} ._-]{0,19}$/u.test(name)) {
      return out_({ ok: false, error: "Namnet får bara innehålla bokstäver, siffror, mellanslag, punkt och bindestreck (max 20 tecken)." });
    }
    const n = Number(req.n), g = Number(req.g), today = todayNumber_();
    if (!Number.isInteger(n) || n > today || n < today - 1) {
      return out_({ ok: false, error: "Det där är inte dagens Wordle (nr " + today + ")." });
    }
    if (!Number.isInteger(g) || g < 1 || g > 7) {
      return out_({ ok: false, error: "Kunde inte läsa antal försök." });
    }
    let grid = String(req.grid || "").slice(0, 120);
    if (!/^[⬛⬜\u{1F7E9}\u{1F7E8}\u{1F7E6}\u{1F7E7}\n]*$/u.test(grid)) grid = "";

    const lock = LockService.getScriptLock();
    lock.waitLock(10000);
    try {
      const rows = sh.getDataRange().getValues().slice(1);
      const dup = rows.some(r => String(r[1]).replace(/^'/, "").toLowerCase() === name.toLowerCase() && Number(r[2]) === n);
      if (dup) return out_({ ok: false, error: name + " har redan skickat in Wordle nr " + n + ".", dup: true, ...list_(sh) });
      sh.appendRow([new Date(), name, n, g, grid]);
    } finally {
      lock.releaseLock();
    }
    return out_({ ok: true, saved: true, ...list_(sh) });
  }

  return out_({ ok: true, ...list_(sh) });
}
