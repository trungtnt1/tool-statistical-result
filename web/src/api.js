async function get(path, params = {}) {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== ""));
  const res = await fetch(`/api${path}${qs.toString() ? `?${qs}` : ""}`);
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json();
}

export const api = {
  status: () => get("/status"),
  results: (p, params) => get(`/products/${p}/results`, params),
  frequency: (p, days) => get(`/products/${p}/frequency`, { days }),
  gaps: (p) => get(`/products/${p}/gaps`),
  suggest: (p, params) => get(`/products/${p}/suggest`, params),
  backtest: (p, params) => get(`/products/${p}/backtest`, params),
  nextDraws: (p, after) => get(`/products/${p}/next-draws`, { after }),
};

export const fmtInt = (n) => (n ?? 0).toLocaleString("vi-VN");

export function fmtDateTime(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh" });
}
