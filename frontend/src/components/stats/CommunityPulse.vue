<script setup lang="ts">
import { computed, ref, watch } from "vue";

import type { CommunityTopic } from "../../api/campusStats";
import { postNativeHudMessage } from "../../composables/useHudTheme";
import { useListPages } from "../../composables/useListPages";
import { vSlidingPill } from "../../composables/useSlidingIndicator";
import FeedPager from "../ui/FeedPager.vue";
import MagpieIcon from "../ui/MagpieIcon.vue";

const props = defineProps<{
  topics: readonly CommunityTopic[];
  fetchedAt: string | null;
  partial: boolean;
  hot?: boolean;
}>();

const modes = [
  { id: "replies", label: "回复最多" },
  { id: "unanswered", label: "待回应" },
  { id: "views", label: "浏览最多" },
] as const;
const mode = ref<typeof modes[number]["id"]>("replies");
const selected = ref<string | null>(null);
const hasViews = computed(() => props.topics.some(topic => topic.viewCount !== null));
const hasLikes = computed(() => props.topics.some(topic => topic.likeCount !== null));
const availableModes = computed(() => modes.filter(item => item.id !== "views" || hasViews.value));
const updated = computed(() => props.fetchedAt && new Date(props.fetchedAt).toLocaleString("zh-CN", {
  month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Shanghai",
}));

const categories = computed(() => {
  const counts = new Map<string, number>();
  for (const { category } of props.topics) counts.set(category, (counts.get(category) ?? 0) + 1);
  return [...counts].sort((a, b) => b[1] - a[1]);
});
const peak = computed(() => categories.value[0]?.[1] ?? 1);
const ranked = computed(() => {
  const rows = props.topics.filter(topic => selected.value === null || topic.category === selected.value);
  if (mode.value === "unanswered") return rows.filter(topic => topic.replyCount === 0);
  if (mode.value === "views") {
    return rows.filter((topic): topic is CommunityTopic & { viewCount: number } => topic.viewCount !== null)
      .sort((a, b) => b.viewCount - a.viewCount);
  }
  return rows.sort((a, b) => b.replyCount - a.replyCount);
});

const { list: categoryList, page: categoryPage, start: categoryStart, size: categorySize } =
  useListPages(computed(() => categories.value.length), 30, 5);
const { list: topicList, page: topicPage, start: topicStart, size: topicSize } =
  useListPages(computed(() => ranked.value.length), 30, 5);
const shownCategories = computed(() => categories.value.slice(categoryStart.value, categoryStart.value + categorySize.value));
const shownTopics = computed(() => ranked.value.slice(topicStart.value, topicStart.value + topicSize.value));

watch(categories, groups => {
  if (!groups.some(([name]) => name === selected.value)) selected.value = null;
  if (mode.value === "views" && !hasViews.value) mode.value = "replies";
});
watch([mode, selected], () => { topicPage.value = 1; });

function openTopic(event: MouseEvent, url: string): void {
  if (postNativeHudMessage({ action: "openExternal", url })) event.preventDefault();
}
</script>

<template>
  <div class="community-pulse" data-testid="community-pulse">
    <section class="desk-panel distribution" :aria-label="hot ? 'YourTJ 热榜板块分布' : 'YourTJ 新帖板块分布'">
      <header>
        <h2>YourTJ<span>{{ hot ? " 热榜" : " 新帖" }}</span></h2>
        <span class="scope" :title="updated ? '同步于 ' + updated : undefined">
          <span v-if="partial" class="partial">部分同步 · </span><template v-else-if="!hot">最近 </template>{{ topics.length }} 条
        </span>
        <time v-if="updated" :datetime="fetchedAt ?? undefined">{{ updated }} 更新</time>
        <FeedPager v-if="categories.length > categorySize" v-model="categoryPage"
          label="社区板块" compact :size="categorySize" :total="categories.length" />
      </header>
      <div ref="categoryList" class="rows" :style="{ '--rows': categorySize }">
        <button v-for="[name, count] in shownCategories" :key="name" type="button" class="row category"
          :aria-pressed="selected === name" :title="name" :aria-label="name + '，' + count + (hot ? ' 条热帖' : ' 条新帖')"
          @click="selected = selected === name ? null : name">
          <span class="clip">{{ name }}</span>
          <span class="track"><span :style="{ transform: 'scaleX(' + count / peak + ')' }" /></span>
          <span class="count">{{ count }}</span>
        </button>
      </div>
    </section>

    <section class="desk-panel discussions" :aria-label="hot ? 'YourTJ 热榜列表' : 'YourTJ 新帖列表'">
      <header>
        <h2 v-if="selected === null">全部板块</h2>
        <button v-else type="button" class="reset" aria-label="查看全部板块" :title="selected + ' · 查看全部板块'"
          @click="selected = null">
          <span class="clip">{{ selected }}</span>
          <MagpieIcon name="close" :size="12" />
        </button>
        <span v-if="selected !== null || mode !== 'replies'" class="total">{{ ranked.length }} 条</span>
        <div v-sliding-pill="mode" class="hud-seg-track" role="group" aria-label="筛选社区话题">
          <button v-for="item in availableModes" :key="item.id" type="button" class="hud-seg-pill"
            :class="{ 'hud-seg-pill-active': mode === item.id }" :aria-pressed="mode === item.id"
            @click="mode = item.id">{{ item.label }}</button>
        </div>
        <FeedPager v-if="ranked.length > topicSize" v-model="topicPage"
          label="社区新帖" compact :size="topicSize" :total="ranked.length" />
      </header>
      <div ref="topicList" class="rows" :style="{ '--rows': topicSize }">
        <a v-for="topic in shownTopics" :key="topic.id" class="row topic" :href="topic.url" :title="topic.title"
          target="_blank" rel="noopener noreferrer" @click="openTopic($event, topic.url)">
          <span class="clip subject">{{ topic.title }}</span>
          <span class="clip board">{{ topic.category }}</span>
          <span v-if="hasLikes" class="likes">{{ topic.likeCount ?? '—' }} 赞</span>
          <span v-if="mode === 'views'" class="secondary">{{ topic.replyCount }} 回复</span>
          <span v-else-if="mode === 'replies' && hasViews" class="secondary">{{ topic.viewCount ?? '—' }} 浏览</span>
          <span v-if="mode !== 'replies' && topic.viewCount !== null" class="metric">{{ topic.viewCount }} 浏览</span>
          <span v-else class="metric">{{ topic.replyCount }} 回复</span>
        </a>
        <p v-if="!ranked.length" role="status">{{ mode === "views" ? "暂无浏览数据" : hot ? "这些热帖都已有回复" : "这些新帖都已有回复" }}</p>
      </div>
    </section>
  </div>
</template>

<style scoped>
.community-pulse {
  display: grid;
  grid-template-columns: minmax(0, 38fr) minmax(0, 62fr);
  gap: 10px;
  min-width: 0;
  min-height: 210px;
  container: pulse / inline-size;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
.desk-panel {
  display: flex;
  flex-direction: column;
  min-height: 0;
  min-width: 0;
  padding: var(--pad, 14px);
  container-type: inline-size;
}
header, .row, .reset { display: flex; align-items: center; gap: 9px; white-space: nowrap; }
header { flex: none; min-height: 26px; }
h2, .reset { font-size: 15px; letter-spacing: -.01em; font-weight: 610; }
.scope, .total, time, .topic > span:not(.subject) { font-size: 12px; color: var(--hud-dim); }
.partial { color: var(--desk-deadline); }
time { margin-left: auto; }
.distribution :deep(.pt-pager), .hud-seg-track { margin-left: auto; }
.reset { min-width: 0; gap: 5px; cursor: pointer; }
.reset:hover { color: var(--hud-ink-2); }
.rows {
  display: grid;
  grid-template-rows: repeat(var(--rows), minmax(0, 1fr));
  flex: 1;
  min-height: 0;
  margin: 6px -6px -4px;
}
.row {
  min-width: 0;
  padding-inline: 6px;
  cursor: pointer;
  border-radius: 7px;
  text-align: left;
  transition: background-color .16s var(--hud-ease-island);
  animation: hud-content-in .22s var(--hud-ease-island);
}
.row:hover, .category[aria-pressed=true] { background-color: var(--hud-pill); }
.row:focus-visible, .reset:focus-visible { outline: 2px solid var(--accent); outline-offset: -1px; }
.clip { overflow: hidden; text-overflow: ellipsis; }
.category > .clip { width: min(34%, 8em); }
.track { flex: 1; height: 6px; background: var(--desk-track); border-radius: 4px; }
.track > span {
  display: block;
  height: 100%;
  background: color-mix(in srgb, var(--tone, var(--desk-mint)) 80%, var(--surface));
  border-radius: inherit;
  transform-origin: left;
  transition: transform .3s var(--hud-ease-island);
}
.category:nth-child(4n+2) { --tone: var(--desk-blue); }
.category:nth-child(4n+3) { --tone: var(--desk-violet); }
.category:nth-child(4n+4) { --tone: var(--desk-amber); }
.count { min-width: 2.5ch; text-align: right; font-weight: 550; }
.subject { flex: 1; }
.board { width: min(19%, 8em); }
.topic > span:not(.clip) { min-width: 6em; text-align: right; }
.topic > span.metric { color: var(--hud-ink-2); font-weight: 550; }
.rows p { grid-row: 1 / -1; align-self: center; text-align: center; color: var(--hud-dim); }
@container (max-width: 620px) {
  .likes { display: none; }
}
@container (max-width: 510px) {
  .secondary { display: none; }
  .hud-seg-pill { padding-inline: 7px; }
}
@container (max-width: 420px) {
  header { gap: 6px; }
  .total, time { display: none; }
  .hud-seg-pill { padding-inline: 5px; }
}
@container (max-width: 345px) {
  .discussions header { flex-wrap: wrap; }
}
@container (max-width: 285px) {
  .distribution header { gap: 4px; }
  .distribution h2 { font-size: 14px; }
  .scope { font-size: 11px; }
  .distribution header:has(.partial) h2 span { display: none; }
}
@container pulse (max-width: 750px) {
  .desk-panel { padding-inline: 12px; }
}
@container pulse (max-width: 679px) {
  .desk-panel { grid-column: 1 / -1; min-height: 225px; }
}
@media (prefers-reduced-motion: reduce) {
  .row, .track > span { animation: none; transition: none; }
}
</style>
