import { authHeaders } from "./auth";

async function request(method, path, params = {}, body = undefined) {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== ""));
  const headers = { ...authHeaders() };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(`/api${path}${qs.toString() ? `?${qs}` : ""}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let detail = await res.text();
    try {
      detail = JSON.parse(detail).detail ?? detail;
      // FastAPI validation errors: a list of {loc, msg}
      if (Array.isArray(detail)) detail = detail.map((d) => d.msg).join("; ");
    } catch {
      /* not JSON */
    }
    throw new Error(detail);
  }
  return res.json();
}
const get = (path, params) => request("GET", path, params);

export const api = {
  status: () => get("/status"),
  results: (p, params) => get(`/products/${p}/results`, params),
  frequency: (p, days) => get(`/products/${p}/frequency`, { days }),
  gaps: (p) => get(`/products/${p}/gaps`),
  suggest: (p, params) => get(`/products/${p}/suggest`, params),
  backtest: (p, params) => get(`/products/${p}/backtest`, params),
  nextDraws: (p, after) => get(`/products/${p}/next-draws`, { after }),
  refresh: (p) => request("POST", `/products/${p}/refresh`),
  pick: (p, tickets) => request("POST", `/products/${p}/pick`, {}, { tickets }),
  addManualResult: (p, body) => request("POST", `/products/${p}/manual-results`, {}, body),
  deleteManualResult: (p, drawId) => request("DELETE", `/products/${p}/manual-results/${encodeURIComponent(drawId)}`),
};

export const fmtInt = (n) => (n ?? 0).toLocaleString("vi-VN");

const pad2 = (n) => String(n).padStart(2, "0");

// Date/time parts in Vietnam time, independent of the browser's locale and time zone.
function vnParts(iso) {
  const d = new Date(new Date(iso).getTime() + 7 * 3600 * 1000); // UTC+7, no DST
  return {
    date: `${pad2(d.getUTCDate())}/${pad2(d.getUTCMonth() + 1)}/${d.getUTCFullYear()}`,
    hm: `${pad2(d.getUTCHours())}:${pad2(d.getUTCMinutes())}`,
    s: pad2(d.getUTCSeconds()),
  };
}

/** "2026-12-10" (draw date) or an ISO timestamp -> dd/mm/yyyy. */
export function fmtDate(value) {
  if (!value) return "—";
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : vnParts(value).date;
}

/** dd/mm/yyyy hh:mm:ss in Vietnam time. */
export function fmtDateTime(iso) {
  if (!iso) return "—";
  const p = vnParts(iso);
  return `${p.date} ${p.hm}:${p.s}`;
}

/** dd/mm/yyyy hh:mm in Vietnam time. */
export function fmtDateTimeShort(iso) {
  if (!iso) return "—";
  const p = vnParts(iso);
  return `${p.date} ${p.hm}`;
}

/** hh:mm:ss in Vietnam time. */
export function fmtTime(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleTimeString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour12: false });
}
