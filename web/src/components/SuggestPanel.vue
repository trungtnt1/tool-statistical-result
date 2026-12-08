<script setup>
import { computed, ref, watch } from "vue";
import { api, fmtInt } from "../api";

const props = defineProps({ product: String });

const methods = [
  { key: "balanced", label: "Cân bằng", hint: "Trộn số nóng, số lâu chưa về và ngẫu nhiên; cân đối chẵn/lẻ, nhỏ/lớn." },
  { key: "hot", label: "Số nóng", hint: "Ưu tiên số về nhiều trong các kỳ gần đây." },
  { key: "cold", label: "Số lâu chưa về", hint: "Ưu tiên số đã lâu chưa xuất hiện." },
  { key: "random", label: "Ngẫu nhiên", hint: "Chọn hoàn toàn ngẫu nhiên, mỗi số như nhau." },
];
const method = ref("balanced");
const tickets = ref(5);
const size = ref(10);
const isKeno = computed(() => props.product === "keno");
const is3d = computed(() => props.product === "3d" || props.product === "3d_pro");

const result = ref(null);
const error = ref("");
const loading = ref(false);
const backtests = ref([]);
const btLoading = ref(false);

const params = () => ({ size: isKeno.value ? size.value : null });
const pad = (n) => (is3d.value ? String(n).padStart(3, "0") : n);

async function generate() {
  loading.value = true;
  error.value = "";
  try {
    result.value = await api.suggest(props.product, { method: method.value, tickets: tickets.value, ...params() });
  } catch (e) {
    error.value = String(e);
  } finally {
    loading.value = false;
  }
}

async function runBacktest() {
  btLoading.value = true;
  try {
    const draws = isKeno.value ? 300 : 200;
    backtests.value = await Promise.all(methods.map((m) => api.backtest(props.product, { method: m.key, draws, ...params() })));
  } catch (e) {
    error.value = String(e);
  } finally {
    btLoading.value = false;
  }
}

watch(
  () => props.product,
  () => {
    result.value = null;
    backtests.value = [];
    generate();
    runBacktest();
  },
  { immediate: true },
);
watch(size, () => {
  generate();
  runBacktest();
});
watch(method, generate);

const maxHits = computed(() =>
  Math.max(1, ...backtests.value.flatMap((b) => b.hits_distribution.map((h) => h.draws))),
);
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
      làm tăng xác suất trúng. Các gợi ý dưới đây chỉ là cách chọn số dựa trên thống kê quá khứ, để tham khảo cho vui.
      Bảng <i>Kiểm chứng</i> bên dưới cho thấy điều đó trên dữ liệu thật.
    </p>

    <div class="filters" style="margin-bottom: 12px">
      <span class="muted">{{ methods.find((m) => m.key === method).hint }}</span>
      <span style="flex: 1" />
      <label v-if="isKeno">Số lượng số/vé
        <select v-model.number="size">
          <option v-for="n in 10" :key="n" :value="n">{{ n }}</option>
        </select>
      </label>
      <label>Số vé
        <select v-model.number="tickets">
          <option v-for="n in [1, 3, 5, 10]" :key="n" :value="n">{{ n }}</option>
        </select>
      </label>
      <button class="primary" :disabled="loading" @click="generate">{{ loading ? "Đang tạo…" : "Tạo gợi ý mới" }}</button>
    </div>

    <p v-if="error" class="error">{{ error }}</p>
    <template v-if="result">
      <table>
        <tbody>
          <tr v-for="(t, i) in result.tickets" :key="i">
            <td style="width: 60px" class="muted">Vé {{ i + 1 }}</td>
            <td>
              <div class="balls">
                <span
                  v-for="x in t.numbers"
                  :key="x.n"
                  class="ball"
                  :class="{ hot: x.hot && !x.cold, cold: x.cold && !x.hot }"
                  :title="x.hot ? 'Số nóng' : x.cold ? 'Số lâu chưa về' : ''"
                  :style="is3d ? { width: '44px', borderRadius: '8px' } : null"
                >{{ pad(x.n) }}</span>
                <template v-if="t.special !== undefined">
                  <span class="muted small" style="align-self: center">+ số đặc biệt</span>
                  <span class="ball bonus">{{ t.special }}</span>
                </template>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
      <p class="small muted">
        Dựa trên {{ fmtInt(result.based_on_draws) }} kỳ; "nóng"/"lâu chưa về" tính trên {{ fmtInt(result.window) }} kỳ gần nhất.
        <span class="ball hot mini">n</span> số nóng ·
        <span class="ball cold mini">n</span> số lâu chưa về
      </p>
    </template>

    <h3>Kiểm chứng: nếu đã dùng các cách này cho các kỳ vừa qua</h3>
    <p class="small muted">
      Với mỗi kỳ, tạo 1 vé chỉ từ dữ liệu <i>trước</i> kỳ đó, rồi đếm số trùng với kết quả thật.
      So sánh với mức trung bình của một vé chọn ngẫu nhiên.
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
.filters select { font: inherit; font-size: 13px; padding: 3px 6px; border: 1px solid var(--border); border-radius: 6px; }
button.primary { background: var(--accent); color: #fff; border-color: var(--accent); }
.ball.hot { background: var(--accent); color: #fff; }
.ball.cold { background: #dbeafe; color: var(--blue); }
.ball.mini { width: 18px; height: 18px; font-size: 10px; vertical-align: middle; }
.dist { display: flex; align-items: flex-end; gap: 3px; height: 40px; }
.dist-col { display: flex; flex-direction: column; align-items: center; justify-content: flex-end; height: 100%; width: 18px; font-size: 10px; color: var(--muted); }
.dist-bar { width: 100%; background: var(--accent); border-radius: 2px 2px 0 0; min-height: 1px; }
</style>
