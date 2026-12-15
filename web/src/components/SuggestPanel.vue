<script setup>
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { api, fmtInt } from "../api";
import { downloadCsv, fmtTicket, saveSuggestion, stamp } from "../history";

const props = defineProps({ product: String, meta: Object });

const methods = [
  { key: "random", label: "Ngẫu nhiên", hint: "Chọn hoàn toàn ngẫu nhiên, mỗi số có cơ hội như nhau." },
  { key: "hot", label: "Tỷ lệ ra cao", hint: "Ưu tiên các số về nhiều nhất trong khoảng kỳ đã chọn." },
  { key: "cold", label: "Lâu chưa về", hint: "Ưu tiên các số đã lâu chưa xuất hiện." },
  { key: "balanced", label: "Cân bằng", hint: "Trộn tỷ lệ ra cao, lâu chưa về và ngẫu nhiên; cân đối chẵn/lẻ, nhỏ/lớn." },
  { key: "manual", label: "Tự chọn", hint: "Tự chọn số bằng tay: bấm vào các số để chọn, rồi lưu để so với kỳ sau." },
];
const autoMethods = methods.filter((m) => m.key !== "manual");
const method = ref("random");
const tickets = ref(5);
const size = ref(10);
const windowDraws = ref(null);
const include = ref("");
const exclude = ref("");
const showAdvanced = ref(false);

const isKeno = computed(() => props.product === "keno");
const is3d = computed(() => props.product === "3d" || props.product === "3d_pro");
const windowOptions = computed(() =>
  isKeno.value
    ? [{ v: 100, l: "100 kỳ" }, { v: 1000, l: "1.000 kỳ" }, { v: 5000, l: "5.000 kỳ" }, { v: 20000, l: "Tất cả" }]
    : [{ v: 30, l: "30 kỳ" }, { v: 100, l: "100 kỳ" }, { v: 300, l: "300 kỳ" }, { v: 20000, l: "Tất cả" }],
);
const isManual = computed(() => method.value === "manual");
const usesWindow = computed(() => method.value !== "random" && !isManual.value);
const ticketSize = computed(() => (isKeno.value ? size.value : is3d.value ? 1 : props.product === "power_535" ? 5 : 6));

const result = ref(null);
const error = ref("");
const loading = ref(false);
const backtests = ref([]);
const btLoading = ref(false);
const savedNote = ref("");

const pad = (n) => (is3d.value ? String(n).padStart(3, "0") : n);
const commonParams = () => ({
  size: isKeno.value ? size.value : null,
  window: usesWindow.value ? windowDraws.value : null,
});

// ---- spinning animation ----
const display = ref([]); // [{ balls: [{ v, rolling, hot, cold }], special: { v, rolling } | null }]
let timer = null;
const rnd = () => props.meta.min_value + Math.floor(Math.random() * (props.meta.max_value - props.meta.min_value + 1));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const hasSpecial = computed(() => props.product === "power_535");

function startSpin() {
  display.value = Array.from({ length: tickets.value }, () => ({
    balls: Array.from({ length: ticketSize.value }, () => ({ v: rnd(), rolling: true })),
    special: hasSpecial.value ? { v: 1, rolling: true } : null,
  }));
  clearInterval(timer);
  timer = setInterval(() => {
    for (const t of display.value) {
      for (const b of t.balls) if (b.rolling) b.v = rnd();
      if (t.special?.rolling) t.special.v = 1 + Math.floor(Math.random() * 12);
    }
  }, 55);
}

async function revealSpin(res) {
  const cols = ticketSize.value + (hasSpecial.value ? 1 : 0);
  const step = Math.max(90, Math.min(260, 1500 / cols));
  for (let j = 0; j < cols; j++) {
    await sleep(step);
    res.tickets.forEach((t, i) => {
      const slot = display.value[i];
      if (!slot) return;
      if (j < t.numbers.length) {
        Object.assign(slot.balls[j], { v: t.numbers[j].n, rolling: false, hot: t.numbers[j].hot, cold: t.numbers[j].cold });
      } else if (slot.special) {
        Object.assign(slot.special, { v: t.special, rolling: false });
      }
    });
  }
  clearInterval(timer);
}
onBeforeUnmount(() => clearInterval(timer));

async function generate() {
  if (loading.value) return;
  loading.value = true;
  error.value = "";
  savedNote.value = "";
  startSpin();
  try {
    const [res] = await Promise.all([
      api.suggest(props.product, {
        method: method.value,
        tickets: tickets.value,
        include: include.value,
        exclude: exclude.value,
        ...commonParams(),
      }),
      sleep(700),
    ]);
    await revealSpin(res);
    result.value = res;
    saveSuggestion(res, props.meta.label);
    savedNote.value = `Đã lưu vào lịch sử, sẽ so sánh với kỳ sau ${res.after_id}.`;
  } catch (e) {
    clearInterval(timer);
    display.value = [];
    error.value = String(e).replace(/^Error: \d+ /, "");
  } finally {
    loading.value = false;
  }
}

// ---- tickets picked by hand ----
const MAX_PICK_TICKETS = 10;
const picks = ref([{ numbers: [], special: null, text: "" }]);
const current = ref(0);
const pickBusy = ref(false);
const universe = computed(() =>
  is3d.value ? [] : Array.from({ length: props.meta.max_value - props.meta.min_value + 1 }, (_, i) => props.meta.min_value + i),
);
const cur = computed(() => picks.value[current.value]);
const complete = (t) =>
  (is3d.value ? /^\d{1,3}$/.test(t.text.trim()) : t.numbers.length === ticketSize.value) && (!hasSpecial.value || t.special !== null);
const allComplete = computed(() => picks.value.length > 0 && picks.value.every(complete));

function resetPicks() {
  picks.value = [{ numbers: [], special: null, text: "" }];
  current.value = 0;
}
function toggle(n) {
  const t = cur.value;
  const i = t.numbers.indexOf(n);
  if (i >= 0) t.numbers.splice(i, 1);
  else if (t.numbers.length < ticketSize.value) t.numbers.push(n);
  t.numbers.sort((a, b) => a - b);
}
function addTicket() {
  if (picks.value.length >= MAX_PICK_TICKETS) return;
  picks.value.push({ numbers: [], special: null, text: "" });
  current.value = picks.value.length - 1;
}
function removeTicket(i) {
  picks.value.splice(i, 1);
  if (!picks.value.length) resetPicks();
  current.value = Math.min(current.value, picks.value.length - 1);
}
/** Fill the rest of the current ticket at random (the numbers already picked stay). */
function quickFill() {
  const t = cur.value;
  if (is3d.value) {
    t.text = String(Math.floor(Math.random() * 1000)).padStart(3, "0");
    return;
  }
  const pool = universe.value.filter((n) => !t.numbers.includes(n));
  while (t.numbers.length < ticketSize.value && pool.length) t.numbers.push(pool.splice(Math.floor(Math.random() * pool.length), 1)[0]);
  t.numbers.sort((a, b) => a - b);
  if (hasSpecial.value && t.special === null) t.special = 1 + Math.floor(Math.random() * 12);
}

async function savePicks() {
  if (!allComplete.value || pickBusy.value) return;
  pickBusy.value = true;
  error.value = "";
  savedNote.value = "";
  try {
    const res = await api.pick(
      props.product,
      picks.value.map((t) => ({ numbers: is3d.value ? [Number(t.text.trim())] : t.numbers, special: hasSpecial.value ? t.special : null })),
    );
    result.value = res;
    display.value = res.tickets.map((t) => ({
      balls: t.numbers.map((x) => ({ v: x.n, rolling: false, hot: x.hot, cold: x.cold })),
      special: t.special !== undefined ? { v: t.special, rolling: false } : null,
    }));
    saveSuggestion(res, props.meta.label);
    savedNote.value = `Đã lưu ${res.tickets.length} vé tự chọn vào lịch sử, sẽ so sánh với kỳ sau ${res.after_id}.`;
    resetPicks();
  } catch (e) {
    error.value = String(e).replace(/^Error: /, "");
  } finally {
    pickBusy.value = false;
  }
}

async function runBacktest() {
  btLoading.value = true;
  try {
    const draws = isKeno.value ? 300 : 200;
    backtests.value = await Promise.all(
      autoMethods.map((m) => api.backtest(props.product, { method: m.key, draws, ...commonParams() })),
    );
  } catch (e) {
    error.value = String(e);
  } finally {
    btLoading.value = false;
  }
}

function exportCurrent() {
  if (!result.value) return;
  const r = result.value;
  downloadCsv(
    `goi-y_${r.product}_${stamp()}.csv`,
    ["Sản phẩm", "Cách chọn", "Khoảng thống kê (kỳ)", "Áp dụng cho kỳ sau", "Vé", "Dãy số", "Số đặc biệt"],
    r.tickets.map((t, i) => [
      props.meta.label,
      r.method_label,
      method.value === "random" ? "" : r.window,
      r.after_id,
      i + 1,
      fmtTicket(r.product, { numbers: t.numbers.map((x) => x.n) }),
      t.special ?? "",
    ]),
  );
}

watch(
  () => props.product,
  () => {
    result.value = null;
    display.value = [];
    backtests.value = [];
    include.value = "";
    exclude.value = "";
    resetPicks();
    windowDraws.value = isKeno.value ? 1000 : 100;
    runBacktest();
  },
  { immediate: true },
);
watch(size, resetPicks);
watch(method, () => {
  display.value = [];
  result.value = null;
  savedNote.value = "";
});
watch([size, windowDraws], () => {
  display.value = [];
  result.value = null;
  runBacktest();
});

const maxHits = computed(() => Math.max(1, ...backtests.value.flatMap((b) => b.hits_distribution.map((h) => h.draws))));
</script>

<template>
  <section class="card">
    <h2>
      Gợi ý dãy số
      <span class="spacer" />
      <span class="seg">
        <button v-for="m in methods" :key="m.key" :class="{ on: method === m.key }" :title="m.hint" @click="method = m.key">
          {{ m.label }}
        </button>
      </span>
    </h2>

    <p class="notice">
      Kết quả xổ số là <b>ngẫu nhiên và độc lập</b> giữa các kỳ: không phương pháp nào dự đoán được số sẽ về hay
      làm tăng xác suất trúng. Gợi ý chỉ là cách chọn số dựa trên thống kê quá khứ, để tham khảo cho vui.
    </p>

    <div class="filters" style="margin-bottom: 8px">
      <span class="muted">{{ methods.find((m) => m.key === method).hint }}</span>
      <span style="flex: 1" />
      <label v-if="usesWindow">Thống kê trên
        <select v-model.number="windowDraws">
          <option v-for="o in windowOptions" :key="o.v" :value="o.v">{{ o.l }}</option>
        </select>
      </label>
      <label v-if="isKeno">Số/vé
        <select v-model.number="size">
          <option v-for="n in 10" :key="n" :value="n">{{ n }}</option>
        </select>
      </label>
      <label v-if="!isManual">Số vé
        <select v-model.number="tickets">
          <option v-for="n in [1, 3, 5, 10]" :key="n" :value="n">{{ n }}</option>
        </select>
      </label>
      <button v-if="!isManual" class="link" @click="showAdvanced = !showAdvanced">{{ showAdvanced ? "Ẩn tuỳ chọn" : "Tuỳ chọn thêm" }}</button>
    </div>

    <div v-if="isManual" class="picker">
      <div class="pick-tickets">
        <div
          v-for="(t, i) in picks"
          :key="i"
          class="pick-ticket"
          :class="{ on: i === current, done: complete(t) }"
          @click="current = i"
        >
          <span class="muted small">Vé {{ i + 1 }}</span>
          <template v-if="is3d">
            <input v-model="t.text" class="num3" inputmode="numeric" maxlength="3" placeholder="vd 123" @focus="current = i" />
          </template>
          <template v-else>
            <span v-for="n in t.numbers" :key="n" class="ball mini">{{ n }}</span>
            <span v-for="k in ticketSize - t.numbers.length" :key="`e${k}`" class="ball mini empty">·</span>
            <span v-if="hasSpecial" class="ball mini bonus">{{ t.special ?? "?" }}</span>
          </template>
          <button class="x" title="Bỏ vé này" @click.stop="removeTicket(i)">✕</button>
        </div>
        <button class="small-btn" :disabled="picks.length >= MAX_PICK_TICKETS" @click="addTicket">+ Thêm vé</button>
      </div>

      <template v-if="!is3d">
        <p class="small muted pick-hint">
          Đang chọn <b>vé {{ current + 1 }}</b>: {{ cur.numbers.length }}/{{ ticketSize }} số<template v-if="hasSpecial">
            và 1 số đặc biệt</template>. Bấm lại vào số để bỏ chọn.
        </p>
        <div class="num-grid" :class="{ keno: isKeno }">
          <button
            v-for="n in universe"
            :key="n"
            class="num"
            :class="{ on: cur.numbers.includes(n) }"
            :disabled="!cur.numbers.includes(n) && cur.numbers.length >= ticketSize"
            @click="toggle(n)"
          >{{ n }}</button>
        </div>
        <div v-if="hasSpecial" class="special-row">
          <span class="small muted">Số đặc biệt:</span>
          <button v-for="n in 12" :key="n" class="num" :class="{ on: cur.special === n, bonus: cur.special === n }" @click="cur.special = cur.special === n ? null : n">{{ n }}</button>
        </div>
      </template>
      <p v-else class="small muted pick-hint">Nhập một số 3 chữ số (000–999) cho mỗi vé.</p>

      <div class="spin-row">
        <button class="spin-btn" :disabled="!allComplete || pickBusy" @click="savePicks">
          {{ pickBusy ? "Đang lưu…" : `✔ Lưu ${picks.length} vé tự chọn` }}
        </button>
        <button @click="quickFill">🎲 Chọn nhanh vé {{ current + 1 }}</button>
        <button @click="resetPicks">Làm lại</button>
        <span v-if="!allComplete" class="small muted">Chọn đủ số cho mọi vé để lưu.</span>
      </div>
    </div>
    <div v-if="showAdvanced && !isManual" class="filters advanced">
      <label>Luôn có các số
        <input v-model="include" :placeholder="is3d ? 'vd: 123' : 'vd: 7, 15'" />
      </label>
      <label>Loại trừ các số
        <input v-model="exclude" :placeholder="is3d ? 'vd: 000, 999' : 'vd: 1, 2, 3'" />
      </label>
      <span class="muted small">Nhập các số cách nhau bởi dấu phẩy, trong khoảng {{ meta.min_value }}–{{ meta.max_value }}.</span>
    </div>

    <div v-if="!isManual" class="spin-row">
      <button class="spin-btn" :disabled="loading" @click="generate">
        <span class="dice" :class="{ rolling: loading }">🎲</span>
        {{ loading ? "Đang quay…" : "Quay gợi ý" }}
      </button>
      <button v-if="result && !loading" @click="exportCurrent">⬇ Xuất CSV</button>
      <span v-if="savedNote && !loading" class="small muted">{{ savedNote }}</span>
    </div>
    <p v-if="isManual && savedNote" class="small ok-note">{{ savedNote }}</p>

    <p v-if="error" class="error">{{ error }}</p>

    <table v-if="display.length" class="tickets">
      <tbody>
        <tr v-for="(t, i) in display" :key="i">
          <td style="width: 60px" class="muted">Vé {{ i + 1 }}</td>
          <td>
            <div class="balls">
              <span
                v-for="(b, j) in t.balls"
                :key="j"
                class="ball"
                :class="{ rolling: b.rolling, landed: !b.rolling, hot: !b.rolling && b.hot && !b.cold, cold: !b.rolling && b.cold && !b.hot, wide: is3d }"
                :title="b.rolling ? '' : b.hot ? 'Tỷ lệ ra cao' : b.cold ? 'Lâu chưa về' : ''"
              >{{ pad(b.v) }}</span>
              <template v-if="t.special">
                <span class="muted small" style="align-self: center">+ đặc biệt</span>
                <span class="ball bonus" :class="{ rolling: t.special.rolling, landed: !t.special.rolling }">{{ t.special.v }}</span>
              </template>
            </div>
          </td>
        </tr>
      </tbody>
    </table>
    <p v-if="result && !loading && !isManual" class="small muted">
      Dựa trên {{ fmtInt(result.based_on_draws) }} kỳ<template v-if="method !== 'random'">; thống kê trên
      {{ result.window >= 20000 ? "toàn bộ" : fmtInt(result.window) }} kỳ gần nhất</template>.
      <span class="ball hot mini">n</span> tỷ lệ ra cao ·
      <span class="ball cold mini">n</span> lâu chưa về
    </p>

    <h3>Kiểm chứng: nếu đã dùng các cách này cho các kỳ vừa qua</h3>
    <p class="small muted">
      Với mỗi kỳ, tạo 1 vé chỉ từ dữ liệu <i>trước</i> kỳ đó rồi đếm số trùng với kết quả thật, so với một vé chọn ngẫu nhiên.
    </p>
    <p v-if="btLoading" class="muted small">Đang tính…</p>
    <table v-else-if="backtests.length">
      <thead>
        <tr>
          <th>Cách chọn</th>
          <th class="num">Số kỳ thử</th>
          <th class="num">Trùng TB / vé</th>
          <th class="num">Ngẫu nhiên kỳ vọng</th>
          <th>Phân bố số trùng (0 → {{ backtests[0].size }})</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="b in backtests" :key="b.method">
          <td>{{ b.method_label }}</td>
          <td class="num">{{ fmtInt(b.draws) }}</td>
          <td class="num"><b>{{ b.avg_hits.toFixed(3) }}</b></td>
          <td class="num muted">{{ b.expected_random_hits.toFixed(3) }}</td>
          <td>
            <div class="dist">
              <div v-for="h in b.hits_distribution" :key="h.hits" class="dist-col" :title="`${h.hits} số trùng: ${h.draws} kỳ`">
                <div class="dist-bar" :style="{ height: `${(h.draws / maxHits) * 100}%` }" />
                <span>{{ h.hits }}</span>
              </div>
            </div>
          </td>
        </tr>
      </tbody>
    </table>
    <p v-if="backtests.length" class="small muted">
      Các cách chọn đều cho kết quả xấp xỉ mức ngẫu nhiên: chênh lệch nhỏ chỉ là dao động thống kê.
    </p>
  </section>
</template>

<style scoped>
.notice {
  background: #fff7e6;
  border: 1px solid #f5d38a;
  border-radius: 8px;
  padding: 10px 12px;
  font-size: 13px;
  margin: 0 0 12px;
}
h3 { font-size: 14px; margin: 20px 0 4px; }
.filters label { display: inline-flex; gap: 6px; align-items: center; }
.filters select, .filters input { font: inherit; font-size: 13px; padding: 3px 6px; border: 1px solid var(--border); border-radius: 6px; }
.advanced { background: #f8f9fb; border-radius: 8px; padding: 8px 10px; margin-bottom: 8px; }
button.link { border: none; background: none; color: var(--blue); cursor: pointer; font-size: 13px; padding: 0; }
.spin-row { display: flex; align-items: center; gap: 12px; margin: 10px 0 12px; flex-wrap: wrap; }
.spin-row > button:not(.spin-btn) { font: inherit; font-size: 13px; padding: 6px 12px; border: 1px solid var(--border); background: var(--card); border-radius: 6px; cursor: pointer; }
.spin-btn {
  font: inherit; font-size: 15px; font-weight: 700;
  padding: 10px 22px; border-radius: 999px; border: none; cursor: pointer;
  color: #fff; background: linear-gradient(135deg, #e11d2e, #f97316);
  box-shadow: 0 4px 14px rgba(225, 29, 46, 0.35);
  display: inline-flex; align-items: center; gap: 8px;
  transition: transform 0.1s;
}
.spin-btn:hover:not(:disabled) { transform: translateY(-1px) scale(1.02); }
.spin-btn:active:not(:disabled) { transform: scale(0.97); }
.spin-btn:disabled { opacity: 0.85; cursor: progress; }
.dice { display: inline-block; }
.dice.rolling { animation: tumble 0.5s linear infinite; }
@keyframes tumble { to { transform: rotate(360deg); } }

.tickets .ball { transition: background 0.2s, color 0.2s; }
.ball.wide { width: 44px; border-radius: 8px; }
.ball.rolling {
  background: #f1f2f5; color: #9aa1ad;
  animation: shake 0.18s ease-in-out infinite alternate;
  filter: blur(0.4px);
}
.ball.landed { animation: pop 0.35s cubic-bezier(0.2, 1.6, 0.4, 1); }
@keyframes shake { from { transform: translateY(-2px) rotate(-6deg); } to { transform: translateY(2px) rotate(6deg); } }
@keyframes pop { 0% { transform: scale(0.4); } 100% { transform: scale(1); } }
.ball.hot { background: var(--accent); color: #fff; }
.ball.cold { background: #dbeafe; color: var(--blue); }
.ball.mini { width: 18px; height: 18px; font-size: 10px; vertical-align: middle; animation: none; }
.dist { display: flex; align-items: flex-end; gap: 3px; height: 40px; }
.dist-col { display: flex; flex-direction: column; align-items: center; justify-content: flex-end; height: 100%; width: 18px; font-size: 10px; color: var(--muted); }
.picker { border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; margin-bottom: 12px; }
.pick-tickets { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.pick-ticket { display: inline-flex; align-items: center; gap: 4px; padding: 5px 8px; border: 1px solid var(--border); border-radius: 8px; cursor: pointer; background: #fff; }
.pick-ticket.on { border-color: var(--accent); box-shadow: 0 0 0 2px rgba(225, 29, 46, 0.15); }
.pick-ticket.done:not(.on) { border-color: #86efac; }
.pick-ticket .x { border: none; background: none; color: var(--muted); cursor: pointer; font-size: 12px; }
.ball.mini.empty { background: #f1f2f5; color: #c2c7d0; }
.num3 { width: 70px; font: inherit; font-size: 14px; padding: 3px 6px; border: 1px solid var(--border); border-radius: 6px; }
.small-btn { font: inherit; font-size: 13px; padding: 4px 10px; border: 1px dashed var(--border); background: none; border-radius: 6px; cursor: pointer; }
.small-btn:disabled { opacity: 0.4; cursor: default; }
.pick-hint { margin: 10px 0 6px; }
.num-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(38px, 1fr)); gap: 5px; }
.num { font: inherit; font-size: 14px; font-weight: 600; height: 36px; border-radius: 999px; border: 1px solid var(--border); background: #fff; cursor: pointer; font-variant-numeric: tabular-nums; }
.num.on { background: var(--accent); border-color: var(--accent); color: #fff; }
.num.bonus { background: #facc15; border-color: #eab308; color: #713f12; }
.num:disabled { opacity: 0.35; cursor: default; }
.special-row { display: flex; flex-wrap: wrap; gap: 5px; align-items: center; margin-top: 10px; }
.special-row .num { width: 38px; }
.ok-note { color: #15803d; }
.dist-bar { width: 100%; background: var(--accent); border-radius: 2px 2px 0 0; min-height: 1px; }
</style>
