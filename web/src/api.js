async function request(method, path, params = {}) {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== ""));
  const res = await fetch(`/api${path}${qs.toString() ? `?${qs}` : ""}`, { method });
  if (!res.ok) {
    let detail = await res.text();
    try {
      detail = JSON.parse(detail).detail ?? detail;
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
};

export const fmtInt = (n) => (n ?? 0).toLocaleString("vi-VN");

export function fmtDateTime(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh" });
}

/** hh:mm:ss in Vietnam time. */
export function fmtTime(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleTimeString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour12: false });
}
