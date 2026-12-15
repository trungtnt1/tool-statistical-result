<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { api, fmtDate, fmtInt, fmtTime } from "../api";
import { user } from "../auth";
import DrawResult from "./DrawResult.vue";

const props = defineProps({
  product: String,
  canRefresh: Boolean,
  refreshNote: String,
  updatedAt: String, // last write of the product's data file
  version: Number, // bumped by the parent whenever data changed
});
const emit = defineEmits(["refreshed", "login"]);

const PAGE = 15;
const data = ref(null);
const error = ref("");
const offset = ref(0);
const dateFrom = ref("");
const dateTo = ref("");

const refreshing = ref(false);
const refreshMsg = ref("");
const refreshErr = ref("");
const newIds = ref(new Set());
const clock = ref(new Date());
let tick = null;
onMounted(() => (tick = setInterval(() => (clock.value = new Date()), 1000)));
onBeforeUnmount(() => clearInterval(tick));

async function load() {
  error.value = "";
  try {
    data.value = await api.results(props.product, {
      limit: PAGE,
      offset: offset.value,
      date_from: dateFrom.value,
      date_to: dateTo.value,
    });
  } catch (e) {
    error.value = String(e);
  }
}
watch(
  () => props.product,
  () => {
    offset.value = 0;
    refreshMsg.value = "";
    refreshErr.value = "";
    newIds.value = new Set();
    load();
  },
  { immediate: true },
);
watch(() => props.version, load);

function apply() {
  offset.value = 0;
  load();
}
function reset() {
  dateFrom.value = "";
  dateTo.value = "";
  apply();
}
function go(delta) {
  offset.value = Math.max(0, offset.value + delta * PAGE);
  load();
}

// ---- results entered by hand (when the crawler cannot run, e.g. from a phone) ----
const MANUAL = {
  power_655: { size: 6, max: 55, extra: "Số bonus", extraMax: 55 },
  power_645: { size: 6, max: 45 },
  power_535: { size: 5, max: 35, extra: "Số đặc biệt", extraMax: 12 },
};
const manualRule = computed(() => MANUAL[props.product]);
const showManual = ref(false);
const mDraw = ref("");
const mDate = ref("");
const mNumbers = ref("");
const mExtra = ref("");
const mError = ref("");
const mBusy = ref(false);
const mDone = ref("");
watch(
  () => props.product,
  () => (showManual.value = false),
);

const vnToday = () => new Date(Date.now() + 7 * 3600 * 1000).toISOString().slice(0, 10);
const parseNums = (text) => (text.match(/\d+/g) || []).map(Number);

async function openManual() {
  if (!user.value) {
    emit("login");
    return;
  }
  showManual.value = !showManual.value;
  if (!showManual.value) return;
  mError.value = "";
  mDone.value = "";
  mNumbers.value = "";
  mExtra.value = "";
  mDate.value = vnToday();
  try {
    const last = (await api.results(props.product, { limit: 1 })).items[0];
    mDraw.value = last ? String(Number(last.id) + 1).padStart(last.id.length, "0") : "";
  } catch {
    mDraw.value = "";
  }
}

async function saveManual() {
  mError.value = "";
  mDone.value = "";
  const nums = parseNums(mNumbers.value);
  const rule = manualRule.value;
  if (nums.length !== rule.size) {
    mError.value = `Cần đúng ${rule.size} số, đang có ${nums.length}.`;
    return;
  }
  mBusy.value = true;
  try {
    const r = await api.addManualResult(props.product, {
      draw_id: mDraw.value,
      date: mDate.value,
      numbers: nums,
      extra: rule.extra && mExtra.value !== "" ? Number(mExtra.value) : null,
    });
    mDone.value = `Đã lưu kết quả kỳ ${r.id} (${fmtDate(r.date)}): ${r.result.join(" ")}.`;
    mNumbers.value = "";
    mExtra.value = "";
    mDraw.value = String(Number(r.id) + 1).padStart(r.id.length, "0");
    offset.value = 0;
    emit("refreshed", { manual: r });
  } catch (e) {
    mError.value = e.message;
  } finally {
    mBusy.value = false;
  }
}

async function deleteManual(r) {
  if (!confirm(`Xoá kết quả nhập tay của kỳ ${r.id}?`)) return;
  try {
    await api.deleteManualResult(props.product, r.id);
    emit("refreshed", { manualDeleted: r.id });
  } catch (e) {
    error.value = e.message;
  }
}

async function refresh() {
  refreshing.value = true;
  refreshMsg.value = "";
  refreshErr.value = "";
  try {
    const r = await api.refresh(props.product);
    newIds.value = new Set(r.new_ids);
    refreshMsg.value = r.new_count
      ? `Lấy lúc ${r.fetched_time}: có ${r.new_count} kỳ mới (mới nhất ${r.last_id}).`
      : `Lấy lúc ${r.fetched_time}: chưa có kỳ mới, kỳ mới nhất vẫn là ${r.last_id}.`;
    offset.value = 0;
    dateFrom.value = "";
    dateTo.value = "";
    emit("refreshed", r);
  } catch (e) {
    refreshErr.value = e.message || String(e);
  } finally {
    refreshing.value = false;
  }
}
</script>

<template>
  <section class="card">
    <h2>
      Kết quả các kỳ gần đây
      <span class="clock" title="Giờ hiện tại (Việt Nam)">🕒 {{ clock.toLocaleTimeString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour12: false }) }}</span>
      <span class="spacer" />
      <button
        class="refresh-btn"
        :disabled="!canRefresh || refreshing"
        :title="canRefresh ? 'Lấy ngay các kỳ mới nhất từ vietlott.vn' : refreshNote"
        @click="refresh"
      >
        <span :class="{ spin: refreshing }">⟳</span>
        {{ refreshing ? "Đang lấy…" : "Lấy kết quả mới" }}
      </button>
      <button
        v-if="manualRule"
        class="manual-btn"
        :class="{ on: showManual }"
        title="Nhập kết quả một kỳ bằng tay, khi chưa lấy được từ Vietlott"
        @click="openManual"
      >
        ✍ Nhập kết quả
      </button>
    </h2>
    <form v-if="showManual && manualRule" class="manual" @submit.prevent="saveManual">
      <label>Kỳ <input v-model="mDraw" inputmode="numeric" required maxlength="8" class="w-draw" /></label>
      <label>Ngày quay <input v-model="mDate" type="date" required /></label>
      <label class="grow">
        {{ manualRule.size }} số (1–{{ manualRule.max }})
        <input
          v-model="mNumbers"
          inputmode="numeric"
          required
          :placeholder="manualRule.size === 6 ? 'vd: 5 10 14 23 24 38' : 'vd: 3 9 17 22 30'"
        />
      </label>
      <label v-if="manualRule.extra">
        {{ manualRule.extra }} (1–{{ manualRule.extraMax }})
        <input v-model="mExtra" inputmode="numeric" required maxlength="2" class="w-extra" />
      </label>
      <button class="save" type="submit" :disabled="mBusy">{{ mBusy ? "Đang lưu…" : "Lưu kết quả" }}</button>
      <p class="small muted full">
        Kết quả nhập tay được dùng ngay cho bảng kết quả, thống kê và so sánh gợi ý. Khi máy crawl lấy được kết quả chính
        thức của kỳ đó, kết quả chính thức sẽ được dùng thay. Nhập lại cùng kỳ để sửa.
      </p>
      <p v-if="mError" class="error full">{{ mError }}</p>
      <p v-if="mDone" class="ok-text full">{{ mDone }}</p>
    </form>
    <div class="refresh-info small">
      <span class="muted">Dữ liệu cập nhật lúc <b>{{ fmtTime(updatedAt) }}</b></span>
      <span v-if="refreshMsg" class="ok-text">{{ refreshMsg }}</span>
      <span v-if="refreshErr" class="error">{{ refreshErr }}</span>
      <span v-if="!canRefresh && refreshNote" class="muted">{{ refreshNote }}</span>
      <span style="flex: 1" />
      <span class="filters">
        Từ <input type="date" v-model="dateFrom" />
        đến <input type="date" v-model="dateTo" />
        <button @click="apply">Lọc</button>
        <button @click="reset">Xoá lọc</button>
      </span>
    </div>
    <p v-if="error" class="error">{{ error }}</p>
    <template v-if="data">
      <table>
        <thead>
          <tr>
            <th style="width: 110px">Ngày</th>
            <th style="width: 110px">Kỳ</th>
            <th style="width: 100px" title="Giờ quay theo lịch của Vietlott (giờ Việt Nam). Dòng nhỏ: giờ web lấy được kết quả về.">Giờ quay</th>
            <th>Kết quả</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in data.items" :key="r.id" :class="{ fresh: newIds.has(r.id) }">
            <td>{{ fmtDate(r.date) }}</td>
            <td>
              {{ r.id }} <span v-if="newIds.has(r.id)" class="tag ok">mới</span>
              <span v-if="r.manual" class="tag warn" title="Kết quả nhập tay, chưa có kết quả chính thức">nhập tay</span>
              <button v-if="r.manual && user" class="x" title="Xoá kết quả nhập tay" @click="deleteManual(r)">✕</button>
            </td>
            <td>
              <b class="time">{{ r.draw_time ?? "—" }}</b>
              <div v-if="r.fetched_at" class="small muted" title="Giờ web lấy được kết quả về">lấy {{ fmtTime(r.fetched_at) }}</div>
            </td>
            <td><DrawResult :product="product" :row="r" /></td>
          </tr>
          <tr v-if="!data.items.length"><td colspan="4" class="muted">Không có kỳ nào trong khoảng này.</td></tr>
        </tbody>
      </table>
      <div class="pager">
        <button :disabled="offset === 0" @click="go(-1)">‹ Mới hơn</button>
        <span class="muted">
          {{ fmtInt(Math.min(data.total, offset + 1)) }}–{{ fmtInt(Math.min(data.total, offset + PAGE)) }}
          / {{ fmtInt(data.total) }} kỳ
        </span>
        <button :disabled="offset + PAGE >= data.total" @click="go(1)">Cũ hơn ›</button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.time { font-variant-numeric: tabular-nums; }
.clock { font-size: 13px; font-weight: 500; color: var(--muted); font-variant-numeric: tabular-nums; }
.refresh-btn {
  font: inherit; font-size: 14px; font-weight: 600;
  padding: 7px 16px; border-radius: 999px; border: none; cursor: pointer;
  background: var(--blue); color: #fff; display: inline-flex; gap: 6px; align-items: center;
}
.refresh-btn:disabled { background: #a8b3c7; cursor: not-allowed; }
.spin { display: inline-block; animation: spin 0.8s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
.refresh-info { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; margin: -4px 0 10px; }
.ok-text { color: #15803d; font-weight: 600; }
.manual-btn { font: inherit; font-size: 14px; font-weight: 600; padding: 6px 14px; border-radius: 999px; border: 1px solid var(--border); background: var(--card); cursor: pointer; }
.manual-btn.on { border-color: var(--accent); color: var(--accent); }
.manual { display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; background: #f8f9fb; border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; margin-bottom: 12px; }
.manual label { display: grid; gap: 3px; font-size: 12px; color: var(--muted); }
.manual label.grow { flex: 1; min-width: 200px; }
.manual input { font: inherit; font-size: 15px; padding: 6px 8px; border: 1px solid var(--border); border-radius: 6px; color: var(--text, inherit); }
.manual .w-draw { width: 90px; }
.manual .w-extra { width: 70px; }
.manual .save { font: inherit; font-size: 14px; font-weight: 600; padding: 7px 16px; border-radius: 8px; border: none; background: var(--accent); color: #fff; cursor: pointer; }
.manual .save:disabled { opacity: 0.6; }
.manual .full { flex-basis: 100%; margin: 0; }
.x { border: none; background: none; color: var(--muted); cursor: pointer; font-size: 12px; padding: 0 2px; }
tr.fresh { background: #ecfdf5; animation: flash 1.6s ease-out; }
@keyframes flash { from { background: #bbf7d0; } to { background: #ecfdf5; } }
</style>
