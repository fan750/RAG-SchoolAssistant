<script setup lang="ts">
import { computed, ref, shallowRef, watch } from "vue";

import type { CommunityWindow } from "../../api/campusStats";
import { digestTopics, summarizeTopics, type DigestTopic } from "../../api/communityDigest";
import { postNativeHudMessage } from "../../composables/useHudTheme";
import { useListPages } from "../../composables/useListPages";
import { vSlidingPill } from "../../composables/useSlidingIndicator";
import FeedPager from "../ui/FeedPager.vue";
import MagpieIcon from "../ui/MagpieIcon.vue";

const props = defineProps<{
  windows: readonly CommunityWindow[];
  fetchedAt: string;
  stale: boolean;
}>();

const periods = [7, 30];
const days = ref(7);
const picked = ref<string>();
const period = computed(() => props.windows.find(item => item.days === days.value) ?? props.windows[0]!);
const selected = computed(() => period.value.themes.find(theme => theme.name === picked.value));
const topics = computed(() => digestTopics(period.value));
const digest = shallowRef<{
  status: "正在提取要点" | "本地归纳" | "AI 摘录";
  topics: DigestTopic[];
}>();
const peak = computed(() => period.value.themes[0]?.count ?? 1);
const comparable = computed(() => !period.value.partial && period.value.previousTotal !== null);
const rising = computed(() => {
  const { previousTotal, total } = period.value;
  if (period.value.partial || previousTotal === null) return [];
  return period.value.themes.flatMap(theme => {
    const before = theme.previousCount;
    if (before === null || theme.count <= before) return [];
    // A busier forum alone can push a topic's raw count up.
    if (previousTotal > 0 && theme.count * previousTotal <= before * total) return [];
    return [{ ...theme, before, increase: theme.count - before }];
  }).sort((a, b) => b.increase - a.increase || b.count - a.count);
});
const empty = computed(() => period.value.partial ? "本期数据不全，暂不比较" :
  !comparable.value ? "上期数据不全，暂不比较" : "暂无升温话题");

const updated = computed(() => new Date(props.fetchedAt).toLocaleString("zh-CN", {
  month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Shanghai",
}));
const previousEnd = computed(() => new Date(Date.parse(period.value.startDate) - 86_400_000).toISOString().slice(0, 10));
const scope = computed(() => {
  const p = period.value;
  const prior = comparable.value ? p.previousStartDate + " 至 " + previousEnd.value + " 共 " + p.previousTotal + " 帖，" : "";
  return prior + p.startDate + " 至 " + p.endDate + " 共 " + p.total +
    " 帖。按标题归类，同一帖子可涉及多个话题。升温要求新帖数和占比都上升，按新增帖数排序。";
});

const { list: hotList, page: hotPage, start: hotStart, size: hotSize } =
  useListPages(computed(() => period.value.themes.length), 30, 5);
const { list: trendList, page: trendPage, start: trendStart, size: trendSize } =
  useListPages(computed(() => rising.value.length), 30, 5);
const { list: postList, page: postPage, start: postStart, size: postSize } =
  useListPages(computed(() => selected.value?.examples.length ?? 0), 30, 5);
const visibleHot = computed(() => period.value.themes.slice(hotStart.value, hotStart.value + hotSize.value));
const visibleTrends = computed(() => rising.value.slice(trendStart.value, trendStart.value + trendSize.value));
const visiblePosts = computed(() => selected.value?.examples.slice(postStart.value, postStart.value + postSize.value));

watch([() => period.value.days, () => props.fetchedAt, picked], () => {
  digest.value = undefined;
});
watch(() => period.value.days, () => {
  picked.value = undefined;
  hotPage.value = trendPage.value = 1;
});
watch(() => selected.value?.name, name => {
  if (!name) picked.value = undefined;
  postPage.value = 1;
});

async function summarize() {
  const sample = topics.value;
  digest.value = { status: "正在提取要点", topics: sample };
  const request = digest.value;
  const result = await summarizeTopics(sample).catch(() => null);
  if (digest.value !== request) return;
  const summaries = result?.ok ? result.value.summaries : [];
  digest.value = summaries.length === sample.length
    ? { status: "AI 摘录", topics: sample.map((topic, i) => ({ ...topic, summary: summaries[i] ?? topic.summary })) }
    : { status: "本地归纳", topics: sample };
}

function range(from: string, to: string) {
  return from.slice(5).replace("-", "/") + "–" + to.slice(5).replace("-", "/");
}

function openTopic(event: MouseEvent, url: string): void {
  if (postNativeHudMessage({ action: "openExternal", url })) event.preventDefault();
}
</script>

<template>
  <div class="community-pulse" data-testid="community-pulse" @keydown.esc="picked = undefined; digest = undefined">
    <section class="desk-panel distribution" aria-label="YourTJ 热议话题">
      <header>
        <h2 :title="scope">YourTJ<span> 热议</span></h2>
        <time :class="{ stale }" :datetime="fetchedAt" :title="updated + ' 更新'">
          {{ stale ? "上次同步" : updated + " 更新" }}
        </time>
        <div v-sliding-pill="period.days" role="group" aria-label="社区统计时段" class="hud-seg-track">
          <button v-for="duration in periods" :key="duration" type="button" class="hud-seg-pill"
            :class="{ 'hud-seg-pill-active': duration === period.days }" :aria-pressed="duration === period.days"
            :disabled="!windows.some(item => item.days === duration)"
            :title="windows.some(item => item.days === duration) ? undefined : '这一时段未能核实，刷新后重试'"
            :data-days="duration" @click="days = duration">近 {{ duration }} 天</button>
        </div>
        <FeedPager v-if="period.themes.length > hotSize" v-model="hotPage"
          label="热议话题" compact :size="hotSize" :total="period.themes.length" />
      </header>
      <div ref="hotList" class="rows" :style="{ '--rows': hotSize }">
        <button v-for="theme in visibleHot" :key="theme.name" type="button" class="row category"
          :data-theme-name="theme.name" :aria-pressed="selected?.name === theme.name"
          :title="theme.name" :aria-label="theme.name + '，' + theme.count + ' 帖'"
          @click="picked = selected === theme ? undefined : theme.name">
          <span class="clip">{{ theme.name }}</span>
          <span class="track"><span :style="{ transform: 'scaleX(' + theme.count / peak + ')' }" /></span>
          <span class="count">{{ theme.count }}</span>
        </button>
        <p v-if="!period.themes.length" role="status">暂无热议话题</p>
      </div>
    </section>

    <section v-if="selected" class="desk-panel discussions" data-testid="topic-examples" :aria-label="selected.name + '相关帖子'">
      <header>
        <button type="button" class="reset" aria-label="返回升温话题" :title="selected.name + ' · 返回升温话题'"
          @click="picked = undefined">
          <MagpieIcon name="chev-left" :size="13" />
          <span class="clip">{{ selected.name }}</span>
        </button>
        <span class="scope" :title="scope">{{ range(period.startDate, period.endDate) }} · {{ selected.count }} 帖</span>
        <FeedPager v-if="selected.examples.length > postSize" v-model="postPage"
          label="相关帖子" compact :size="postSize" :total="selected.examples.length" />
      </header>
      <div ref="postList" class="rows" :style="{ '--rows': postSize }">
        <a v-for="post in visiblePosts" :key="post.url" class="row topic" :href="post.url" :title="post.title"
          target="_blank" rel="noopener noreferrer" @click="openTopic($event, post.url)">
          <span class="clip subject">{{ post.title }}</span>
          <span class="clip board">{{ post.category }}</span>
          <MagpieIcon name="open" :size="12" />
        </a>
      </div>
    </section>

    <section v-else-if="digest" class="desk-panel discussions" aria-label="热议总结">
      <header>
        <button type="button" class="reset" aria-label="返回升温话题" @click="digest = undefined">
          <MagpieIcon name="chev-left" :size="13" />热议总结
        </button>
        <span class="scope">{{ range(period.startDate, period.endDate) }}{{ period.partial ? " · 数据不全" : "" }}</span>
        <span class="scope" role="status">公开帖标题 · {{ digest.status }}</span>
      </header>
      <div class="digest">
        <article v-for="topic in digest.topics" :key="topic.name">
          <p><strong>{{ topic.name }}</strong><span class="scope">{{ topic.count }} 帖</span>{{ topic.summary }}</p>
          <div class="sources">
            <a v-for="post in topic.posts" :key="post.url" class="clip" :href="post.url" :title="post.title"
              target="_blank" rel="noopener noreferrer" @click="openTopic($event, post.url)">
              <MagpieIcon name="open" :size="11" /> {{ post.title }}
            </a>
          </div>
        </article>
      </div>
    </section>

    <section v-else class="desk-panel discussions" aria-label="升温话题">
      <header>
        <h2 :title="scope">升温话题</h2>
        <span class="scope" :title="scope" :aria-label="scope">
          <template v-if="comparable">
            {{ range(period.previousStartDate, previousEnd) }} <span class="prior">{{ period.previousTotal }} 帖 </span>→
          </template>
          {{ range(period.startDate, period.endDate) }} {{ period.total }} 帖
        </span>
        <button v-if="topics.length" type="button" class="summarize" title="从本期 YourTJ 公开帖标题提取要点"
          @click="summarize"><MagpieIcon name="bolt" :size="12" />总结热议</button>
        <FeedPager v-if="rising.length > trendSize" v-model="trendPage"
          label="升温话题" compact :size="trendSize" :total="rising.length" />
      </header>
      <div ref="trendList" class="rows" :style="{ '--rows': trendSize }">
        <button v-for="theme in visibleTrends" :key="theme.name" type="button" class="row trend"
          :data-rising-name="theme.name" :title="theme.examples[0]?.title"
          :aria-label="theme.name + '，上期 ' + theme.before + ' 帖，本期 ' + theme.count + ' 帖，增加 ' + theme.increase + ' 帖'"
          @click="picked = theme.name">
          <span class="clip name">{{ theme.name }}</span>
          <span class="clip subject">{{ theme.examples[0]?.title }}</span>
          <span class="before">{{ theme.before }}</span>
          <span>→</span>
          <span class="after">{{ theme.count }} 帖</span>
          <span class="increase">+{{ theme.increase }}</span>
        </button>
        <p v-if="!rising.length" role="status">{{ empty }}</p>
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
.scope, time, .trend > span:not(.name), .board { font-size: 12px; color: var(--hud-dim); }
.stale { color: var(--desk-deadline); }
.hud-seg-pill:disabled { opacity: .48; cursor: default; }
.discussions :deep(.pt-pager), .hud-seg-track, .summarize, [role=status].scope { margin-left: auto; }
.discussions header { flex-wrap: wrap; }
.summarize {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 8px;
  font-size: 12px;
  color: var(--hud-ink-2);
  border-radius: 7px;
  background: var(--hud-pill);
  cursor: pointer;
}
.summarize:hover { background: var(--hud-pill-hover); }
.discussions :deep(.summarize + .pt-pager) { margin-left: 0; }
.digest { margin-top: 6px; overflow: auto; line-height: 1.65; }
.digest article + article { margin-top: 6px; }
.digest strong, .digest .scope { margin-right: 8px; }
.sources { display: flex; gap: 12px; color: var(--hud-dim); font-size: 12px; }
.sources a { white-space: nowrap; min-width: 0; }
.sources svg { display: inline; vertical-align: -1px; }
.sources a:hover { color: var(--foreground); text-decoration: underline; }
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
.category > .clip { width: min(40%, 8em); }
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
.board { width: min(22%, 8em); text-align: right; }
.topic :deep(svg) { color: var(--hud-dim); }
.name { width: min(27%, 8em); }
.before, .after, .increase { text-align: right; }
.before { min-width: 3ch; }
.after { min-width: 5.5ch; }
.trend > span.increase { min-width: 4ch; color: var(--desk-mint); font-weight: 550; }
.rows p { grid-row: 1 / -1; align-self: center; text-align: center; color: var(--hud-dim); }
@container (max-width: 440px) {
  time:not(.stale) { display: none; }
  header, .trend { gap: 6px; }
  .hud-seg-pill { padding-inline: 6px; }
}
@container (max-width: 405px) {
  .scope .prior { display: none; }
}
@container (max-width: 372px) {
  .distribution header:has(.stale) { flex-wrap: wrap; }
}
@container (max-width: 317px) {
  .distribution h2 span { display: none; }
  .distribution header { gap: 4px; }
  .hud-seg-pill { padding-inline: 4px; }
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
