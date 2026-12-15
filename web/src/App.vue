<script setup>
import { computed, onMounted, ref } from "vue";
import { api } from "./api";
import StatusPanel from "./components/StatusPanel.vue";
import ResultsPanel from "./components/ResultsPanel.vue";
import FrequencyPanel from "./components/FrequencyPanel.vue";
import GapsPanel from "./components/GapsPanel.vue";
import SuggestPanel from "./components/SuggestPanel.vue";
import HistoryPanel from "./components/HistoryPanel.vue";
import AuthBox from "./components/AuthBox.vue";

const status = ref(null);
const error = ref("");
const dataVersion = ref(0);
const authBox = ref(null);
const selected = ref(new URLSearchParams(location.search).get("p") || "power_655");

async function loadStatus() {
  error.value = "";
  try {
    status.value = await api.status();
    if (!status.value.products.some((p) => p.key === selected.value)) selected.value = status.value.products[0].key;
  } catch (e) {
    error.value = `Không gọi được API (${e}). Kiểm tra server đã chạy chưa: python -m uv run vietlott-api`;
  }
}
function select(key) {
  selected.value = key;
  history.replaceState(null, "", `?p=${key}`);
}
const product = computed(() => status.value?.products.find((p) => p.key === selected.value));
onMounted(loadStatus);

async function onRefreshed() {
  await loadStatus();
  dataVersion.value += 1;
}
</script>

<template>
  <header class="top">
    <h1>Báo cáo Vietlott</h1>
    <span class="sub" v-if="status">Hôm nay {{ status.today }}</span>
    <span style="flex: 1" />
    <nav class="tabs" v-if="status">
      <button v-for="p in status.products" :key="p.key" :class="{ on: p.key === selected }" @click="select(p.key)">
        {{ p.label }}
      </button>
    </nav>
    <a href="/api/docs" target="_blank" class="small">API docs</a>
    <AuthBox ref="authBox" />
  </header>
  <main>
    <p v-if="error" class="card error">{{ error }}</p>
    <template v-if="status && product">
      <StatusPanel :status="status" :selected="selected" @select="select" />
      <ResultsPanel
        :product="selected"
        :can-refresh="status.can_refresh"
        :refresh-note="status.refresh_note"
        :updated-at="product.file_updated_at"
        :version="dataVersion"
        @refreshed="onRefreshed"
        @login="authBox?.show()"
      />
      <FrequencyPanel :key="`f-${dataVersion}`" :product="selected" />
      <GapsPanel :key="`g-${dataVersion}`" :product="selected" />
      <template v-if="selected !== 'bingo18'">
        <SuggestPanel :product="selected" :meta="product" />
        <HistoryPanel :product="selected" :products="status.products" :version="dataVersion" @login="authBox?.show()" />
      </template>
    </template>
  </main>
</template>
