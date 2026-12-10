<script setup>
import { computed, ref, watch } from "vue";
import { api, fmtDate, fmtInt } from "../api";

const props = defineProps({ product: String });
const data = ref(null);
const error = ref("");

async function load() {
  error.value = "";
  try {
    data.value = await api.gaps(props.product);
  } catch (e) {
    error.value = String(e);
  }
}
watch(() => props.product, load, { immediate: true });

const items = computed(() => data.value?.items ?? []);
const wide = computed(() => items.value.length > 100);
const byNumber = computed(() => [...items.value].sort((a, b) => a.number - b.number));
const longest = computed(() => items.value.slice(0, wide.value ? 30 : 10));
const maxDraws = computed(() => Math.max(1, ...items.value.map((i) => i.draws_since ?? 0)));
const ratio = (d) => (d ?? maxDraws.value) / maxDraws.value;
const pad = (n) => (wide.value ? String(n).padStart(3, "0") : n);
</script>

<template>
  <section class="card">
    <h2>Số lâu chưa về</h2>
    <p v-if="error" class="error">{{ error }}</p>
    <template v-if="data">
      <p class="small muted">
        Tính đến {{ data.as_of }}. "Kỳ chưa về" là số kỳ quay đã qua kể từ lần cuối số đó xuất hiện.
      </p>
      <div class="row2">
        <div>
          <b class="small">Lâu chưa về nhất</b>
          <table>
            <thead>
              <tr><th>Số</th><th class="num">Kỳ chưa về</th><th class="num">Ngày</th><th>Lần cuối</th></tr>
            </thead>
            <tbody>
              <tr v-for="it in longest" :key="it.number">
                <td><span class="ball">{{ pad(it.number) }}</span></td>
                <td class="num"><b>{{ it.draws_since === null ? "chưa từng" : fmtInt(it.draws_since) }}</b></td>
                <td class="num">{{ it.days_since ?? "—" }}</td>
                <td class="small muted">{{ fmtDate(it.last_date) }} · {{ it.last_id ?? "" }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-if="!wide">
          <b class="small">Toàn bộ các số (càng đậm càng lâu chưa về)</b>
          <div class="grid-nums" style="margin-top: 8px">
            <div
              v-for="it in byNumber"
              :key="it.number"
              class="cell"
              :style="{
                background: `rgba(212, 32, 42, ${0.08 + 0.72 * ratio(it.draws_since)})`,
                color: ratio(it.draws_since) > 0.55 ? '#fff' : 'inherit',
              }"
              :title="`Lần cuối: ${fmtDate(it.last_date)} (kỳ ${it.last_id ?? '—'})`"
            >
              <div class="n">{{ it.number }}</div>
              <div class="d" style="color: inherit; opacity: 0.85">{{ it.draws_since ?? "—" }} kỳ</div>
            </div>
          </div>
        </div>
      </div>
    </template>
  </section>
</template>
