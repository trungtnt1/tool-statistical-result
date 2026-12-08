<script setup>
import { computed } from "vue";

const props = defineProps({
  items: { type: Array, required: true }, // [{ number, count, pct }]
  height: { type: Number, default: 220 },
});

const W = 1000;
const pad = { l: 36, r: 8, t: 10, b: 26 };

const max = computed(() => Math.max(1, ...props.items.map((i) => i.count)));
const avg = computed(() => (props.items.length ? props.items.reduce((s, i) => s + i.count, 0) / props.items.length : 0));
const bw = computed(() => (W - pad.l - pad.r) / Math.max(1, props.items.length));
const y = (v) => props.height - pad.b - (v / max.value) * (props.height - pad.t - pad.b);
const ticks = computed(() => [...new Set([0, 0.5, 1].map((f) => Math.round(max.value * f)))]);
const labelEvery = computed(() => (props.items.length > 50 ? 5 : props.items.length > 20 ? 2 : 1));
const fill = (c) => (c >= avg.value ? "var(--accent)" : "#f3a5a9");
</script>

<template>
  <svg :viewBox="`0 0 ${W} ${height}`" width="100%" role="img" aria-label="Biểu đồ tần suất">
    <g v-for="t in ticks" :key="t">
      <line :x1="pad.l" :x2="W - pad.r" :y1="y(t)" :y2="y(t)" stroke="#e3e6eb" />
      <text :x="pad.l - 6" :y="y(t) + 4" text-anchor="end" font-size="11" fill="#687082">{{ t }}</text>
    </g>
    <g v-for="(it, i) in items" :key="it.number">
      <rect
        :x="pad.l + i * bw + bw * 0.12"
        :y="y(it.count)"
        :width="bw * 0.76"
        :height="Math.max(0, height - pad.b - y(it.count))"
        :fill="fill(it.count)"
        rx="2"
      >
        <title>Số {{ it.number }}: {{ it.count }} lần ({{ it.pct }}%)</title>
      </rect>
      <text
        v-if="i % labelEvery === 0"
        :x="pad.l + i * bw + bw / 2"
        :y="height - 8"
        text-anchor="middle"
        font-size="11"
        fill="#687082"
      >{{ it.number }}</text>
    </g>
    <line :x1="pad.l" :x2="W - pad.r" :y1="y(avg)" :y2="y(avg)" stroke="#1d2330" stroke-dasharray="4 4" />
    <text :x="W - pad.r" :y="y(avg) - 4" text-anchor="end" font-size="11" fill="#1d2330">TB {{ avg.toFixed(1) }}</text>
  </svg>
</template>
