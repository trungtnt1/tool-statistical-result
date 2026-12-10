<script setup>
import { fmtDate, fmtInt, fmtDateTime } from "../api";

defineProps({ status: Object, selected: String });
const emit = defineEmits(["select"]);

function freshness(p, today) {
  const days = Math.round((new Date(today) - new Date(p.last_date)) / 86400000);
  // Keno/Bingo18 draw all day so they should have today's data; the others draw every 2-3 days
  const limit = ["keno", "bingo18"].includes(p.key) ? 0 : 3;
  const text = days === 0 ? "Hôm nay" : `${days} ngày trước`;
  if (days <= limit) return { cls: "ok", text };
  if (days <= limit + 2) return { cls: "warn", text };
  return { cls: "bad", text };
}
</script>

<template>
  <section class="card">
    <h2>
      Tình trạng dữ liệu
      <span class="spacer" />
      <span class="small muted" v-if="status.last_crawl">
        Lần crawl tự động gần nhất: {{ fmtDateTime(status.last_crawl.finished_at) }}
        <span class="tag" :class="status.last_crawl.failed?.length ? 'bad' : 'ok'">
          {{ status.last_crawl.failed?.length ? `Lỗi: ${status.last_crawl.failed.join(", ")}` : "Thành công" }}
        </span>
      </span>
      <span class="small muted" v-else>Chưa có lần crawl tự động nào</span>
    </h2>
    <div style="overflow-x: auto">
      <table>
        <thead>
          <tr>
            <th>Sản phẩm</th>
            <th>Kỳ mới nhất</th>
            <th>Ngày mới nhất</th>
            <th>Độ mới</th>
            <th class="num">Số kỳ</th>
            <th>Từ ngày</th>
            <th class="num" title="ID kỳ bị thiếu trong 30 ngày gần đây">Thiếu 30 ngày</th>
            <th class="num" title="ID kỳ bị thiếu trong toàn bộ lịch sử (phần lớn do Vietlott chỉ lưu dữ liệu gần đây)">Thiếu toàn bộ</th>
            <th>File cập nhật</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="p in status.products"
            :key="p.key"
            class="clickable"
            :class="{ active: p.key === selected }"
            @click="emit('select', p.key)"
          >
            <td><b>{{ p.label }}</b></td>
            <td>{{ p.last_id }}</td>
            <td>{{ fmtDate(p.last_date) }}</td>
            <td><span class="tag" :class="freshness(p, status.today).cls">{{ freshness(p, status.today).text }}</span></td>
            <td class="num">{{ fmtInt(p.records) }}</td>
            <td>{{ fmtDate(p.first_date) }}</td>
            <td class="num"><span :class="{ tag: true, warn: p.missing_ids_30d > 0 }">{{ fmtInt(p.missing_ids_30d) }}</span></td>
            <td class="num muted">{{ fmtInt(p.missing_ids) }}</td>
            <td class="small muted">{{ fmtDateTime(p.file_updated_at) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
