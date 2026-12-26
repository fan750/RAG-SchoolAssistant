<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from "vue";

import {
  createFallbackStudentBoard,
  fetchStudentBoard,
  useStudentPrefs,
  type StudentBoardRefresh,
} from "../../api/studentBoard";
import { useAuthStore } from "../../composables/useAuthStore";
import { postNativeHudMessage } from "../../composables/useHudTheme";
import { useStudentBoardRefresh } from "../../composables/useStudentBoardRefresh";
import HCard from "../ui/HCard.vue";
import HSkeleton from "../ui/HSkeleton.vue";
import MagpieIcon from "../ui/MagpieIcon.vue";

const emit = defineEmits<{ select: [tab: "guides" | "library" | "life"] }>();
const auth = useAuthStore();
const { prefs } = useStudentPrefs();
const controller = new AbortController();
const board = ref(createFallbackStudentBoard());
const loaded = ref(false);
const offline = ref(false);
const card = computed(() => board.value.cardBalance);
const dorm = computed(() => board.value.dormBalance);
const forum = computed(() => board.value.yourtjHot);
const { refresh, invalidate } = useStudentBoardRefresh({ board, load: loadBoard });

async function loadBoard(source?: StudentBoardRefresh): Promise<void> {
  const { demoMode, dormCampus, dormBuilding, dormFloor, dormRoom } = prefs.value;
  const result = await fetchStudentBoard({
    demo: demoMode, dormCampus, dormBuilding, dormFloor, dormRoom,
    ...(source ? { refresh: source } : {}),
  }, { signal: controller.signal });
  if (result.ok) board.value = result.value;
  offline.value = !result.ok;
  loaded.value = true;
}

watch(
  () => [auth.authVersion.value, prefs.value.demoMode, prefs.value.dormCampus,
    prefs.value.dormBuilding, prefs.value.dormFloor, prefs.value.dormRoom],
  () => { void invalidate(); },
);

onUnmounted(() => controller.abort());

function openExternal(event: MouseEvent, url: string): void {
  if (postNativeHudMessage({ action: "openExternal", url })) event.preventDefault();
}
</script>

<template>
  <aside class="min-w-0 space-y-3" aria-label="校园生活与社区">
    <HCard data-testid="portal-balances">
      <div v-if="!loaded" class="py-2"><HSkeleton :lines="2" /></div>
      <div v-else class="space-y-3.5">
        <p v-if="board.isDemoData" class="text-xs text-muted">演示数据</p>
        <p v-if="offline" class="text-xs text-warning-soft-foreground">未能更新校园数据</p>
        <div class="flex items-center justify-between gap-2">
          <a
            :href="card.officialUrl"
            class="inline-flex items-center gap-1 text-[13px] font-medium hover:text-accent-soft-foreground"
            target="_blank" rel="noopener noreferrer"
            @click="openExternal($event, card.officialUrl)"
          >
            一卡通 <MagpieIcon name="open" :size="11" class="text-muted" />
          </a>
          <button
            v-if="card.status === 'login_required' && !offline"
            class="cursor-pointer text-xs text-accent-soft-foreground hover:underline"
            type="button" @click="auth.loginOrManage()"
          >登录查看</button>
          <div v-else class="flex items-center gap-1.5">
            <span v-if="card.balanceText !== '--'" class="hud-tabular text-base font-semibold" data-testid="portal-card-value">
              {{ card.balanceText }}
            </span>
            <span v-else class="text-xs text-muted">{{ card.status === 'syncing' ? '同步中' : '余额暂不可用' }}</span>
            <button
              class="inline-flex h-6 w-6 cursor-pointer items-center justify-center rounded-full text-muted hover:bg-default hover:text-foreground"
              type="button" aria-label="刷新一卡通" :disabled="board.sources?.card?.refreshing"
              @click="refresh('card')"
            >
              <MagpieIcon name="sync" :size="12" :class="{ 'animate-spin': board.sources?.card?.refreshing }" />
            </button>
          </div>
        </div>
        <div class="flex flex-wrap items-center justify-between gap-2">
          <RouterLink
            to="/settings#settings-dorm-heading" aria-label="设置宿舍水电"
            class="inline-flex items-center gap-1 text-[13px] font-medium hover:text-accent-soft-foreground"
          >
            宿舍水电 <MagpieIcon name="chev-right" :size="12" class="text-muted" />
          </RouterLink>
          <RouterLink
            v-if="dorm.status === 'unconfigured' && !offline"
            to="/settings#settings-dorm-heading" class="text-xs text-accent-soft-foreground hover:underline"
          >绑定寝室</RouterLink>
          <div v-else class="flex items-center gap-1.5">
            <div v-if="dorm.status === 'ok' || dorm.status === 'partial'" class="hud-tabular flex flex-wrap gap-x-2 text-[13px] font-semibold">
              <span>{{ dorm.electricityText === '--' ? '电 —' : dorm.electricityText }}</span>
              <span>{{ dorm.waterText === '--' ? '水 —' : dorm.waterText }}</span>
            </div>
            <span v-else class="text-xs text-muted" :title="dorm.notice ?? ''">
              {{ dorm.status === 'syncing' ? '同步中' : '水电暂不可用' }}
            </span>
            <button
              class="inline-flex h-6 w-6 cursor-pointer items-center justify-center rounded-full text-muted hover:bg-default hover:text-foreground"
              type="button" aria-label="刷新宿舍水电" :disabled="board.sources?.dorm?.refreshing"
              @click="refresh('dorm')"
            >
              <MagpieIcon name="sync" :size="12" :class="{ 'animate-spin': board.sources?.dorm?.refreshing }" />
            </button>
          </div>
        </div>
      </div>
    </HCard>
    <HCard id="community" data-testid="portal-community">
      <template #header>
        <div class="flex items-center justify-between gap-2">
          <h2 class="text-[14px] font-semibold">YourTJ 热门</h2>
          <a
            :href="forum.officialUrl" target="_blank" rel="noopener noreferrer"
            class="inline-flex items-center gap-1 text-xs text-muted hover:text-foreground"
            @click="openExternal($event, forum.officialUrl)"
          >
            学生社区 <MagpieIcon name="open" :size="11" />
          </a>
        </div>
      </template>
      <HSkeleton v-if="!loaded || (forum.status === 'syncing' && !forum.items.length)" :lines="4" />
      <TransitionGroup v-else-if="forum.items.length" tag="ol" name="hud-list" class="relative -mx-1.5">
        <li v-for="post in forum.items.slice(0, 5)" :key="post.id">
          <a
            :href="post.url" target="_blank" rel="noopener noreferrer"
            class="flex items-baseline justify-between gap-3 rounded-lg px-1.5 py-2 hover:bg-surface-secondary"
            @click="openExternal($event, post.url)"
          >
            <span class="line-clamp-2 text-[13px] leading-5">{{ post.title }}</span>
            <span class="hud-tabular shrink-0 text-[11px] text-muted">{{ post.replyCount }} 评</span>
          </a>
        </li>
      </TransitionGroup>
      <div v-else class="flex items-center justify-between gap-2 py-2 text-xs text-muted">
        {{ forum.status === "ok" ? "暂无热帖" : "热帖暂不可用" }}
        <button type="button" class="cursor-pointer text-accent-soft-foreground hover:underline" @click="refresh('yourtj')">刷新</button>
      </div>
      <button
        type="button" class="mt-2 inline-flex cursor-pointer items-center gap-1 text-xs font-medium text-accent-soft-foreground hover:underline"
        @click="emit('select', 'guides')"
      >
        查评课与校园百科 <MagpieIcon name="chev-right" :size="12" />
      </button>
    </HCard>
    <nav aria-label="常用服务" class="flex flex-wrap items-center gap-x-5 gap-y-1 px-2 text-xs text-muted">
      <button type="button" class="cursor-pointer py-1.5 hover:text-foreground" @click="emit('select', 'library')">图书馆余座</button>
      <button type="button" class="cursor-pointer py-1.5 hover:text-foreground" @click="emit('select', 'life')">空教室与班车</button>
    </nav>
  </aside>
</template>
