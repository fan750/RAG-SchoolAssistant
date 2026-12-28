<script setup lang="ts">
import { computed, onActivated, onDeactivated, onUnmounted, ref, watch } from "vue";

import {
  createFallbackStudentBoard,
  fetchStudentBoard,
  useStudentPrefs,
  type StudentBoardRefresh,
} from "../../api/studentBoard";
import { useAuthStore } from "../../composables/useAuthStore";
import { postNativeHudMessage } from "../../composables/useHudTheme";
import { useStudentBoardRefresh } from "../../composables/useStudentBoardRefresh";
import FeedPager from "../ui/FeedPager.vue";
import { useListPages } from "../../composables/useListPages";
import HSkeleton from "../ui/HSkeleton.vue";
import MagpieIcon from "../ui/MagpieIcon.vue";

const emit = defineEmits<{ select: [tab: "guides" | "courses"] }>();
const auth = useAuthStore();
const { prefs } = useStudentPrefs();
const controller = new AbortController();
const board = ref(createFallbackStudentBoard());
const loaded = ref(false);
const offline = ref(false);
const card = computed(() => board.value.cardBalance);
const dorm = computed(() => board.value.dormBalance);
const forum = computed(() => board.value.yourtjHot);
const enabled = ref(true);
onDeactivated(() => { enabled.value = false; });
onActivated(() => { enabled.value = true; });
const { refresh, invalidate } = useStudentBoardRefresh({ board, load: loadBoard, enabled });
const { list, page, start, size, direction } = useListPages(computed(() => forum.value.items.length), 39, 5);
const posts = computed(() => forum.value.items.slice(start.value, start.value + size.value));

async function loadBoard(source?: StudentBoardRefresh): Promise<void> {
  const { demoMode, dormCampus, dormBuilding, dormFloor, dormRoom } = prefs.value;
  const result = await fetchStudentBoard({
    demo: demoMode, dormCampus, dormBuilding, dormFloor, dormRoom,
    ...(source ? { refresh: source } : {}),
  }, { signal: controller.signal });
  if (result.ok) {
    board.value = result.value;
    auth.setTimetableWeek(result.value.weekTimetable);
  }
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
  <aside class="campus-side" aria-label="校园生活与社区">
    <div class="pt-panel community" id="community" data-testid="portal-community">
      <header class="pt-head">
        <h2>YourTJ 热门</h2>
        <a :href="forum.officialUrl" class="pt-muted ml-auto inline-flex items-center gap-1 hover:text-foreground"
          target="_blank" rel="noopener noreferrer" @click="openExternal($event,forum.officialUrl)">
          学生社区 <MagpieIcon name="open" :size="11" />
        </a>
      </header>
      <div ref="list" class="feed-window">
        <HSkeleton v-if="!loaded || (forum.status === 'syncing' && !posts.length)" :lines="size"/>
        <Transition v-else-if="posts.length" :name="direction">
          <ol class="feed-rows" :key="page" :style="{'--rows':size}">
            <li v-for="(post,i) in posts" :key="post.id">
              <a :href="post.url" class="feed-item" target="_blank" rel="noopener noreferrer"
                :title="post.title" @click="openExternal($event,post.url)">
                <span class="rank">{{ String(start + i + 1).padStart(2, "0") }}</span>
                <span class="min-w-0 flex-1 truncate">{{ post.title }}</span>
                <span class="reply-count">{{ post.replyCount }} 评</span>
              </a>
            </li>
          </ol>
        </Transition>
        <div v-else class="pt-empty">
          {{ forum.status === 'ok' ? '暂无热帖' : '热帖暂不可用' }}
          <button type="button" class="pt-action" @click="refresh('yourtj')">重试</button>
        </div>
      </div>
      <FeedPager v-model="page" label="YourTJ 热门" :size="size" :total="forum.items.length">
        <button class="pt-action" type="button" @click="emit('select','courses')">查评课</button>
        <button class="pt-action ml-1" type="button" @click="emit('select','guides')">校园百科</button>
      </FeedPager>
    </div>
    <div class="portal-balances" data-testid="portal-balances">
      <span v-if="!loaded" class="pt-muted">余额同步中</span>
      <template v-else>
        <span v-if="board.isDemoData" class="pt-muted">演示数据</span>
        <span v-if="offline" class="pt-muted">未能更新校园数据</span>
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

      </template>
    </div>
  </aside>
</template>

<style scoped>
.campus-side {display:contents}
.community {grid-area:hot}
.rank,.reply-count {font-variant-numeric:tabular-nums;font-size:11.5px;color:var(--muted);flex:none}
.rank {font-weight:600;letter-spacing:.03em}
.portal-balances {display:flex;align-items:center;justify-content:space-between;gap:8px;padding:0 6px;min-height:28px;grid-area: balances}
@container portal (max-width:679px) {
  .portal-balances {flex-wrap:wrap;padding:4px 6px}
}
</style>
