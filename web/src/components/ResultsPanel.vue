<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import { api, fmtDate, fmtInt, fmtTime } from "../api";
import DrawResult from "./DrawResult.vue";

const props = defineProps({
  product: String,
  canRefresh: Boolean,
  refreshNote: String,
  updatedAt: String, // last write of the product's data file
  version: Number, // bumped by the parent whenever data changed
});
const emit = defineEmits(["refreshed"]);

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
    </h2>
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
            <td>{{ r.id }} <span v-if="newIds.has(r.id)" class="tag ok">mới</span></td>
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
tr.fresh { background: #ecfdf5; animation: flash 1.6s ease-out; }
@keyframes flash { from { background: #bbf7d0; } to { background: #ecfdf5; } }
</style>
