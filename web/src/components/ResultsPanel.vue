<script setup>
import { ref, watch } from "vue";
import { api, fmtInt } from "../api";
import DrawResult from "./DrawResult.vue";

const props = defineProps({ product: String });
const PAGE = 15;
const data = ref(null);
const error = ref("");
const offset = ref(0);
const dateFrom = ref("");
const dateTo = ref("");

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
    load();
  },
  { immediate: true },
);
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
</script>

<template>
  <section class="card">
    <h2>
      Kết quả các kỳ gần đây
      <span class="spacer" />
      <span class="filters">
        Từ <input type="date" v-model="dateFrom" />
        đến <input type="date" v-model="dateTo" />
        <button @click="apply">Lọc</button>
        <button @click="reset">Xoá lọc</button>
      </span>
    </h2>
    <p v-if="error" class="error">{{ error }}</p>
    <template v-if="data">
      <table>
        <thead>
          <tr><th style="width: 110px">Ngày</th><th style="width: 110px">Kỳ</th><th>Kết quả</th></tr>
        </thead>
        <tbody>
          <tr v-for="r in data.items" :key="r.id">
            <td>{{ r.date }}</td>
            <td>{{ r.id }}</td>
            <td><DrawResult :product="product" :row="r" /></td>
          </tr>
          <tr v-if="!data.items.length"><td colspan="3" class="muted">Không có kỳ nào trong khoảng này.</td></tr>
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
