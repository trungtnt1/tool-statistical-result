<script setup>
import { computed, ref, watch } from "vue";
import { api, fmtInt } from "../api";
import BarChart from "./BarChart.vue";

const props = defineProps({ product: String });
const periods = [
  { days: 30, label: "30 ngày" },
  { days: 90, label: "90 ngày" },
  { days: 365, label: "1 năm" },
  { days: 0, label: "Tất cả" },
];
const days = ref(90);
const data = ref(null);
const error = ref("");

async function load() {
  error.value = "";
  try {
    data.value = await api.frequency(props.product, days.value);
  } catch (e) {
    error.value = String(e);
  }
}
watch([() => props.product, days], load, { immediate: true });

const wide = computed(() => (data.value?.items.length ?? 0) > 100);
const ranked = computed(() => [...(data.value?.items ?? [])].sort((a, b) => b.count - a.count));
const top = computed(() => ranked.value.slice(0, 10));
const bottom = computed(() => ranked.value.slice(-10).reverse());
const pad = (n) => (wide.value ? String(n).padStart(3, "0") : n);
</script>

<template>
  <section class="card">
    <h2>
      Thống kê tần suất
      <span class="spacer" />
      <span class="seg">
        <button v-for="p in periods" :key="p.days" :class="{ on: days === p.days }" @click="days = p.days">
          {{ p.label }}
        </button>
      </span>
    </h2>
    <p v-if="error" class="error">{{ error }}</p>
    <template v-if="data">
      <p class="small muted">
        {{ fmtInt(data.draws) }} kỳ, {{ fmtInt(data.total_numbers) }} lượt số.
        <template v-if="!wide">Cột đậm: xuất hiện nhiều hơn mức trung bình (đường nét đứt). Di chuột lên cột để xem chi tiết.</template>
        <template v-else>Max 3D có 1000 số (000–999) nên chỉ hiển thị nhóm về nhiều nhất và ít nhất.</template>
      </p>
      <BarChart v-if="!wide" :items="data.items" />
      <div class="row2" style="margin-top: 12px">
        <div>
          <b class="small">Về nhiều nhất</b>
          <table>
            <tbody>
              <tr v-for="it in top" :key="it.number">
                <td><span class="ball">{{ pad(it.number) }}</span></td>
                <td class="num">{{ fmtInt(it.count) }} lần</td>
                <td class="num muted">{{ it.pct }}%</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div>
          <b class="small">Về ít nhất</b>
          <table>
            <tbody>
              <tr v-for="it in bottom" :key="it.number">
                <td><span class="ball">{{ pad(it.number) }}</span></td>
                <td class="num">{{ fmtInt(it.count) }} lần</td>
                <td class="num muted">{{ it.pct }}%</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>
  </section>
</template>
