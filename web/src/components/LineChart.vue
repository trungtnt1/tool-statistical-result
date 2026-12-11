<script setup>
import { computed, ref } from "vue";

const props = defineProps({
  // [{ key, label, color, points: [{ y, label }] }] -- points share one x axis (index = step)
  series: { type: Array, required: true },
  steps: { type: Array, default: () => [] }, // x labels, one per step
  reference: { type: Number, default: null }, // dashed horizontal line (e.g. random expectation)
  referenceLabel: { type: String, default: "" },
  height: { type: Number, default: 260 },
  unit: { type: String, default: "%" },
});

const W = 1000;
const pad = { l: 44, r: 16, t: 12, b: 28 };
const hover = ref(null); // step index

const n = computed(() => Math.max(1, props.steps.length));
const scale = computed(() => {
  const all = props.series.flatMap((s) => s.points.filter(Boolean).map((p) => p.y));
  if (props.reference !== null) all.push(props.reference);
  const m = Math.max(1, ...all) * 1.1;
  const step = [1, 2, 5, 10, 20, 25].find((s) => m / s <= 5) ?? 50;
  // a percentage never goes above 100%
  const max = Math.ceil(m / step) * step;
  return { max: props.unit === "%" ? Math.min(max, 100) : max, step };
});
const maxY = computed(() => scale.value.max);
const x = (i) => pad.l + (n.value === 1 ? (W - pad.l - pad.r) / 2 : (i / (n.value - 1)) * (W - pad.l - pad.r));
const y = (v) => props.height - pad.b - (v / maxY.value) * (props.height - pad.t - pad.b);
const ticks = computed(() => {
  const out = [];
  for (let v = 0; v <= scale.value.max + 1e-9; v += scale.value.step) out.push(v);
  return out;
});
const anchor = (i) => (n.value > 1 && i === 0 ? "start" : n.value > 1 && i === n.value - 1 ? "end" : "middle");
const labelEvery = computed(() => Math.max(1, Math.ceil(n.value / 12)));

const paths = computed(() =>
  props.series.map((s) => {
    let d = "";
    let pen = false;
    s.points.forEach((p, i) => {
      if (!p) return; // a series has no value before its first comparison
      d += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(p.y).toFixed(1)}`;
      pen = true;
    });
    return { ...s, d };
  }),
);

function onMove(ev) {
  const svg = ev.currentTarget;
  const pt = svg.createSVGPoint();
  pt.x = ev.clientX;
  pt.y = ev.clientY;
  const loc = pt.matrixTransform(svg.getScreenCTM().inverse());
  const i = n.value === 1 ? 0 : Math.round(((loc.x - pad.l) / (W - pad.l - pad.r)) * (n.value - 1));
  hover.value = i >= 0 && i < props.steps.length ? i : null;
}
const tipX = computed(() => (hover.value === null ? 0 : x(hover.value)));
</script>

<template>
  <div class="wrap">
    <svg
      :viewBox="`0 0 ${W} ${height}`"
      width="100%"
      role="img"
      aria-label="Biểu đồ tỷ lệ trùng cộng dồn"
      @mousemove="onMove"
      @mouseleave="hover = null"
    >
      <g v-for="t in ticks" :key="t">
        <line :x1="pad.l" :x2="W - pad.r" :y1="y(t)" :y2="y(t)" stroke="#e3e6eb" />
        <text :x="pad.l - 6" :y="y(t) + 4" text-anchor="end" font-size="11" fill="#687082">{{ t }}{{ unit }}</text>
      </g>
      <template v-for="(s, i) in steps" :key="i">
        <text v-if="(i % labelEvery === 0 && steps.length - 1 - i > labelEvery) || i === steps.length - 1" :x="x(i)" :y="height - 8" :text-anchor="anchor(i)" font-size="11" fill="#687082">{{ s }}</text>
      </template>
      <template v-if="reference !== null">
        <line :x1="pad.l" :x2="W - pad.r" :y1="y(reference)" :y2="y(reference)" stroke="#1d2330" stroke-dasharray="5 4" />
        <text :x="W - pad.r" :y="y(reference) - 5" text-anchor="end" font-size="11" fill="#1d2330">{{ referenceLabel }}</text>
      </template>
      <line v-if="hover !== null" :x1="tipX" :x2="tipX" :y1="pad.t" :y2="height - pad.b" stroke="#c4c9d2" />
      <g v-for="s in paths" :key="s.key">
        <path :d="s.d" fill="none" :stroke="s.color" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" />
        <template v-for="(p, i) in s.points" :key="i">
          <circle v-if="p" :cx="x(i)" :cy="y(p.y)" :r="hover === i ? 5 : steps.length > 60 ? 0 : 3" :fill="s.color" stroke="#fff" stroke-width="1.5" />
        </template>
      </g>
    </svg>
    <div v-if="hover !== null" class="tip" :style="{ left: `${(tipX / W) * 100}%` }">
      <div class="tip-title">{{ steps[hover] }}</div>
      <template v-for="s in series" :key="s.key">
        <div v-if="s.points[hover]" class="tip-row">
          <span class="dot" :style="{ background: s.color }" />
          <span>{{ s.label }}</span>
          <b>{{ s.points[hover].y.toFixed(1) }}{{ unit }}</b>
          <span v-if="s.points[hover].label" class="muted">{{ s.points[hover].label }}</span>
        </div>
      </template>
    </div>
    <div class="legend">
      <span v-for="s in series" :key="s.key" class="legend-item"><span class="dot" :style="{ background: s.color }" />{{ s.label }}</span>
      <span v-if="reference !== null" class="legend-item"><span class="dash" />{{ referenceLabel }}</span>
    </div>
  </div>
</template>

<style scoped>
.wrap { position: relative; }
svg { display: block; cursor: crosshair; }
.tip {
  position: absolute;
  top: 4px;
  transform: translateX(-50%);
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 6px 10px;
  font-size: 12px;
  pointer-events: none;
  box-shadow: 0 4px 14px rgba(0, 0, 0, 0.08);
  white-space: nowrap;
  z-index: 2;
}
.tip-title { font-weight: 600; margin-bottom: 4px; }
.tip-row { display: flex; align-items: center; gap: 6px; }
.legend { display: flex; flex-wrap: wrap; gap: 14px; font-size: 12px; margin-top: 4px; }
.legend-item { display: inline-flex; align-items: center; gap: 6px; }
.dot { width: 10px; height: 10px; border-radius: 50%; display: inline-block; }
.dash { width: 18px; border-top: 2px dashed #1d2330; display: inline-block; }
</style>
