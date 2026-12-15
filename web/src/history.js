// Suggestion history: stored in the server's database under the logged-in account (shared by every device
// logged in to it). Logged out, or when the server has no database, it stays in this browser's localStorage
// and moves into the account at the next login.
// Exporting to CSV only downloads a file: nothing is removed from the history.
// Suggestions are kept KEEP_DAYS days (Vietnam dates, today included); winning Power 6/55 / Mega 6/45
// suggestions stay for good in the server's suggestion_result table (`savedWins`).
import { ref, watch } from "vue";
import { authHeaders, loadUser, onAuthChange, user } from "./auth";

const KEY = "vietlott.suggestions.v1";
localStorage.removeItem("vietlott.history.key"); // write key of an older version, no longer used
const MAX_LOCAL = 300;
export const KEEP_DAYS = 7;

/** Suggestions created before this ISO time are dropped: the start (Vietnam time) of the oldest kept day. */
export function keepCutoff(now = Date.now()) {
  const vn = new Date(now + 7 * 3600 * 1000);
  const start = Date.UTC(vn.getUTCFullYear(), vn.getUTCMonth(), vn.getUTCDate() - (KEEP_DAYS - 1)) - 7 * 3600 * 1000;
  return new Date(start).toISOString();
}
const recent = (list) => {
  const cut = keepCutoff();
  return list.filter((e) => e.created_at >= cut);
};

function readLocal() {
  try {
    return JSON.parse(localStorage.getItem(KEY) || "[]");
  } catch {
    return [];
  }
}

export const history = ref([]); // every entry, newest first
export const storage = ref("loading"); // loading | server | local
export const storageNote = ref("");
export const syncError = ref("");
export const needsLogin = ref(false); // the server has a database: log in to keep the history there
export const savedWins = ref([]); // winning 6/55 / 6/45 suggestions stored in the database

watch(
  history,
  (v) => {
    if (storage.value === "local") localStorage.setItem(KEY, JSON.stringify(v.slice(0, MAX_LOCAL)));
  },
  { deep: true },
);

async function call(method, path, body) {
  const headers = { "Content-Type": "application/json", ...authHeaders() };
  const res = await fetch(`/api/history${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  if (!res.ok) {
    let detail = await res.text();
    try {
      detail = JSON.parse(detail).detail ?? detail;
    } catch {
      /* not JSON */
    }
    const err = new Error(detail);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

// a write to the server: keep the screen as it is and show the error if it fails
async function write(method, path, body) {
  if (storage.value !== "server") return;
  try {
    syncError.value = "";
    await call(method, path, body);
  } catch (e) {
    syncError.value = `Không lưu được lên database: ${e.message}`;
    await loadHistory(); // show what the database really holds
  }
}

function useLocal(note, login) {
  storage.value = "local";
  storageNote.value = note;
  needsLogin.value = login;
  history.value = recent(readLocal());
  savedWins.value = [];
}

/** Load the account's history; after a login, moves the entries kept in this browser into the account. */
export async function loadHistory() {
  syncError.value = "";
  if (!user.value) {
    useLocal("trình duyệt này", true);
    return;
  }
  try {
    const res = await call("GET", "");
    storage.value = "server";
    needsLogin.value = false;
    storageNote.value = `tài khoản ${res.user.username} (${res.backend === "postgres" ? "database Postgres" : "database SQLite"})`;
    const local = readLocal();
    if (local.length) {
      await call("POST", "", local);
      localStorage.removeItem(KEY);
      history.value = (await call("GET", "")).entries;
    } else {
      history.value = res.entries;
    }
    try {
      savedWins.value = (await call("GET", "/results")).results;
    } catch {
      /* the list still works without the stored wins */
    }
  } catch (e) {
    if (e.status === 401) {
      useLocal("trình duyệt này", true); // the session expired
      return;
    }
    if (e.status !== 503) syncError.value = `Không đọc được database: ${e.message}`;
    if (storage.value === "server") return; // keep what is on screen
    useLocal("trình duyệt này", false);
  }
}
onAuthChange(() => loadHistory());
loadUser().then(loadHistory);

export function saveSuggestion(res, productLabel) {
  const entry = {
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    product: res.product,
    product_label: productLabel,
    method: res.method,
    method_label: res.method_label,
    window: res.window,
    size: res.size,
    include: res.include,
    exclude: res.exclude,
    created_at: new Date().toISOString(),
    after_id: res.after_id,
    after_id_num: res.after_id_num,
    after_date: res.after_date,
    tickets: res.tickets.map((t) => ({ numbers: t.numbers.map((x) => x.n), special: t.special ?? null })),
    exported_at: null,
  };
  history.value = [entry, ...history.value];
  write("POST", "", [entry]);
  return entry;
}

export function removeEntry(id) {
  removeEntries([id]);
}

export function removeEntries(ids) {
  const drop = new Set(ids);
  history.value = history.value.filter((e) => !drop.has(e.id));
  write("POST", "/delete", { ids });
}

export function clearHistory(product) {
  history.value = product ? history.value.filter((e) => e.product !== product) : [];
  write("DELETE", product ? `?product=${encodeURIComponent(product)}` : "");
}

// ---- comparison with the real draw ----

const is3d = (p) => p === "3d" || p === "3d_pro";

/** Compare one ticket with the draw that followed the suggestion. */
export function compareTicket(product, ticket, draw) {
  if (!draw) return null;
  if (is3d(product)) {
    const target = String(ticket.numbers[0]).padStart(3, "0");
    const prizes = Object.entries(draw.result || {})
      .filter(([, nums]) => nums && nums.includes(target))
      .map(([name]) => name);
    return { hits: prizes.length ? 1 : 0, matched: prizes.length ? [ticket.numbers[0]] : [], note: prizes.join(", ") };
  }
  const drawn = new Set(draw.numbers);
  const matched = ticket.numbers.filter((n) => drawn.has(n));
  let note = "";
  if (product === "power_655" && draw.result.length > 6 && ticket.numbers.includes(draw.result[6])) {
    note = `trùng số bonus ${draw.result[6]}`;
  }
  if (product === "power_535" && ticket.special !== null && draw.result.length > 5) {
    note = ticket.special === draw.result[5] ? "trùng số đặc biệt" : "";
  }
  return { hits: matched.length, matched, note };
}

// ---- CSV export ----

function csvCell(v) {
  const s = v === null || v === undefined ? "" : String(v);
  return /[",\n;]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

export function downloadCsv(filename, header, rows) {
  // BOM so Excel opens the Vietnamese text as UTF-8
  const text = "﻿" + [header, ...rows].map((r) => r.map(csvCell).join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export const fmtTicket = (product, t) =>
  t.numbers.map((n) => (is3d(product) ? String(n).padStart(3, "0") : n)).join(" ");

export function stamp() {
  const d = new Date();
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}`;
}
