<script setup lang="ts">
import { computed, onUnmounted, ref, shallowRef, watch } from "vue";
import { fetchCampusOverview, searchServiceGuides, searchYourTjWiki } from "../../api/campus";
import type { FetchOptions, ParseResult } from "../../api/guards";
import { useAuthStore } from "../../composables/useAuthStore";
import { postNativeHudMessage } from "../../composables/useHudTheme";
import type { CampusServiceEnvelope } from "../../types/domain";
import { isSafeExternalUrl } from "../../utils/campusFormat";
import HSkeleton from "../ui/HSkeleton.vue";
import MagpieIcon from "../ui/MagpieIcon.vue";

const groups = [
  { name: "学籍与教务", topics: ["成绩单", "在读证明", "请假", "转专业", "选课"] },
  { name: "校园生活", topics: ["补办校园卡", "宿舍水电", "校医院"] },
  { name: "校区", topics: ["四平", "嘉定"] },
];

// Public sources used by the bundled CLI are also useful while the live catalogue loads.
const directory: { title: string; subtitle: string; url: string; topics: string[] }[] = [
  { title: "在读证明与成绩单", subtitle: "纸质打印与电子版下载", url: "https://am.tongji.edu.cn/info/1538/4621.htm", topics: ["在读证明", "成绩单"] },
  { title: "研究生自助服务", subtitle: "研究生院", url: "https://gs.tongji.edu.cn/info/1092/4089.htm", topics: ["在读证明", "成绩单"] },
  { title: "校园一卡通", subtitle: "信息办使用指南", url: "https://nic.tongji.edu.cn/info/1026/1408.htm", topics: ["补办校园卡"] },
  { title: "宿舍水电查询", subtitle: "后勤管理与保障处", url: "https://hqc.tongji.edu.cn/30784/list.htm", topics: ["宿舍水电"] },
  { title: "校医院", subtitle: "门诊及急诊指南", url: "https://shtjh.tongji.edu.cn/info/1021/4165.htm", topics: ["校医院"] },
  { title: "同心搭服务大厅", subtitle: "服务事项目录", url: "https://txd.tongji.edu.cn/newservice/fe/site/service", topics: [] },
];
const auth = useAuthStore();
const keyword = ref("");
const query = ref("");
const { result: guides, loading: guideLoading, reload: retryGuides } = useMatches(searchServiceGuides);
const { result: wiki, loading: wikiLoading, reload: retryWiki } = useMatches(searchYourTjWiki, "选课");
const clinic = ref("");
const links = computed(() => directory.filter(item =>
  [item.title, ...item.topics].some(label => label.includes(query.value)),
));
const selectedGuide = ref<number | null>(null);

function search(value: string) {
  keyword.value = value.trim();
  if (query.value !== keyword.value) {
    query.value = keyword.value;
  } else if (query.value) {
    retryGuides();
    retryWiki();
  }
}

function openExternal(event: MouseEvent) {
  const url = (event.currentTarget as HTMLAnchorElement).href;
  if (postNativeHudMessage({ action: "openExternal", url })) event.preventDefault();
}

function useMatches<T>(
  read: (term: string, options: FetchOptions) => Promise<ParseResult<CampusServiceEnvelope<T>>>,
  initialTerm = "",
) {
  const result = shallowRef<CampusServiceEnvelope<T> | null>(null);
  const loading = ref(false);
  const revision = ref(0);
  watch([query, revision], async ([term], _, onCleanup) => {
    result.value = null;
    const target = term || initialTerm;
    loading.value = Boolean(target);
    if (!target) return;
    const controller = new AbortController();
    const { signal } = controller;
    onCleanup(() => controller.abort());
    const response = await read(target, { signal }).catch(() => null);
    if (signal.aborted) return;
    if (response?.ok) result.value = response.value;
    loading.value = false;
  }, { immediate: true });
  return { result, loading, reload: () => revision.value++ };
}

watch(guides, value => {
  selectedGuide.value = value?.data?.length === 1 ? 0 : null;
});

const overview = new AbortController();
fetchCampusOverview({ signal: overview.signal }).then(result => {
  if (result.ok && result.value.data) clinic.value = result.value.data.clinicGuide;
}).catch(() => { clinic.value = ""; });
onUnmounted(() => overview.abort());
</script>

<template>
  <div class="services" data-testid="portal-services">
    <nav class="pt-panel topics" aria-label="常用办事入口">
      <form class="pt-head relative" role="search" @submit.prevent="search(keyword)">
        <input v-model="keyword" class="pt-input w-full min-w-0" type="search" maxlength="100"
          @search="!keyword && search('')" data-testid="service-search" aria-label="检索办事指南和 YourTJ 百科" placeholder="查办事指南、百科" />
        <button type="submit" class="search-icon" aria-label="搜索" :disabled="!keyword.trim()">
          <MagpieIcon name="search" :size="14" />
        </button>
      </form>
      <div class="pt-scroll topic-groups">
        <button type="button" class="topic" :aria-pressed="!query" @click="search('')">
          常用入口 <MagpieIcon name="grid" :size="14" />
        </button>
        <section v-for="group in groups" :key="group.name">
          <h3 class="pt-muted">{{ group.name }}</h3>
          <button v-for="item in group.topics" :key="item" type="button" class="topic"
            :aria-pressed="query === item" @click="search(item)">
            {{ item }} <MagpieIcon v-if="query === item" name="chev-right" :size="12" />
          </button>
        </section>
      </div>
    </nav>

    <section class="pt-panel official" aria-label="校方办事指南">
      <header class="pt-head">
        <h2 class="line-clamp-2" :title="query || undefined">{{ query || "常用服务" }}</h2>
        <button v-if="query" type="button" class="pt-action shrink-0" @click="search('')">返回目录</button>
        <a v-if="query === '校医院'" href="https://hospital.tongji.edu.cn/"
          class="source-link pt-action ml-auto shrink-0" target="_blank" rel="noopener noreferrer"
          @click="openExternal">校医院官网 <MagpieIcon name="open" :size="12" /></a>
        <a v-else href="https://all.tongji.edu.cn/" class="source-link pt-action ml-auto shrink-0"
          target="_blank" rel="noopener noreferrer" @click="openExternal">一网通办 <MagpieIcon name="open" :size="12" /></a>
      </header>
      <div :key="query" class="pt-scroll results" aria-live="polite">
        <div v-if="links.length" class="directory" :class="{ landing: !query }">
          <a v-for="item in links" :key="item.url" :href="item.url"
            class="directory-link" target="_blank" rel="noopener noreferrer" @click="openExternal">
            <div>
              <h3>{{ item.title }}</h3>
              <p class="pt-muted line-clamp-2">{{ item.title === "校医院" && clinic ? clinic : item.subtitle }}</p>
            </div>
            <MagpieIcon class="shrink-0 text-muted" name="open" :size="12" />
          </a>
        </div>
        <template v-if="query">
          <HSkeleton v-if="guideLoading" :lines="3" />
          <div v-else-if="guides?.status === 'login_required'" class="feedback pt-muted">
            <button type="button" class="pt-action" @click="auth.loginOrManage()">登录同济查看办事指南</button>
          </div>
          <div v-else-if="!guides?.data?.length" class="feedback pt-muted">
            {{ guides?.status === "ok" ? "未查到相关办事指南" : "办事指南暂不可用" }}
            <button v-if="guides?.status !== 'ok'" type="button" class="pt-action" @click="retryGuides">重试</button>
          </div>
          <template v-else>
            <p v-if="guides.status === 'partial'" class="pt-muted">部分办事指南暂未同步</p>
            <article v-for="(guide, i) in guides.data" :key="i" class="guide">
              <div class="flex items-center gap-2">
                <button type="button" class="min-w-0 flex-1 text-left" :aria-expanded="selectedGuide === i"
                  :disabled="!guide.summary && !guide.sections.length"
                  @click="selectedGuide = selectedGuide === i ? null : i">
                  <span class="flex items-center gap-1.5 font-medium text-sm">
                    {{ guide.title }}
                    <MagpieIcon v-if="guide.summary || guide.sections.length" :name="selectedGuide === i ? 'chev-down' : 'chev-right'" :size="11" />
                  </span>
                  <span class="pt-muted">{{ [guide.department, guide.audience, guide.category].filter(Boolean).join(" · ") }}</span>
                </button>
                <a v-if="guide.url && isSafeExternalUrl(guide.url)" class="source-link pt-action shrink-0"
                  :href="guide.url" target="_blank" rel="noopener noreferrer" @click="openExternal">
                  原文 <MagpieIcon name="open" :size="11" />
                </a>
              </div>
              <div v-if="selectedGuide === i" class="guide-body">
                <p v-if="guide.summary">{{ guide.summary }}</p>
                <dl v-for="(part, n) in guide.sections" :key="n">
                  <dt class="pt-muted">{{ part.label }}</dt><dd>{{ part.text }}</dd>
                </dl>
              </div>
            </article>
          </template>
        </template>
      </div>
    </section>

    <section class="pt-panel community" aria-label="YourTJ 校园百科">
      <header class="pt-head">
        <h2>{{ query ? "校园百科" : "选课百科" }}</h2>
        <span class="pt-muted">社区经验 · YourTJ</span>
        <a href="https://f.yourtj.de/wiki" target="_blank" rel="noopener noreferrer"
          class="source-link pt-action ml-auto" @click="openExternal">百科首页 <MagpieIcon name="open" :size="12" /></a>
      </header>
      <div :key="query" class="pt-scroll results" :class="{ 'wiki-index': !query && wiki?.data?.length }" aria-live="polite">
        <HSkeleton v-if="wikiLoading" :lines="3" />
        <div v-else-if="!wiki?.data?.length" class="feedback pt-muted">
          {{ wiki?.status === "ok" ? "没有找到相关词条" : "校园百科暂不可用" }}
          <button v-if="wiki?.status !== 'ok'" type="button" class="pt-action" @click="retryWiki">重试</button>
        </div>
        <template v-else>
          <article v-for="(page, i) in wiki.data" :key="i" class="wiki-entry">
            <a v-if="page.url && isSafeExternalUrl(page.url)" :href="page.url"
              target="_blank" rel="noopener noreferrer" @click="openExternal">
              <h3 class="source-link">{{ page.title }} <MagpieIcon name="open" :size="11" /></h3>
            </a>
            <h3 v-else>{{ page.title }}</h3>
            <p v-if="query && page.snippet" class="pt-muted line-clamp-2">{{ page.snippet }}</p>
          </article>
        </template>
      </div>
    </section>
  </div>
</template>

<style scoped>
.services {
  display: grid;
  height: 100%;
  min-width: 0;
  min-height: 0;
  grid-template-columns: clamp(206px, 25%, 276px) minmax(0, 1fr);
  grid-template-rows: minmax(0, 1.15fr) minmax(0, 1fr);
  gap: var(--pt-gap);
}
.topics { grid-row: 1 / 3; container-type: size; }
.topics .pt-head { height: 60px; }
.topics .pt-input::-webkit-search-cancel-button { cursor: pointer; }
.topics .pt-input { padding-right: 34px; }
.search-icon { position: absolute; right: 0; color: var(--muted); display: grid; place-items: center; width: 32px; height: 32px; }
.topic-groups { display: flex; flex-direction: column; gap: clamp(9px, 2cqh, 20px); }
.topic-groups h3 { margin: 0 0 5px 10px; }
.topic { display: flex; justify-content: space-between; align-items: center; width: 100%; padding: 0 10px; font-size: 13px; height: clamp(31px, 5.8cqh, 44px); flex-shrink: 0; border-radius: 9px; }
.topic[aria-pressed=true] { color: var(--foreground); background: var(--surface-secondary); font-weight: 600; }
.topic:hover:not([aria-pressed=true]), .directory-link:hover { background: var(--surface-secondary); }
.source-link { display: inline-flex; align-items: center; gap: 6px; }
.results { overflow-wrap: anywhere; }
.official h2 { line-height: 1.3; overflow-wrap: anywhere; }
.directory { display: grid; gap: 4px 10px; grid-template-columns: repeat(2, minmax(0, 1fr)); }
.directory.landing { height: 100%; grid-template-rows: repeat(3, 1fr); }
.directory-link { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 9px 11px; border-radius: 10px; }
.results h3 { font-size: 14px; font-weight: 550; line-height: 1.45; }
.results p { margin-top: 4px; line-height: 1.55; }
.wiki-entry a:hover { text-decoration: underline; text-underline-offset: 3px; }
.feedback { display: flex; gap: 12px; align-items: center; justify-content: center; height: 100%; }
.directory + .feedback { height: auto; padding-top: 24px; }
.guide, .wiki-entry { padding: 10px 1px; }
.wiki-index { display: grid; grid-auto-rows: minmax(max-content, 1fr); }
.wiki-index .wiki-entry { display: flex; align-items: center; min-height: 30px; padding-block: 2px; }
.wiki-index a { display: flex; align-items: center; }
.guide-body { margin-top: 8px; font-size: 13px; line-height: 1.7; white-space: pre-line; }
.guide-body dl { display: grid; grid-template-columns: minmax(72px, 20%) 1fr; gap: 8px; padding: 3px 0; }
.services button:not(:disabled) { cursor: pointer; }
@media (prefers-reduced-motion: no-preference) {
  .topic, .directory-link, .source-link { transition: color 140ms ease-out, background-color 140ms ease-out; }
  .results, .guide-body { animation: reveal 200ms cubic-bezier(.2,.8,.2,1); }
  @keyframes reveal { from { transform: translateY(4px); opacity: .4; } }
}
@container portal (width < 680px) {
  .services { height: auto; display: flex; flex-direction: column; }
  .topics { container-type: normal; }
  .topics .topic-groups { display: grid; flex: none; grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .topic-groups > button { grid-column: 1 / -1; }
  .topic { height: 34px; padding: 0 4px; }
  .topic-groups h3 { margin-left: 4px; }
  .official .pt-scroll, .community .pt-scroll { flex: auto; max-height: 420px; }
}
@container portal (width < 430px) {
  .directory { grid-template-columns: 1fr; }
  .topic-groups { gap: 8px; }
  .community .pt-head { flex-wrap: wrap; }
  .directory-link { padding: 7px; }
}
</style>
