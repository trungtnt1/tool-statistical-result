// Account of this browser. Only the session token given by the server is kept (localStorage), never the
// username or password: logging out deletes the session on the server and forgets the token here.
import { ref } from "vue";

const KEY = "vietlott.session";

export const user = ref(null); // { id, username, is_admin } | null
export const authReady = ref(false); // the saved session has been checked

export const token = () => localStorage.getItem(KEY);

export function authHeaders() {
  const t = token();
  return t ? { Authorization: `Bearer ${t}` } : {};
}

async function post(path, body) {
  const res = await fetch(`/api/auth/${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: JSON.stringify(body ?? {}),
  });
  let data = null;
  try {
    data = await res.json();
  } catch {
    /* empty body */
  }
  if (!res.ok) {
    const detail = data?.detail;
    throw new Error(Array.isArray(detail) ? "Dữ liệu không hợp lệ." : detail || `Lỗi ${res.status}`);
  }
  return data;
}

const listeners = new Set();
/** Run `fn` whenever the logged-in account changes (login, logout). */
export const onAuthChange = (fn) => listeners.add(fn);
const changed = () => listeners.forEach((fn) => fn(user.value));

export async function login(username, password) {
  const res = await post("login", { username, password });
  localStorage.setItem(KEY, res.token);
  user.value = res.user;
  changed();
  return res;
}

export async function register(username, password) {
  const res = await post("register", { username, password });
  localStorage.setItem(KEY, res.token);
  user.value = res.user;
  changed();
  return res;
}

export async function logout() {
  try {
    await post("logout");
  } catch {
    /* the session is forgotten here anyway */
  }
  localStorage.removeItem(KEY);
  user.value = null;
  changed();
}

/** Check the saved session once at start. */
export async function loadUser() {
  if (token()) {
    try {
      const res = await fetch("/api/auth/me", { headers: authHeaders() });
      if (res.ok) user.value = (await res.json()).user;
      else if (res.status === 401) localStorage.removeItem(KEY); // expired or logged out elsewhere
    } catch {
      /* offline: stay logged out for now */
    }
  }
  authReady.value = true;
  return user.value;
}
