<script setup>
defineProps({ product: String, row: Object });

const prizeOrder = ["Giải Đặc biệt", "Giải Nhất", "Giải Nhì", "Giải ba"];
const sortedPrizes = (r) =>
  Object.entries(r || {})
    .filter(([, nums]) => nums)
    .sort(([a], [b]) => prizeOrder.indexOf(a) - prizeOrder.indexOf(b));
// leading numbers that are the main draw; the rest are the bonus/special number
const mainSize = { power_655: 6, power_535: 5 };
const isBonus = (product, i) => mainSize[product] !== undefined && i >= mainSize[product];
</script>

<template>
  <div v-if="product === '3d' || product === '3d_pro'" class="prizes">
    <div v-for="[name, nums] in sortedPrizes(row.result)" :key="name">
      <b>{{ name }}</b><code v-for="(n, i) in nums" :key="i">{{ n }}</code>
    </div>
  </div>
  <div v-else-if="product === 'bingo18'" class="balls">
    <span v-for="(n, i) in row.result" :key="i" class="ball dice">{{ n }}</span>
    <span class="tag">Tổng {{ row.total }}</span>
    <span class="tag">{{ row.large_small }}</span>
  </div>
  <div v-else class="balls">
    <span
      v-for="(n, i) in row.result"
      :key="i"
      class="ball"
      :class="{ bonus: isBonus(product, i) }"
      :title="isBonus(product, i) ? 'Số đặc biệt / bonus' : ''"
    >{{ n }}</span>
    <template v-if="product === 'keno'">
      <span v-if="row.big_small" class="tag">{{ row.big_small }}</span>
      <span v-if="row.odd_even" class="tag">{{ row.odd_even }}</span>
    </template>
  </div>
</template>
