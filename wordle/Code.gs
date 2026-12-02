// Wordle-topplista för TCDAT25h-schema.
// Klistras in i Apps Script i ett Google Kalkylark (Tillägg → Apps Script).
// Resultaten hamnar i fliken "Resultat". Där kan du rätta eller ta bort rader när du vill.

// Byt till er egen gruppkod innan du distribuerar. Samma kod skrivs in på schemasidan.
const GROUP_CODE = "BYT-TILL-ER-KOD";

const SHEET = "Resultat";
const EPOCH = Date.UTC(2021, 5, 19); // Wordle nr 0

/** Kör en gång från editorn: skapar fliken och ger skriptet behörighet. */
function setup() {
  sheet_();
  Logger.log("Klart. Resultaten sparas i: " + spreadsheet_().getUrl());
}

// Fungerar både när skriptet ligger i ett kalkylark och när det skapats fristående
// på script.google.com (då skapas kalkylarket "Wordle-topplista" i din Drive).
function spreadsheet_() {
  const active = SpreadsheetApp.getActiveSpreadsheet();
  if (active) return active;
  const props = PropertiesService.getScriptProperties();
  const id = props.getProperty("SHEET_ID");
  if (id) return SpreadsheetApp.openById(id);
  const ss = SpreadsheetApp.create("Wordle-topplista");
  props.setProperty("SHEET_ID", ss.getId());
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
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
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

function doGet() {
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
