// Suggestion history kept in the browser (localStorage), so it works the same locally and on Vercel.
import { ref, watch } from "vue";

const KEY = "vietlott.suggestions.v1";
const MAX_ENTRIES = 300;

function read() {
  try {
    return JSON.parse(localStorage.getItem(KEY) || "[]");
  } catch {
    return [];
  }
}

export const history = ref(read());
watch(history, (v) => localStorage.setItem(KEY, JSON.stringify(v)), { deep: true });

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
  };
  history.value = [entry, ...history.value].slice(0, MAX_ENTRIES);
  return entry;
}

export function removeEntry(id) {
  history.value = history.value.filter((e) => e.id !== id);
}

export function removeEntries(ids) {
  const drop = new Set(ids);
  history.value = history.value.filter((e) => !drop.has(e.id));
}

export function clearHistory(product) {
  history.value = product ? history.value.filter((e) => e.product !== product) : [];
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
