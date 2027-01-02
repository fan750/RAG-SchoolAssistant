<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, watch } from "vue";
import {
  fetchJwNoticeDetail, fetchJwNotices, fetchLatestCampusNotices, searchCampusNotices,
} from "../../api/campus";
import { fetchPublicEntriesPage } from "../../api/client";
import { useAuthStore } from "../../composables/useAuthStore";
import { postNativeHudMessage } from "../../composables/useHudTheme";
import {
  type CampusNoticeItem, type JwNoticeDetail, type JwNoticeItem, type PublicEntryView,
  type SceneCode, SCENE_CODES, SCENE_LABELS,
} from "../../types/domain";
import { isSafeExternalUrl } from "../../utils/campusFormat";
import MagpieIcon from "../ui/MagpieIcon.vue";
import HSkeleton from "../ui/HSkeleton.vue";
import CampusSidebar from "./CampusSidebar.vue";
import NoticeDigest from "./NoticeDigest.vue";
import FeedPager from "../ui/FeedPager.vue";
import { useListPages } from "../../composables/useListPages";

const emit = defineEmits<{ select: [tab: string] }>();
const auth = useAuthStore();
const terminate = new AbortController();
const { signal } = terminate;
const schoolItems = ref<readonly JwNoticeItem[]>([]);
const schoolBusy = ref(false);
const schoolError = ref("");
const search = ref("");
const selected = ref<JwNoticeItem | null>(null);
const detailBusy = ref(false);
const detailError = ref("");
const details = new Map<string, JwNoticeDetail>();
const detail = ref<JwNoticeDetail>();
const sourceUrl = computed(() => detail.value?.url ?? selected.value?.url);
const unlinkedFiles = computed(() => {
  const item = detail.value;
  return item?.attachments.filter(file => !item.links.some(link => link.title === file));
});
const closeButton = ref<HTMLButtonElement>();
const results = computed(() => {
  const keyword = search.value.trim().toLowerCase();
  return schoolItems.value.filter(item => item.title.toLowerCase().includes(keyword));
});
const { list: schoolList, page: schoolPage, start: schoolStart, size: schoolSize, direction: schoolDirection } =
  useListPages(computed(() => results.value.length), 39, 5);
const schoolRows = computed(() => results.value.slice(schoolStart.value, schoolStart.value + schoolSize.value));

const entries = ref<readonly PublicEntryView[]>([]);
const entryCount = ref(0);
const entriesBusy = ref(false);
const entriesError = ref("");
const scene = ref<SceneCode | "all">("all");
const { list: publicList, page: publicPage, size: publicSize, direction: publicDirection } =
  useListPages(entryCount, 58, 4);

const departments = [
  ["all", "全部部门"], ["undergraduate", "本科生院"], ["graduate", "研究生院"],
  ["jiading", "嘉定"], ["library", "图书馆"], ["sports", "体育部"],
] as const;
const department = ref("all");
const query = ref("");
const appliedQuery = ref("");
const notices = ref<readonly CampusNoticeItem[]>([]);
const deptBusy = ref(false);
const deptError = ref("");
const deptMore = ref(false);
let batch = 0;
let deptRequest: AbortController | undefined;
const { list: deptList, page: deptPage, start: deptStart, size: deptSize, direction: deptDirection } =
  useListPages(computed(() => notices.value.length), 46, 4);
const deptRows = computed(() => notices.value.slice(deptStart.value, deptStart.value + deptSize.value));

// Department feeds have different batch sizes. Top up a short page as users
// enter it, so advancing from there does not silently skip newly added rows.
watch([deptPage, deptSize, () => notices.value.length], () => {
  if (deptMore.value && !deptBusy.value && deptRows.value.length < deptSize.value) {
    void loadDepartment(true, true);
  }
});

function external(event: MouseEvent, url: string): void {
  if (postNativeHudMessage({ action: "openExternal", url })) event.preventDefault();
}

async function loadJw(): Promise<void> {
  if (!auth.isAuthenticated.value) return;
  schoolBusy.value = true;
  schoolError.value = "";
  try {
    const res = await fetchJwNotices(undefined, { signal });
    if (res.ok && res.value.data && ["ok", "partial"].includes(res.value.status)) {
      schoolItems.value = res.value.data;
      details.clear();
    } else {
      schoolError.value = res.ok && res.value.status === "login_required" ? "请重新连接教务" : "教务公告暂不可用";
    }
  } catch {
    schoolError.value = "未能更新公告";
  } finally {
    schoolBusy.value = false;
  }
}

function openNotice(item: JwNoticeItem): void {
  selected.value = item;
  void nextTick(() => closeButton.value?.focus({preventScroll:true}));
  void readNotice(item);
}

async function readNotice(item: JwNoticeItem): Promise<void> {
  detailError.value = "";
  detail.value = details.get(item.id);
  if (detail.value) return;
  detailBusy.value = true;
  try {
    const res = await fetchJwNoticeDetail(item.id, { signal });
    if (selected.value?.id !== item.id) return;
    if (res.ok && res.value.data) {
      detail.value = res.value.data;
      details.set(item.id, res.value.data);
    } else detailError.value = "教务系统暂时没有返回正文";
  } catch {
    if (selected.value?.id === item.id) detailError.value = "未能读取公告";
  } finally {
    if (selected.value?.id === item.id) detailBusy.value = false;
  }
}

function closeNotice(): void {
  const id = selected.value?.id;
  const row = results.value.findIndex(item => item.id === id);
  if (row >= 0) schoolPage.value = Math.floor(row / schoolSize.value) + 1;
  selected.value = null;
  detailBusy.value = false;
  void nextTick(() => {
    const buttons = schoolList.value?.querySelectorAll<HTMLButtonElement>(".school-item");
    Array.from(buttons ?? []).find(button => button.dataset.id === id)?.focus({ preventScroll: true });
  });
}

watch(search, () => { schoolPage.value = 1; });
watch(scene, () => { publicPage.value = 1; });
const retry = ref(0);
watch([scene, publicPage, publicSize, retry], async ([filter, page, pageSize], _, onCleanup) => {
  const task = new AbortController();
  onCleanup(() => task.abort());
  entriesBusy.value = true;
  entriesError.value = "";
  try {
    const res = await fetchPublicEntriesPage({
      page, pageSize, scene: filter === "all" ? undefined : filter, signal: task.signal,
    });
    if (task.signal.aborted) return;
    if (res.ok) {
      entries.value = res.value.items;
      entryCount.value = res.value.total;
    } else entriesError.value = "讲座和公告暂不可用";
  } catch {
    if (!task.signal.aborted) entriesError.value = "未能读取校内公告";
  } finally {
    if (!task.signal.aborted) entriesBusy.value = false;
  }
}, { immediate: true });

async function loadDepartment(append = false, fill = false): Promise<void> {
  deptRequest?.abort();
  const request = new AbortController();
  deptRequest = request;
  deptBusy.value = true;
  deptError.value = "";
  if (!append) {
    appliedQuery.value = query.value.trim();
    deptPage.value = 1;
    notices.value = [];
    deptMore.value = false;
    batch = 0;
  }
  const next = batch + 1;
  try {
    const options = {signal:request.signal};
    const res = appliedQuery.value
      ? await searchCampusNotices(appliedQuery.value, options, next, department.value)
      : await fetchLatestCampusNotices(department.value, options, next);
    if (request.signal.aborted) return;
    if (!res.ok || !res.value.data || !["ok", "partial"].includes(res.value.status)) {
      deptError.value = "未能更新部门通知";
      return;
    }
    const seen = new Set(notices.value.map(n => n.url || n.title));
    const added = res.value.data.filter(n => {
      const key = n.url || n.title;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
    const previous = notices.value.length;
    notices.value = [...notices.value, ...added];
    batch = next;
    deptMore.value = res.value.hasNext ?? added.length > 0;
    if (append && !fill && added.length) deptPage.value = Math.floor(previous / deptSize.value) + 1;
    if (!added.length && deptMore.value) deptError.value = "本批没有新通知";
    else if (res.value.status === "partial") deptError.value = "部分来源未更新";
  } catch {
    if (!request.signal.aborted) deptError.value = "未能读取部门通知";
  } finally {
    if (!request.signal.aborted) deptBusy.value = false;
  }
}

void loadJw();
void loadDepartment();
onUnmounted(() => { terminate.abort(); deptRequest?.abort(); });
</script>

<template>
  <div class="notices-grid">
    <section class="pt-panel school" data-testid="jw-notices-card" :inert="!!selected">
      <header class="pt-head">
        <h2>1系统教务公告</h2>
        <label v-if="auth.isAuthenticated.value" class="feed-search">
          <MagpieIcon name="search" :size="13" />
          <input v-model="search" type="search" aria-label="搜索1系统教务公告" data-testid="jw-notices-search-input" placeholder="搜索公告" />
        </label>
        <button v-if="auth.isAuthenticated.value" type="button" class="pt-tool" aria-label="刷新公告" :disabled="schoolBusy" @click="loadJw">
          <MagpieIcon name="sync" :size="13" :class="{ 'animate-spin':schoolBusy }" />
        </button>
        <a class="pt-tool" :class="{ 'ml-auto':!auth.isAuthenticated.value }" href="https://1.tongji.edu.cn/myAnnouncement"
          aria-label="打开1系统公告页" target="_blank" rel="noopener noreferrer" @click="external($event,'https://1.tongji.edu.cn/myAnnouncement')">
          <MagpieIcon name="open" :size="12"/>
        </a>
      </header>
      <div ref="schoolList" class="feed-window">
        <div v-if="!auth.isAuthenticated.value" class="pt-empty">
          <button type="button" class="pt-action" @click="auth.loginOrManage()">连接同济统一认证</button>
        </div>
        <HSkeleton v-else-if="schoolBusy && !schoolItems.length" :lines="schoolSize" />
        <div v-else-if="!schoolRows.length" class="pt-empty">
          {{ schoolError || (search ? "没有匹配的公告" : "暂无教务公告") }}
          <button v-if="schoolError" class="pt-action" @click="schoolError.includes('连接') ? auth.loginOrManage('jw') : loadJw()">重试</button>
        </div>
        <Transition v-else :name="schoolDirection">
          <ol :key="schoolPage" class="feed-rows" :style="{'--rows':schoolSize}">
            <li v-for="item in schoolRows" :key="item.id" data-testid="jw-notice-row">
              <button class="feed-item school-item" type="button" :title="item.title" :data-id="item.id" @click="openNotice(item)">
                <span class="truncate">{{ item.title }}</span>
                <time v-if="item.publishedAt">{{ item.publishedAt }}</time>
              </button>
            </li>
          </ol>
        </Transition>
      </div>
      <FeedPager label="教务公告" v-model="schoolPage" :size="schoolSize" :total="results.length">
        <span v-if="schoolError && schoolItems.length">{{ schoolError }}</span>
        <button v-else-if="search" class="pt-action" @click="search = ''">清除筛选</button>
      </FeedPager>
    </section>

    <section class="pt-panel lectures" data-testid="verified-announcements-card" :inert="!!selected">
      <header class="pt-head">
        <h2>校内讲座与公告</h2>
        <select v-model="scene" aria-label="按类型筛选校内公告" class="feed-filter ml-auto">
          <option value="all">全部类型</option>
          <option v-for="code in SCENE_CODES" :key="code" :value="code">{{ SCENE_LABELS[code] }}</option>
        </select>
      </header>
      <div ref="publicList" class="feed-window" :aria-busy="entriesBusy">
        <HSkeleton v-if="entriesBusy && !entries.length" :lines="publicSize" />
        <div v-else-if="entriesError" class="pt-empty">{{ entriesError }} <button class="pt-action" @click="retry++">重试</button></div>
        <Transition v-else-if="entries.length" :name="publicDirection">
          <ol :key="entries[0]?.entryId" class="feed-rows" :style="{'--rows':publicSize}">
            <li v-for="entry in entries" :key="entry.entryId" data-testid="lecture-row">
              <a :href="entry.sourceUrl" target="_blank" rel="noopener noreferrer" class="feed-item"
                :title="entry.title" @click="external($event,entry.sourceUrl)">
                <span class="entry-title">
                  <span class="truncate">{{ entry.title }}</span>
                  <span class="entry-meta">
                    <span v-if="entry.kind === 'pending_change'" class="pending-notice">{{ entry.pendingNotice }}</span>
                    <span>{{ SCENE_LABELS[entry.scene] }}</span>
                    <span v-if="entry.confirmedTime && (entry.kind === 'published' || !entry.pendingFields.includes('time'))"
                      class="truncate">{{ entry.confirmedTime }}</span>
                    <span v-if="entry.kind === 'published' && entry.confirmedLocation" class="truncate">{{ entry.confirmedLocation }}</span>
                  </span>
                </span>
              </a>
            </li>
          </ol>
        </Transition>
        <div v-else class="pt-empty">该分类暂无公告</div>
      </div>
      <FeedPager label="讲座与公告" v-model="publicPage" :size="publicSize" :total="entryCount" :busy="entriesBusy"/>
    </section>

    <CampusSidebar @select="emit('select',$event)" />

    <section class="pt-panel departments" data-testid="dept-notices-card">
      <header class="pt-head">
        <h2>部门通知</h2>
        <select class="feed-filter ml-auto" v-model="department" aria-label="通知来源" @change="loadDepartment()">
          <option v-for="[id,label] in departments" :key="id" :value="id">{{ label }}</option>
        </select>
      </header>
      <form class="feed-search dept-search" @submit.prevent="loadDepartment()">
        <MagpieIcon name="search" :size="13" />
        <input v-model="query" type="search" aria-label="检索校内部门通知" maxlength="100" placeholder="转专业、选课、奖学金" @search="!query && loadDepartment()"/>
        <button type="submit" aria-label="搜索部门通知" class="pt-action">检索</button>
      </form>
      <div ref="deptList" class="feed-window" :aria-busy="deptBusy">
        <HSkeleton v-if="deptBusy && !notices.length" :lines="deptSize"/>
        <div v-else-if="!deptRows.length" class="pt-empty">
          {{ deptError || "暂无匹配的通知" }}<button v-if="deptError" class="pt-action" @click="loadDepartment()">重试</button>
        </div>
        <Transition v-else :name="deptDirection">
          <ol class="feed-rows" :key="`${batch}-${deptPage}`" :style="{'--rows':deptSize}">
            <li v-for="item in deptRows" :key="item.url || item.title" data-testid="department-notice-row">
              <a class="feed-item" :href="item.url || undefined" :title="item.title"
                target="_blank" rel="noopener noreferrer" @click="item.url && external($event,item.url)">
                <span class="entry-title">
                  <span class="truncate">{{ item.title }}</span>
                  <span class="entry-meta"><span>{{ item.department }}</span><span>{{ item.publishedAt }}</span></span>
                </span>
              </a>
            </li>
          </ol>
        </Transition>
      </div>
      <FeedPager label="部门通知" v-model="deptPage" :size="deptSize" :total="notices.length"
        :busy="deptBusy" :more="deptMore" @more="loadDepartment(true)">
        <span v-if="deptError && notices.length" class="truncate">{{ deptError }}</span>
      </FeedPager>
    </section>

    <Transition name="pt-reader">
      <article v-if="selected" class="pt-panel reader" data-testid="jw-notice-detail" @keydown.esc="closeNotice">
        <header class="pt-head">
          <button ref="closeButton" type="button" class="pt-action flex items-center gap-1" @click="closeNotice">
            <MagpieIcon name="chev-left" :size="13"/> 返回列表
          </button>
          <time class="ml-auto">{{ selected.publishedAt }}</time>
          <a v-if="sourceUrl && isSafeExternalUrl(sourceUrl)" :href="sourceUrl" class="pt-action inline-flex items-center gap-1"
            target="_blank" rel="noopener noreferrer" @click="external($event,sourceUrl)">
            打开原文 <MagpieIcon name="open" :size="12"/>
          </a>
        </header>
        <div class="pt-scroll break-words">
          <h2 class="reader-heading">{{ selected.title }}</h2>
          <HSkeleton v-if="detailBusy" :lines="6"/>
          <p v-else-if="detailError" class="pt-muted">{{ detailError }} <button class="pt-action" @click="readNotice(selected)">重试</button></p>
          <template v-else-if="detail">
            <NoticeDigest v-if="detail.body" :key="selected.id" :current="detail"
              :others="schoolItems.filter(item => item.id !== selected?.id)" />
            <p class="reader-body">{{ detail.body || "无正文文本" }}</p>
            <a v-for="link in detail.links" :key="link.url" class="pt-action mt-3 block" :href="link.url" target="_blank"
              rel="noopener noreferrer" @click="external($event,link.url)">{{ link.title }} ↗</a>
            <p v-for="file in unlinkedFiles" :key="file" class="mt-3 flex items-center gap-2 text-[13px]"><MagpieIcon name="doc" :size="13" />{{ file }}</p>
          </template>
        </div>
      </article>
    </Transition>
  </div>
</template>

<style>
.notices-grid {
  display:grid;
  gap:var(--pt-gap);
  grid-template-columns:minmax(0,1.65fr) minmax(275px,1fr);
  grid-template-rows:repeat(2,minmax(0,1fr)) auto;
  grid-template-areas:"jw hot" "lectures departments" "balances balances";
  position:relative;
}
.notices-grid .school {grid-area:jw}
.notices-grid .lectures {grid-area:lectures}
.notices-grid .departments {grid-area:departments}
.notices-grid .feed-window {flex:1;position:relative;min-height:0;min-width:0;overflow:hidden;display:flex;align-items:stretch;flex-direction:column}
.notices-grid .feed-window > [aria-hidden] {margin-block:12px}
.notices-grid .feed-rows {display:grid;position:absolute;inset:0;min-height:0;grid-template-rows: repeat(var(--rows),minmax(0,1fr))}
.notices-grid .feed-rows li {min-width:0;min-height:0;display:flex;align-items:stretch}
.notices-grid .feed-item {
  display:flex;min-width:0;width:100%;align-items:center;text-align:left;gap:12px;
  font-size:13.5px;line-height:1.42;color:var(--foreground);border-radius:9px;
  padding-inline:7px;transition:background-color .16s var(--pt-motion);
}
.notices-grid .feed-item:hover {background:var(--surface-secondary)}
.notices-grid .feed-item:active {background:var(--default)}
.notices-grid time {margin-left:auto;white-space:nowrap;flex:none;font-size:11.5px;font-variant-numeric:tabular-nums;color:var(--muted)}
.notices-grid .feed-item .entry-title {min-width:0;display:flex;flex-direction:column;gap:3px;flex:1;justify-content:center}
.notices-grid .entry-meta {display:flex;align-items:center;gap:10px;font-size:11.5px;color:var(--muted);min-width:0;white-space:nowrap;overflow:hidden;font-variant-numeric:tabular-nums}
.notices-grid .pending-notice {flex:none;color:var(--hud-amber-text)}
.notices-grid .feed-search {margin-left:auto;display:flex;align-items:center;gap:7px;width:min(40%,208px);font-size:12px;background:var(--surface-secondary);border-radius:10px;height:29px;padding-inline:10px;color:var(--muted)}
.notices-grid .feed-search input {font-size:12px;min-width:0;flex:1;background:none;color:var(--foreground);outline:0}
.notices-grid .feed-search:focus-within {outline:2px solid color-mix(in oklab,var(--accent) 60%,transparent)}
.notices-grid .dept-search {width:100%;margin:0 0 6px;flex:none}
.notices-grid .feed-filter {font-size:12px;cursor:pointer;color:var(--muted);background:var(--surface-secondary);padding:4px 7px;border-radius:8px}
.notices-grid .reader {grid-column:1;grid-row:1/3;position:relative;z-index:2;background:var(--surface);isolation:isolate}
.notices-grid .reader-heading {font-size:clamp(17px,1.8cqw,22px);font-weight:620;line-height:1.42;max-width:34em;margin:10px 0 18px}
.notices-grid .reader-body {white-space:pre-wrap;font-size:14px;line-height:1.9;margin:16px 0;overflow-wrap:anywhere}
.pt-reader-leave-active {pointer-events:none;transition:opacity .14s var(--pt-motion)}
.pt-reader-leave-to {opacity:0}
@container portal (max-width:890px) {
  .notices-grid .feed-item {font-size:13px;gap:7px;padding-inline:3px}
  .notices-grid .feed-search {max-width:36%}
  .notices-grid .dept-search {max-width:100%}
  .notices-grid .pt-head h2 {font-size:14px}
}
@container portal (max-width:679px) {
  .notices-grid {grid-template-columns:minmax(0,1fr);grid-template-rows:310px 295px auto 340px 315px;grid-template-areas:"jw" "hot" "balances" "lectures" "departments"}
  .notices-grid .reader {grid-column:1;grid-row:1/3}
}
</style>
