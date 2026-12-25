<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";

import { fetchPublicEntries } from "../api/client";
import type { PublicEntryView } from "../types/domain";

const entries = ref<readonly PublicEntryView[]>([]);
const errorMessage = ref<string | null>(null);
const controller = new AbortController();

onMounted(async () => {
  try {
    const result = await fetchPublicEntries({ signal: controller.signal });
    if (result.ok) {
      entries.value = result.value;
    } else {
      errorMessage.value = result.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      errorMessage.value = "暂未连接后端服务";
    }
  }
});

onUnmounted(() => {
  controller.abort();
});
</script>

<template>
  <section class="panel">
    <h1>校园公开信息浏览</h1>
    <p v-if="errorMessage" class="muted">{{ errorMessage }}</p>
    <p v-else-if="entries.length === 0" class="muted">当前暂无已发布的公开公告。</p>
    <ul v-else class="entry-list">
      <li v-for="item in entries" :key="item.entryId" class="entry-card">
        <h2>{{ item.title }}</h2>
        <p v-if="item.confirmedTime">时间：{{ item.confirmedTime }}</p>
        <p v-if="item.kind === 'published' && item.confirmedLocation">
          地点：{{ item.confirmedLocation }}
        </p>
        <p v-else-if="item.kind === 'pending_change'" class="notice">
          {{ item.pendingNotice }}
        </p>
        <a :href="item.sourceUrl" target="_blank" rel="noopener noreferrer">查看原公告</a>
      </li>
    </ul>
  </section>
</template>
