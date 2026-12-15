<script setup>
import { nextTick, ref } from "vue";
import { authReady, login, logout, register, user } from "../auth";

const open = ref(false);
const mode = ref("login"); // login | register
const username = ref("");
const password = ref("");
const password2 = ref("");
const error = ref("");
const busy = ref(false);
const note = ref("");
const first = ref(null);

async function show(m = "login") {
  mode.value = m;
  error.value = "";
  password.value = "";
  password2.value = "";
  open.value = true;
  await nextTick();
  first.value?.focus();
}
defineExpose({ show });

async function submit() {
  error.value = "";
  if (mode.value === "register" && password.value !== password2.value) {
    error.value = "Hai lần nhập mật khẩu không giống nhau.";
    return;
  }
  busy.value = true;
  try {
    const res = await (mode.value === "login" ? login : register)(username.value, password.value);
    note.value = res.claimed ? `Đã chuyển ${res.claimed} lần gợi ý có sẵn vào tài khoản.` : "";
    open.value = false;
    password.value = "";
    password2.value = "";
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div class="auth">
    <template v-if="user">
      <span class="who" :title="user.is_admin ? 'Tài khoản quản trị' : ''">
        👤 <b>{{ user.username }}</b><span v-if="user.is_admin" class="tag ok">admin</span>
      </span>
      <button class="link" @click="logout">Đăng xuất</button>
      <span v-if="note" class="small ok-note">{{ note }}</span>
    </template>
    <template v-else-if="authReady">
      <button class="primary" @click="show('login')">Đăng nhập</button>
      <button class="link" @click="show('register')">Đăng ký</button>
    </template>

    <div v-if="open" class="overlay" @click.self="open = false">
      <form class="dialog card" @submit.prevent="submit">
        <h2>
          {{ mode === "login" ? "Đăng nhập" : "Tạo tài khoản" }}
          <span class="spacer" />
          <button type="button" class="x" title="Đóng" @click="open = false">✕</button>
        </h2>
        <p class="small muted">
          Lịch sử gợi ý được lưu theo tài khoản, xem được trên mọi máy đăng nhập cùng tài khoản. Trình duyệt chỉ giữ
          phiên đăng nhập, không lưu mật khẩu.
        </p>
        <label>
          Tên đăng nhập
          <input ref="first" v-model="username" autocomplete="username" required minlength="3" maxlength="32" />
        </label>
        <label>
          Mật khẩu
          <input
            v-model="password"
            type="password"
            :autocomplete="mode === 'login' ? 'current-password' : 'new-password'"
            required
            minlength="6"
          />
        </label>
        <label v-if="mode === 'register'">
          Nhập lại mật khẩu
          <input v-model="password2" type="password" autocomplete="new-password" required minlength="6" />
        </label>
        <p v-if="mode === 'register'" class="small muted">
          Tên: 3–32 ký tự chữ thường không dấu, số, dấu chấm, gạch dưới, gạch ngang. Mật khẩu: ít nhất 6 ký tự.
        </p>
        <p v-if="error" class="error">{{ error }}</p>
        <div class="actions">
          <button class="primary" type="submit" :disabled="busy">
            {{ busy ? "Đang gửi…" : mode === "login" ? "Đăng nhập" : "Đăng ký" }}
          </button>
          <button type="button" class="link" @click="show(mode === 'login' ? 'register' : 'login')">
            {{ mode === "login" ? "Chưa có tài khoản? Đăng ký" : "Đã có tài khoản? Đăng nhập" }}
          </button>
        </div>
      </form>
    </div>
  </div>
</template>

<style scoped>
.auth { display: inline-flex; align-items: center; gap: 8px; font-size: 13px; flex-wrap: wrap; }
.who .tag { margin-left: 6px; }
button.primary { font: inherit; font-size: 13px; font-weight: 600; padding: 6px 14px; border-radius: 999px; border: none; background: var(--accent); color: #fff; cursor: pointer; }
button.primary:disabled { opacity: 0.6; cursor: progress; }
button.link { border: none; background: none; color: var(--blue); cursor: pointer; font: inherit; font-size: 13px; padding: 0; }
.ok-note { color: #15803d; }
.overlay { position: fixed; inset: 0; background: rgba(15, 23, 42, 0.45); display: flex; align-items: flex-start; justify-content: center; padding: 10vh 16px 16px; z-index: 50; }
.dialog { width: 100%; max-width: 380px; display: grid; gap: 10px; }
.dialog h2 { margin: 0; }
.dialog p { margin: 0; }
.dialog label { display: grid; gap: 4px; font-size: 13px; }
.dialog input { font: inherit; font-size: 15px; padding: 8px 10px; border: 1px solid var(--border); border-radius: 8px; }
.actions { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; margin-top: 4px; }
.x { border: none; background: none; color: var(--muted); cursor: pointer; font-size: 16px; }
</style>
