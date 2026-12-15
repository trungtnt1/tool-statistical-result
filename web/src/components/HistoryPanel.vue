<script setup>
import { computed, ref, watch } from "vue";
import { api, fmtDate, fmtDateTimeShort, fmtInt } from "../api";
import LineChart from "./LineChart.vue";
import {
  clearHistory,
  compareTicket,
  downloadCsv,
  fmtTicket,
  history,
  KEEP_DAYS,
  loadHistory,
  removeEntry,
  savedWins,
  stamp,
  storage,
  storageNote,
  needsLogin,
  syncError,
} from "../history";

const props = defineProps({ product: String, products: Array, version: Number });
const emit = defineEmits(["login"]);

const scope = ref("current"); // current | all
const draws = ref({}); // { product: { after_id_num: draw | null } }
const error = ref("");
const loading = ref(false);
const showWins = ref(false);
const toggled = ref({}); // day -> open, when changed by a click

const entries = computed(() =>
  scope.value === "all" ? history.value : history.value.filter((e) => e.product === props.product),
);

async function loadDraws() {
  error.value = "";
  const byProduct = {};
  for (const e of entries.value) (byProduct[e.product] ||= new Set()).add(e.after_id_num);
  loading.value = true;
  try {
    const out = {};
    // the API answers at most 200 ids per call
    await Promise.all(
      Object.entries(byProduct).map(async ([p, ids]) => {
        const list = [...ids];
        out[p] = {};
        for (let i = 0; i < list.length; i += 200) {
          Object.assign(out[p], await api.nextDraws(p, list.slice(i, i + 200).join(",")));
        }
      }),
    );
    draws.value = out;
  } catch (e) {
    error.value = String(e);
  } finally {
    loading.value = false;
  }
}
watch([entries, () => history.value.length, () => props.version], loadDraws, { immediate: true });
// a result entered by hand or fetched: the server may now have new wins to store
watch(() => props.version, loadHistory);

const drawFor = (e) => draws.value[e.product]?.[String(e.after_id_num)] ?? null;
const is3d = (p) => p === "3d" || p === "3d_pro";
const pad = (p, n) => (is3d(p) ? String(n).padStart(3, "0") : n);

const rows = computed(() =>
  entries.value.map((e) => {
    const draw = drawFor(e);
    const tickets = e.tickets.map((t) => ({ ...t, cmp: compareTicket(e.product, t, draw) }));
    const best = draw ? Math.max(...tickets.map((t) => t.cmp.hits)) : null;
    return { e, draw, tickets, best };
  }),
);

const universe = (p) => {
  const m = props.products.find((x) => x.key === p);
  return m ? m.max_value - m.min_value + 1 : 1;
};
// numbers drawn per draw that tickets are compared with
const drawnCount = { power_655: 6, power_645: 6, power_535: 5, keno: 20, "3d": 20, "3d_pro": 20 };

const summary = computed(() => {
  let n = 0;
  let hits = 0;
  let expected = 0;
  for (const r of rows.value) {
    if (!r.draw) continue;
    for (const t of r.tickets) {
      n += 1;
      hits += t.cmp.hits;
      expected += (t.numbers.length * (drawnCount[r.e.product] ?? 0)) / universe(r.e.product);
    }
  }
  return { n, avg: n ? hits / n : 0, expected: n ? expected / n : 0, pending: rows.value.filter((r) => !r.draw).length };
});

const fmtTime = fmtDateTimeShort;

// ---- "trúng": a ticket counts as a win only with at least 3 matching numbers ----
// (Max 3D / 3D Pro tickets hold a single number, so any matched prize counts.)
const WIN_HITS = 3;
const winNeed = (p) => (is3d(p) ? 1 : WIN_HITS);
const isWin = (p, cmp) => !!cmp && cmp.hits >= winNeed(p);

function logChoose(n, k) {
  let s = 0;
  for (let i = 1; i <= k; i++) s += Math.log(n - k + i) - Math.log(i);
  return s;
}
/** Chance that a random ticket of `size` numbers wins (hypergeometric P(hits >= need)). */
function randomWinChance(p, size) {
  const N = universe(p);
  const K = drawnCount[p] ?? 0;
  const need = winNeed(p);
  if (!K || size <= 0 || N < size) return 0;
  let prob = 0;
  for (let k = need; k <= Math.min(size, K); k++) {
    if (size - k > N - K) continue;
    prob += Math.exp(logChoose(K, k) + logChoose(N - K, size - k) - logChoose(N, size));
  }
  return prob;
}

const methodColors = { random: "#687082", hot: "#d4202a", cold: "#2563eb", balanced: "#15803d", manual: "#7c3aed" };
const methodOrder = ["random", "hot", "cold", "balanced", "manual"];

// compared suggestions, oldest first: every new comparison moves the running win rate
const timeline = computed(() =>
  rows.value.filter((r) => r.draw).sort((a, b) => a.e.created_at.localeCompare(b.e.created_at)),
);

const byMethod = computed(() => {
  const m = {};
  for (const r of timeline.value) {
    const s = (m[r.e.method] ||= {
      method: r.e.method,
      label: r.e.method_label,
      draws: 0,
      winDraws: 0,
      tickets: 0,
      winTickets: 0,
      best: 0,
      expected: 0,
    });
    s.draws += 1;
    let won = false;
    for (const t of r.tickets) {
      s.tickets += 1;
      s.expected += randomWinChance(r.e.product, t.numbers.length);
      s.best = Math.max(s.best, t.cmp.hits);
      if (isWin(r.e.product, t.cmp)) {
        s.winTickets += 1;
        won = true;
      }
    }
    if (won) s.winDraws += 1;
  }
  return methodOrder
    .filter((k) => m[k])
    .concat(Object.keys(m).filter((k) => !methodOrder.includes(k)))
    .map((k) => ({ ...m[k], rate: (100 * m[k].winTickets) / m[k].tickets, expectedRate: (100 * m[k].expected) / m[k].tickets }));
});

const chart = computed(() => {
  const steps = timeline.value.map((r, i) => `#${i + 1} · ${fmtDate(r.draw.date)}`);
  const acc = {};
  const total = { tickets: 0, wins: 0 };
  const series = {};
  const all = { key: "all", label: "Tất cả phương án", color: "#1d2330", points: [] };
  let expected = 0;
  timeline.value.forEach((r, i) => {
    const a = (acc[r.e.method] ||= { tickets: 0, wins: 0 });
    const wins = r.tickets.filter((t) => isWin(r.e.product, t.cmp)).length;
    a.tickets += r.tickets.length;
    a.wins += wins;
    total.tickets += r.tickets.length;
    total.wins += wins;
    for (const t of r.tickets) expected += randomWinChance(r.e.product, t.numbers.length);
    const s = (series[r.e.method] ||= {
      key: r.e.method,
      label: r.e.method_label,
      color: methodColors[r.e.method] ?? "#b45309",
      points: [],
    });
    // carry every method's latest rate forward so the lines stay continuous
    for (const [k, ser] of Object.entries(series)) {
      const v = acc[k];
      ser.points[i] = v ? { y: (100 * v.wins) / v.tickets, label: `${v.wins}/${v.tickets} vé` } : null;
    }
    s.points[i].label = `${a.wins}/${a.tickets} vé · kỳ này trúng ${wins}`;
    all.points[i] = { y: (100 * total.wins) / total.tickets, label: `${total.wins}/${total.tickets} vé` };
  });
  const list = methodOrder.filter((k) => series[k]).map((k) => series[k]);
  for (const k of Object.keys(series)) if (!methodOrder.includes(k)) list.push(series[k]);
  if (list.length > 1) list.push(all);
  // random-chance reference only makes sense for a single product
  const products = new Set(timeline.value.map((r) => r.e.product));
  const reference = products.size === 1 && total.tickets ? (100 * expected) / total.tickets : null;
  return { steps, series: list, reference };
});

const isBonus = (p, i) => (p === "power_655" && i === 6) || (p === "power_535" && i === 5);
const productLabel = (p) => props.products.find((x) => x.key === p)?.label ?? p;

// every winning ticket (>= 3 numbers), latest draw first: the ones stored in the database
// (Power 6/55 / Mega 6/45, kept after the suggestion is deleted) plus those still in the history
const wins = computed(() => {
  const out = new Map();
  for (const w of savedWins.value) {
    if (scope.value !== "all" && w.product !== props.product) continue;
    const result = w.draw_numbers.split(" ").map(Number);
    if (w.bonus !== null && w.bonus !== undefined) result.push(w.bonus);
    for (const t of w.detail) {
      out.set(`${w.suggestion_id}-${t.ticket}`, {
        key: `${w.suggestion_id}-${t.ticket}`,
        product: w.product,
        productLabel: productLabel(w.product),
        method: history.value.find((e) => e.method_label === w.method_label)?.method,
        methodLabel: w.method_label,
        created: w.suggested_at,
        date: w.draw_date,
        drawId: w.draw_id,
        ticketNo: t.ticket,
        numbers: t.numbers,
        matched: t.matched,
        result,
        hits: t.hits,
        note: t.bonus ? `trùng số bonus ${w.bonus}` : "",
      });
    }
  }
  for (const r of timeline.value) {
    r.tickets.forEach((t, i) => {
      const key = `${r.e.id}-${i + 1}`;
      if (!isWin(r.e.product, t.cmp) || out.has(key)) return;
      out.set(key, {
        key,
        product: r.e.product,
        productLabel: r.e.product_label,
        method: r.e.method,
        methodLabel: r.e.method_label,
        created: r.e.created_at,
        date: r.draw.date,
        drawId: r.draw.id,
        ticketNo: i + 1,
        numbers: t.numbers,
        matched: t.cmp.matched,
        result: is3d(r.e.product) ? null : r.draw.result,
        hits: t.cmp.hits,
        note: t.cmp.note,
      });
    });
  }
  return [...out.values()].sort((a, b) => b.date.localeCompare(a.date) || b.created.localeCompare(a.created));
});

// the list, grouped by day (Vietnam date): today is open, older days are folded
const todayLabel = () => fmtDate(new Date().toISOString());
const days = computed(() => {
  const today = todayLabel();
  const groups = [];
  for (const r of rows.value) {
    const day = fmtDate(r.e.created_at);
    let g = groups[groups.length - 1];
    if (!g || g.day !== day) groups.push((g = { day, isToday: day === today, rows: [], pending: 0, best: null, winTickets: 0 }));
    g.rows.push(r);
    if (!r.draw) g.pending += 1;
    else {
      g.best = Math.max(g.best ?? 0, r.best);
      g.winTickets += r.tickets.filter((t) => isWin(r.e.product, t.cmp)).length;
    }
  }
  return groups.map((g) => ({ ...g, open: toggled.value[g.day] ?? g.isToday }));
});
const toggleDay = (d) => (toggled.value = { ...toggled.value, [d.day]: !d.open });

function exportHistory() {
  const out = [];
  for (const r of rows.value) {
    r.tickets.forEach((t, i) => {
      out.push([
        fmtTime(r.e.created_at),
        r.e.product_label,
        r.e.method_label,
        r.e.after_id,
        i + 1,
        fmtTicket(r.e.product, t),
        t.special ?? "",
        r.draw?.id ?? "chưa có",
        r.draw ? fmtDate(r.draw.date) : "",
        r.draw ? (is3d(r.e.product) ? Object.values(r.draw.result).flat().join(" ") : r.draw.result.join(" ")) : "",
        t.cmp ? t.cmp.matched.map((n) => pad(r.e.product, n)).join(" ") : "",
        t.cmp ? t.cmp.hits : "",
        t.cmp?.note ?? "",
      ]);
    });
  }
  downloadCsv(
    `lich-su-goi-y_${scope.value === "all" ? "tat-ca" : props.product}_${stamp()}.csv`,
    ["Thời gian gợi ý", "Sản phẩm", "Cách chọn", "Sau kỳ", "Vé", "Dãy số", "Số đặc biệt", "Kỳ kết quả", "Ngày quay", "Kết quả", "Số trùng", "Số lượng trùng", "Ghi chú"],
    out,
  );
}

async function refreshAll() {
  await loadHistory();
  await loadDraws();
}

function clearAll() {
  const what = scope.value === "all" ? "toàn bộ lịch sử gợi ý" : `lịch sử gợi ý của sản phẩm này`;
  if (confirm(`Xoá ${what} khỏi database (số liệu thống kê cũng mất)? Không thể hoàn tác.`)) clearHistory(scope.value === "all" ? null : props.product);
}
</script>

<template>
  <section class="card">
    <h2>
      Lịch sử gợi ý &amp; so sánh kết quả
      <span class="spacer" />
      <span class="seg">
        <button :class="{ on: scope === 'current' }" @click="scope = 'current'">Sản phẩm này</button>
        <button :class="{ on: scope === 'all' }" @click="scope = 'all'">Tất cả</button>
      </span>
      <button class="tool" :disabled="!rows.length" @click="exportHistory" title="Tải lịch sử đang xem ra file CSV (không xoá gì)">⬇ Xuất CSV</button>
      <button class="tool" @click="refreshAll">↻ Cập nhật</button>
      <button class="tool danger" :disabled="!rows.length" @click="clearAll">Xoá</button>
    </h2>
    <p class="small muted">
      Mỗi lần quay gợi ý được lưu vào <b>{{ storageNote || "…" }}</b> và so sánh với kỳ quay ngay sau thời điểm gợi ý.
      <template v-if="storage === 'server'">Xem được trên mọi máy đăng nhập cùng tài khoản.</template>
      <template v-else-if="storage === 'local' && !needsLogin">Máy chủ chưa có database nên lịch sử chỉ nằm trên trình duyệt này.</template>
      Gợi ý được giữ {{ KEEP_DAYS }} ngày gần nhất rồi tự xoá; vé gợi ý trúng (≥ {{ WIN_HITS }} số) của Power 6/55 và Mega 6/45
      được lưu lại vĩnh viễn trong database. "Xuất CSV" chỉ tải file về máy.
    </p>
    <p v-if="needsLogin" class="login-note">
      🔒 Bạn chưa đăng nhập: lịch sử đang tạm giữ trên trình duyệt này.
      <button class="tool" @click="emit('login')">Đăng nhập</button>
      để lưu vào tài khoản (các lần gợi ý đang giữ sẽ được chuyển vào tài khoản).
    </p>
    <p v-if="syncError" class="error">{{ syncError }}</p>
    <p v-if="error" class="error">{{ error }}</p>

    <div v-if="summary.n" class="kpis">
      <div class="kpi"><div class="v">{{ fmtInt(summary.n) }}</div><div class="l">vé đã có kết quả</div></div>
      <div class="kpi"><div class="v">{{ summary.avg.toFixed(2) }}</div><div class="l">số trùng trung bình / vé</div></div>
      <div class="kpi"><div class="v">{{ summary.expected.toFixed(2) }}</div><div class="l">mức kỳ vọng nếu chọn ngẫu nhiên</div></div>
      <div class="kpi"><div class="v">{{ fmtInt(summary.pending) }}</div><div class="l">lần gợi ý đang chờ kết quả</div></div>
    </div>

    <template v-if="byMethod.length">
      <h3>Phương án nào trúng bao nhiêu lần</h3>
      <p class="small muted">
        Một vé được tính là <b>trúng</b> khi trùng từ {{ WIN_HITS }} số trở lên với kết quả
        (Max 3D / 3D Pro: trùng một giải bất kỳ). Một lần dự đoán tính là trúng nếu có ít nhất 1 vé trúng.
      </p>
      <table class="by-method">
        <thead>
          <tr>
            <th>Phương án</th>
            <th class="num">Lần dự đoán</th>
            <th class="num">Lần trúng</th>
            <th class="num">Vé</th>
            <th class="num">Vé trúng</th>
            <th class="num">Tỷ lệ vé trúng</th>
            <th class="num">Ngẫu nhiên kỳ vọng</th>
            <th class="num">Trùng nhiều nhất</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="m in byMethod" :key="m.method">
            <td><span class="dot" :style="{ background: methodColors[m.method] ?? '#b45309' }" />{{ m.label }}</td>
            <td class="num">{{ fmtInt(m.draws) }}</td>
            <td class="num"><b :class="{ 'hit-text': m.winDraws }">{{ fmtInt(m.winDraws) }}</b></td>
            <td class="num">{{ fmtInt(m.tickets) }}</td>
            <td class="num"><b :class="{ 'hit-text': m.winTickets }">{{ fmtInt(m.winTickets) }}</b></td>
            <td class="num"><b>{{ m.rate.toFixed(1) }}%</b></td>
            <td class="num muted">{{ m.expectedRate.toFixed(1) }}%</td>
            <td class="num">{{ m.best }} số</td>
          </tr>
        </tbody>
      </table>

      <h3 class="chart-head">
        Tỷ lệ vé trúng cộng dồn sau mỗi lần so sánh
        <span class="spacer" />
        <button class="tool" :class="{ on: showWins }" :disabled="!wins.length" @click="showWins = !showWins">
          {{ showWins ? "Ẩn chi tiết vé trúng" : `🏆 Xem chi tiết vé trúng (${wins.length})` }}
        </button>
      </h3>
      <p class="small muted">
        Mỗi điểm là một lần gợi ý đã có kết quả (cũ → mới); tỷ lệ = số vé trúng (≥ {{ WIN_HITS }} số) / tổng số vé tính đến lần đó,
        nên mỗi lần có vé trúng đường sẽ nhích lên, không trúng thì giảm dần.
      </p>
      <LineChart
        :series="chart.series"
        :steps="chart.steps"
        :reference="chart.reference"
        :reference-label="chart.reference !== null ? `Ngẫu nhiên ${chart.reference.toFixed(1)}%` : ''"
      />
    </template>

    <h3 v-if="!byMethod.length && wins.length" class="chart-head">
      Vé gợi ý đã trúng
      <span class="spacer" />
      <button class="tool" :class="{ on: showWins }" @click="showWins = !showWins">
        {{ showWins ? "Ẩn chi tiết vé trúng" : `🏆 Xem chi tiết vé trúng (${wins.length})` }}
      </button>
    </h3>
    <div v-if="showWins && wins.length" class="wins">
      <h3>Chi tiết các vé gợi ý trúng (≥ {{ WIN_HITS }} số)</h3>
      <table>
        <thead>
          <tr>
            <th>Ngày quay</th>
            <th>Kỳ</th>
            <th v-if="scope === 'all'">Sản phẩm</th>
            <th>Mô hình dự đoán</th>
            <th>Số gợi ý (xanh = trùng)</th>
            <th>Kết quả kỳ quay</th>
            <th class="num">Trùng</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="w in wins" :key="w.key">
            <td>
              <b>{{ fmtDate(w.date) }}</b>
              <div class="small muted">gợi ý {{ fmtTime(w.created) }}</div>
            </td>
            <td>{{ w.drawId }}</td>
            <td v-if="scope === 'all'">{{ w.productLabel }}</td>
            <td><span class="dot" :style="{ background: methodColors[w.method] ?? '#b45309' }" />{{ w.methodLabel }}</td>
            <td class="ball-cell">
              <span
                v-for="n in w.numbers"
                :key="n"
                class="ball mini-ball"
                :class="{ hit: w.matched.includes(n), miss: !w.matched.includes(n), wide: is3d(w.product) }"
              >{{ pad(w.product, n) }}</span>
              <div class="small muted">vé {{ w.ticketNo }}</div>
            </td>
            <td class="ball-cell">
              <template v-if="w.result">
                <span
                  v-for="(n, i) in w.result"
                  :key="i"
                  class="ball mini-ball"
                  :class="{ bonus: isBonus(w.product, i), hit: !isBonus(w.product, i) && w.matched.includes(n) }"
                >{{ n }}</span>
              </template>
              <template v-else>{{ w.note }}</template>
            </td>
            <td class="num">
              <b class="hit-text">{{ is3d(w.product) ? "trúng" : `${w.hits}/${w.numbers.length}` }}</b>
              <div v-if="w.note && w.result" class="small muted">{{ w.note }}</div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <p v-if="!rows.length" class="muted">Chưa có lần gợi ý nào. Bấm "Quay gợi ý" ở trên để bắt đầu.</p>
    <div v-for="d in days" :key="d.day" class="day">
      <button class="day-head" @click="toggleDay(d)">
        <span class="caret">{{ d.open ? "▾" : "▸" }}</span>
        <b>{{ d.isToday ? `Hôm nay · ${d.day}` : d.day }}</b>
        <span class="tag">{{ d.rows.length }} lần gợi ý</span>
        <span v-if="d.pending" class="tag warn">{{ d.pending }} chờ kết quả</span>
        <span v-if="d.best !== null" class="tag" :class="d.winTickets ? 'ok' : ''">
          Tốt nhất: trùng {{ d.best }}<template v-if="d.winTickets"> · {{ d.winTickets }} vé trúng</template>
        </span>
      </button>
      <template v-if="d.open">
    <div v-for="r in d.rows" :key="r.e.id" class="entry">
      <div class="entry-head">
        <b>{{ fmtTime(r.e.created_at) }}</b>
        <span class="tag">{{ r.e.product_label }}</span>
        <span class="tag">{{ r.e.method_label }}</span>
        <span v-if="r.draw" class="small">
          Kỳ <b>{{ r.draw.id }}</b> ({{ fmtDate(r.draw.date) }}):
          <template v-if="!is3d(r.e.product)">
            <span v-for="(n, i) in r.draw.result" :key="i" class="ball mini-ball" :class="{ bonus: (r.e.product === 'power_655' && i === 6) || (r.e.product === 'power_535' && i === 5) }">{{ n }}</span>
          </template>
          <template v-else>Giải ĐB {{ (r.draw.result['Giải Đặc biệt'] || []).join(", ") }}</template>
        </span>
        <span v-else class="tag warn">Chờ kết quả kỳ sau {{ r.e.after_id }}</span>
        <span v-if="r.draw" class="tag" :class="r.best >= winNeed(r.e.product) ? 'ok' : ''">Tốt nhất: trùng {{ r.best }}<template v-if="r.best >= winNeed(r.e.product)"> · trúng</template></span>
        <span class="spacer" />
        <button class="x" title="Xoá lần gợi ý này" @click="removeEntry(r.e.id)">✕</button>
      </div>
      <div class="entry-tickets">
        <div v-for="(t, i) in r.tickets" :key="i" class="ticket">
          <span class="muted small">Vé {{ i + 1 }}</span>
          <span
            v-for="n in t.numbers"
            :key="n"
            class="ball mini-ball"
            :class="{ hit: t.cmp && t.cmp.matched.includes(n), miss: t.cmp && !t.cmp.matched.includes(n), wide: is3d(r.e.product) }"
          >{{ pad(r.e.product, n) }}</span>
          <span v-if="t.special !== null" class="ball mini-ball bonus">{{ t.special }}</span>
          <span v-if="t.cmp" class="small" :class="isWin(r.e.product, t.cmp) ? 'hit-text' : t.cmp.hits ? '' : 'muted'">
            {{ is3d(r.e.product) ? (t.cmp.hits ? `trúng ${t.cmp.note}` : "không trùng") : `trùng ${t.cmp.hits}/${t.numbers.length}${isWin(r.e.product, t.cmp) ? " · trúng" : ""}` }}
            <template v-if="t.cmp.note && !is3d(r.e.product)"> · {{ t.cmp.note }}</template>
          </span>
        </div>
      </div>
    </div>
      </template>
    </div>
  </section>
</template>

<style scoped>
.tool { font: inherit; font-size: 13px; font-weight: 400; padding: 4px 10px; border: 1px solid var(--border); background: var(--card); border-radius: 6px; cursor: pointer; }
.tool:disabled { opacity: 0.4; cursor: default; }
.tool.danger { color: var(--bad); }
.entry { border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; margin-top: 10px; }
.entry-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 13px; }
.entry-head .spacer { flex: 1; }
.entry-tickets { display: grid; gap: 4px; margin-top: 8px; }
.ticket { display: flex; align-items: center; gap: 4px; flex-wrap: wrap; }
.ticket > .muted { width: 42px; }
.mini-ball { width: 24px; height: 24px; font-size: 11px; }
.mini-ball.wide { width: 36px; border-radius: 6px; }
.mini-ball.hit { background: #16a34a; color: #fff; }
.mini-ball.miss { background: #f1f2f5; color: #687082; }
.hit-text { color: #15803d; font-weight: 600; margin-left: 6px; }
.by-method { margin-bottom: 8px; }
.dot { width: 10px; height: 10px; border-radius: 50%; display: inline-block; margin-right: 6px; }
h3 { font-size: 14px; margin: 16px 0 4px; }
.chart-head { display: flex; align-items: center; gap: 8px; }
.login-note { background: #eff6ff; border: 1px solid #bfdbfe; border-radius: 8px; padding: 8px 12px; font-size: 13px; }
.day { margin-top: 10px; }
.day-head { display: flex; align-items: center; gap: 8px; width: 100%; font: inherit; font-size: 14px; text-align: left; padding: 8px 12px; border: 1px solid var(--border); border-radius: 8px; background: #f7f8fa; cursor: pointer; }
.day-head .tag { margin-right: 0; }
.caret { width: 12px; color: var(--muted); }
.ticket .small { white-space: nowrap; }
.chart-head .spacer { flex: 1; }
.tool.on { background: #eef6f0; border-color: #15803d; color: #15803d; }
.wins { margin-top: 12px; overflow-x: auto; }
.wins td { vertical-align: middle; }
.wins .ball-cell { white-space: nowrap; }
.wins .ball-cell .ball { margin-right: 2px; }
.x { border: none; background: none; color: var(--muted); cursor: pointer; font-size: 14px; }
</style>
