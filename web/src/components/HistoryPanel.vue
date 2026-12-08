<script setup>
import { computed, ref, watch } from "vue";
import { api, fmtInt } from "../api";
import { clearHistory, compareTicket, downloadCsv, fmtTicket, history, removeEntries, removeEntry, stamp } from "../history";

const props = defineProps({ product: String, products: Array, version: Number });

const scope = ref("current"); // current | all
const draws = ref({}); // { product: { after_id_num: draw | null } }
const error = ref("");
const loading = ref(false);
const exportNote = ref("");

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
    await Promise.all(
      Object.entries(byProduct).map(async ([p, ids]) => {
        out[p] = await api.nextDraws(p, [...ids].join(","));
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

function fmtTime(iso) {
  return new Date(iso).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", dateStyle: "short", timeStyle: "short" });
}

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
        r.draw?.date ?? "",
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
  // the CSV is now the record: reset the exported part of the browser storage
  const count = rows.value.length;
  removeEntries(rows.value.map((r) => r.e.id));
  exportNote.value = `Đã xuất ${count} lần gợi ý ra CSV và xoá khỏi trình duyệt.`;
}

function clearAll() {
  const what = scope.value === "all" ? "toàn bộ lịch sử gợi ý" : `lịch sử gợi ý của sản phẩm này`;
  if (confirm(`Xoá ${what}? Không thể hoàn tác.`)) clearHistory(scope.value === "all" ? null : props.product);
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
      <button class="tool" :disabled="!rows.length" @click="exportHistory" title="Tải file CSV rồi xoá các lần gợi ý đã xuất khỏi trình duyệt">⬇ Xuất CSV &amp; làm mới</button>
      <button class="tool" :disabled="!rows.length" @click="loadDraws">↻ Cập nhật</button>
      <button class="tool danger" :disabled="!rows.length" @click="clearAll">Xoá</button>
    </h2>
    <p class="small muted">
      Mỗi lần quay gợi ý được lưu trên trình duyệt này và so sánh với kỳ quay ngay sau thời điểm gợi ý.
      Lịch sử không đồng bộ giữa các máy/trình duyệt. "Xuất CSV &amp; làm mới" tải file CSV rồi xoá các lần gợi ý
      đã xuất (theo phạm vi đang xem) khỏi trình duyệt.
    </p>
    <p v-if="exportNote" class="small export-note">{{ exportNote }}</p>
    <p v-if="error" class="error">{{ error }}</p>

    <div v-if="summary.n" class="kpis">
      <div class="kpi"><div class="v">{{ fmtInt(summary.n) }}</div><div class="l">vé đã có kết quả</div></div>
      <div class="kpi"><div class="v">{{ summary.avg.toFixed(2) }}</div><div class="l">số trùng trung bình / vé</div></div>
      <div class="kpi"><div class="v">{{ summary.expected.toFixed(2) }}</div><div class="l">mức kỳ vọng nếu chọn ngẫu nhiên</div></div>
      <div class="kpi"><div class="v">{{ fmtInt(summary.pending) }}</div><div class="l">lần gợi ý đang chờ kết quả</div></div>
    </div>

    <p v-if="!rows.length" class="muted">Chưa có lần gợi ý nào. Bấm "Quay gợi ý" ở trên để bắt đầu.</p>
    <div v-for="r in rows" :key="r.e.id" class="entry">
      <div class="entry-head">
        <b>{{ fmtTime(r.e.created_at) }}</b>
        <span class="tag">{{ r.e.product_label }}</span>
        <span class="tag">{{ r.e.method_label }}</span>
        <span v-if="r.draw" class="small">
          Kỳ <b>{{ r.draw.id }}</b> ({{ r.draw.date }}):
          <template v-if="!is3d(r.e.product)">
            <span v-for="(n, i) in r.draw.result" :key="i" class="ball mini-ball" :class="{ bonus: (r.e.product === 'power_655' && i === 6) || (r.e.product === 'power_535' && i === 5) }">{{ n }}</span>
          </template>
          <template v-else>Giải ĐB {{ (r.draw.result['Giải Đặc biệt'] || []).join(", ") }}</template>
        </span>
        <span v-else class="tag warn">Chờ kết quả kỳ sau {{ r.e.after_id }}</span>
        <span v-if="r.draw" class="tag" :class="r.best > 0 ? 'ok' : ''">Tốt nhất: trùng {{ r.best }}</span>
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
          <span v-if="t.cmp" class="small" :class="t.cmp.hits ? 'hit-text' : 'muted'">
            {{ is3d(r.e.product) ? (t.cmp.hits ? `trúng ${t.cmp.note}` : "không trùng") : `trùng ${t.cmp.hits}/${t.numbers.length}` }}
            <template v-if="t.cmp.note && !is3d(r.e.product)"> · {{ t.cmp.note }}</template>
          </span>
        </div>
      </div>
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
.export-note { color: #15803d; }
.x { border: none; background: none; color: var(--muted); cursor: pointer; font-size: 14px; }
</style>
