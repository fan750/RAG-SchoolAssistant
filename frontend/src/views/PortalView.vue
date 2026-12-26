<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useRouter } from "vue-router";

import {
  fetchCampusAcademics,
  fetchCampusOverview,
  fetchJwExams,
  fetchJwNoticeDetail,
  fetchJwNotices,
  fetchJwSchemeDetail,
  fetchJwSchemes,
  fetchLatestCampusNotices,
  fetchLibrarySeats,
  searchCampusNotices,
  searchLibraryBooks,
  searchServiceGuides,
  searchYourTjWiki,
} from "../api/campus";
import { fetchPublicEntries } from "../api/client";
import CampusStateGate from "../components/CampusStateGate.vue";
import CampusLifeQuickCards from "../components/cockpit/CampusLifeQuickCards.vue";
import CourseDecisionExplorer from "../components/cockpit/CourseDecisionExplorer.vue";
import HBadge from "../components/ui/HBadge.vue";
import HButton from "../components/ui/HButton.vue";
import HCard from "../components/ui/HCard.vue";
import HChip from "../components/ui/HChip.vue";
import HSkeleton from "../components/ui/HSkeleton.vue";
import HTabs, { type TabItem } from "../components/ui/HTabs.vue";
import MagpieIcon from "../components/ui/MagpieIcon.vue";
import { useAuthStore } from "../composables/useAuthStore";
import { useCommandPalette } from "../composables/useCommandPalette";
import {
  type AcademicsData,
  type CampusNoticeItem,
  type CampusOverviewData,
  type CampusServiceEnvelope,
  type JwExamItem,
  type JwNoticeDetail,
  type JwNoticeItem,
  type JwSchemeDetail,
  type JwSchemeSummary,
  type LibraryBookItem,
  type LibrarySeatsData,
  type PublicEntryView,
  SCENE_CODES,
  SCENE_LABELS,
  type SceneCode,
  type ServiceGuideItem,
  type YourTjWikiItem,
} from "../types/domain";

const router = useRouter();
const auth = useAuthStore();
const palette = useCommandPalette();
const controller = new AbortController();

function makeLoginRequiredEnvelope<T>(portalUrl: string): CampusServiceEnvelope<T> {
  return {
    status: "login_required",
    fetchedAt: new Date().toISOString(),
    officialPortalUrl: portalUrl,
    data: null,
    notice: "完成同济统一身份认证后可查看",
  };
}

function jumpToAssistant(question: string): void {
  const trimmed = question.trim();
  if (trimmed.length === 0) {
    void router.push({ path: "/chat" });
    return;
  }
  void router.push({ path: "/chat", query: { q: trimmed } });
}

function handleQuickAsk(question: string, contextLabel: string): void {
  palette.openQuickAsk(question, contextLabel);
}

// Active Tab (zero overlap with /workbench)
type ToolboxTabId = "notices" | "curriculum" | "life" | "library" | "guides";
const TOOLBOX_TAB_ORDER: readonly ToolboxTabId[] = [
  "notices",
  "curriculum",
  "life",
  "library",
  "guides",
];
const activeTab = ref<ToolboxTabId>("notices");
const portalTabTransition = ref<"hud-tab-fwd" | "hud-tab-back">("hud-tab-fwd");

function selectToolboxTab(next: string): void {
  const nextId = next as ToolboxTabId;
  const nextIdx = TOOLBOX_TAB_ORDER.indexOf(nextId);
  const prevIdx = TOOLBOX_TAB_ORDER.indexOf(activeTab.value);
  if (nextIdx >= 0 && prevIdx >= 0 && nextIdx !== prevIdx) {
    portalTabTransition.value = nextIdx > prevIdx ? "hud-tab-fwd" : "hud-tab-back";
  }
  activeTab.value = nextId;
}

// 1. 1系统教务公告 + 公开讲座与部门通知 (Tab 1: notices)
const jwNoticesEnvelope = ref<CampusServiceEnvelope<readonly JwNoticeItem[]> | null>(
  makeLoginRequiredEnvelope("https://1.tongji.edu.cn/workbench"),
);
const jwNoticesLoading = ref(false);
const jwNoticeSearch = ref("");
const jwNoticesLoaded = ref(false);

const expandedNoticeId = ref<string | null>(null);
const noticeDetailCache = ref<Record<string, JwNoticeDetail>>({});
const noticeDetailLoadingId = ref<string | null>(null);
const noticeDetailError = ref<string | null>(null);

const publicEntries = ref<readonly PublicEntryView[]>([]);
const publicEntriesLoading = ref(false);
const publicEntriesError = ref<string | null>(null);
const selectedScene = ref<SceneCode | "all">("all");

const noticeKeyword = ref("");
const publicNoticeSource = ref<string>("all");
const publicNoticesEnvelope = ref<CampusServiceEnvelope<readonly CampusNoticeItem[]> | null>(null);
const publicNoticesLoading = ref(false);

const PUBLIC_NOTICE_SOURCES = [
  { id: "all", label: "全部" },
  { id: "undergraduate", label: "本科生院" },
  { id: "graduate", label: "研究生院" },
  { id: "jiading", label: "嘉定" },
  { id: "library", label: "图书馆" },
  { id: "sports", label: "体育部" },
] as const;

// 2. 培养方案 + 考试 + 成绩学分 (Tab 2: curriculum)
const schemesEnvelope = ref<CampusServiceEnvelope<readonly JwSchemeSummary[]> | null>(
  makeLoginRequiredEnvelope("https://1.tongji.edu.cn/workbench"),
);
const schemesLoading = ref(false);
const schemesLoaded = ref(false);
const selectedSchemeId = ref<string | null>(null);
const schemeDetailCache = ref<Record<string, JwSchemeDetail>>({});
const schemeDetailLoading = ref(false);
const schemeDetailError = ref<string | null>(null);
const activeChapterIndex = ref(0);

const examsEnvelope = ref<CampusServiceEnvelope<readonly JwExamItem[]> | null>(
  makeLoginRequiredEnvelope("https://1.tongji.edu.cn/workbench"),
);
const examsLoading = ref(false);

const academicsEnvelope = ref<CampusServiceEnvelope<AcademicsData> | null>(
  makeLoginRequiredEnvelope("https://1.tongji.edu.cn/workbench"),
);
const academicsLoading = ref(false);
const academicsError = ref<string | null>(null);
const gradesMasked = ref(true);

// 3. 图书馆 + 校园生活概览 (Tab 3: life, Tab 4: library)
const overviewEnvelope = ref<CampusServiceEnvelope<CampusOverviewData> | null>(null);
const overviewLoaded = ref(false);

const librarySeatsEnvelope = ref<CampusServiceEnvelope<LibrarySeatsData> | null>(
  makeLoginRequiredEnvelope("https://space.tongji.edu.cn/"),
);
const librarySeatsLoading = ref(false);
const librarySeatsLoaded = ref(false);

const bookKeyword = ref("");
const bookResultsEnvelope = ref<CampusServiceEnvelope<readonly LibraryBookItem[]> | null>(null);
const bookSearchLoading = ref(false);
const bookSearchError = ref<string | null>(null);

// 4. 一网通办 + YourTJ 百科 (Tab 5: guides)
const guideKeyword = ref("");
const guideResultsEnvelope = ref<CampusServiceEnvelope<readonly ServiceGuideItem[]> | null>(null);
const guideSearchLoading = ref(false);
const QUICK_BOOKS = ["数据结构", "机器学习", "建筑空间"] as const;
const QUICK_GUIDES = ["成绩单", "在读证明", "请假", "补办校园卡"] as const;

const yourtjWikiKeyword = ref("");
const yourtjWikiEnvelope = ref<CampusServiceEnvelope<readonly YourTjWikiItem[]> | null>(null);
const yourtjWikiLoading = ref(false);
const yourtjWikiError = ref<string | null>(null);
const QUICK_WIKI_TOPICS = ["选课", "转专业", "四平", "嘉定"] as const;

const tabs = computed<readonly TabItem[]>(() => [
  {
    id: "notices",
    label: "1系统公告",
    icon: "network",
    badge: (jwNoticesEnvelope.value?.data?.length ?? 0) || undefined,
  },
  { id: "curriculum", label: "培养方案与成绩", icon: "rules" },
  { id: "life", label: "班车·教室·场馆", icon: "discover" },
  { id: "library", label: "图书馆", icon: "library" },
  { id: "guides", label: "办事与选课", icon: "context" },
]);

const activeSchemeDetail = computed<JwSchemeDetail | null>(() => {
  if (selectedSchemeId.value === null) return null;
  return schemeDetailCache.value[selectedSchemeId.value] ?? null;
});

const activeSchemeChapter = computed(() => {
  const detail = activeSchemeDetail.value;
  if (detail === null || detail.sections.length === 0) return null;
  return detail.sections[activeChapterIndex.value] ?? detail.sections[0] ?? null;
});

// Loaders
async function loadPublicEntries(): Promise<void> {
  publicEntriesLoading.value = true;
  publicEntriesError.value = null;
  try {
    const res = await fetchPublicEntries({
      scene: selectedScene.value === "all" ? undefined : selectedScene.value,
      signal: controller.signal,
    });
    if (res.ok) {
      publicEntries.value = res.value;
    } else {
      publicEntriesError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      publicEntriesError.value = "公告加载失败";
    }
  } finally {
    publicEntriesLoading.value = false;
  }
}

async function loadJwNotices(): Promise<void> {
  if (!auth.isAuthenticated.value) {
    jwNoticesEnvelope.value = makeLoginRequiredEnvelope("https://1.tongji.edu.cn/workbench");
    return;
  }
  jwNoticesLoading.value = true;
  jwNoticesLoaded.value = true;
  try {
    const res = await fetchJwNotices(jwNoticeSearch.value, { signal: controller.signal });
    if (res.ok) {
      jwNoticesEnvelope.value = res.value;
    }
  } catch {
    // Keep graceful state.
  } finally {
    jwNoticesLoading.value = false;
  }
}

async function toggleJwNoticeDetail(item: JwNoticeItem): Promise<void> {
  if (expandedNoticeId.value === item.id) {
    expandedNoticeId.value = null;
    return;
  }
  expandedNoticeId.value = item.id;
  noticeDetailError.value = null;
  if (noticeDetailCache.value[item.id] !== undefined) {
    return;
  }
  noticeDetailLoadingId.value = item.id;
  try {
    const res = await fetchJwNoticeDetail(item.id, { signal: controller.signal });
    if (res.ok && res.value.data !== null) {
      noticeDetailCache.value = {
        ...noticeDetailCache.value,
        [item.id]: res.value.data,
      };
    } else {
      noticeDetailError.value = res.ok ? (res.value.notice ?? "未能读取公告正文") : res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      noticeDetailError.value = "公告正文读取失败";
    }
  } finally {
    if (noticeDetailLoadingId.value === item.id) {
      noticeDetailLoadingId.value = null;
    }
  }
}

async function handlePublicNoticeSearch(): Promise<void> {
  const kw = noticeKeyword.value.trim();
  publicNoticesLoading.value = true;
  try {
    const res =
      kw.length > 0
        ? await searchCampusNotices(kw, { signal: controller.signal })
        : await fetchLatestCampusNotices(publicNoticeSource.value, { signal: controller.signal });
    if (res.ok) {
      publicNoticesEnvelope.value = res.value;
    }
  } catch {
    // Keep graceful state.
  } finally {
    publicNoticesLoading.value = false;
  }
}

async function handleSelectPublicNoticeSource(source: string): Promise<void> {
  publicNoticeSource.value = source;
  noticeKeyword.value = "";
  await handlePublicNoticeSearch();
}

async function loadCurriculumTab(): Promise<void> {
  if (!auth.isAuthenticated.value) {
    schemesEnvelope.value = makeLoginRequiredEnvelope("https://1.tongji.edu.cn/workbench");
    academicsEnvelope.value = makeLoginRequiredEnvelope("https://1.tongji.edu.cn/workbench");
    examsEnvelope.value = makeLoginRequiredEnvelope("https://1.tongji.edu.cn/workbench");
    return;
  }
  schemesLoaded.value = true;
  schemesLoading.value = true;
  academicsLoading.value = true;
  examsLoading.value = true;
  academicsError.value = null;
  await Promise.allSettled([
    fetchJwSchemes({ signal: controller.signal })
      .then((res) => {
        if (res.ok) {
          schemesEnvelope.value = res.value;
          const first = res.value.data?.[0];
          if (first !== undefined && selectedSchemeId.value === null) {
            selectedSchemeId.value = first.id;
          }
        }
      })
      .finally(() => {
        schemesLoading.value = false;
      }),
    fetchCampusAcademics({ signal: controller.signal })
      .then((res) => {
        if (res.ok) {
          academicsEnvelope.value = res.value;
        } else {
          academicsError.value = res.reason;
        }
      })
      .finally(() => {
        academicsLoading.value = false;
      }),
    fetchJwExams({ signal: controller.signal })
      .then((res) => {
        if (res.ok) {
          examsEnvelope.value = res.value;
        }
      })
      .finally(() => {
        examsLoading.value = false;
      }),
  ]);
}

async function loadSchemeDetail(schemeId: string): Promise<void> {
  selectedSchemeId.value = schemeId;
  activeChapterIndex.value = 0;
  schemeDetailError.value = null;
  if (schemeDetailCache.value[schemeId] !== undefined) {
    return;
  }
  schemeDetailLoading.value = true;
  try {
    const res = await fetchJwSchemeDetail(schemeId, undefined, { signal: controller.signal });
    if (res.ok && res.value.data !== null) {
      schemeDetailCache.value = {
        ...schemeDetailCache.value,
        [schemeId]: res.value.data,
      };
    } else {
      schemeDetailError.value = res.ok ? (res.value.notice ?? "未能读取培养方案详情") : res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      schemeDetailError.value = "培养方案详情加载失败";
    }
  } finally {
    schemeDetailLoading.value = false;
  }
}

async function loadOverviewIfNeeded(): Promise<void> {
  if (overviewLoaded.value) return;
  overviewLoaded.value = true;
  try {
    const res = await fetchCampusOverview({ signal: controller.signal });
    if (res.ok) {
      overviewEnvelope.value = res.value;
      if (res.value.data !== null) {
        auth.setSemesterWeekPill(res.value.data.calendarWeek.label);
      }
    }
  } catch {
    // Offline fallback handled quietly.
  }
}

async function loadLibrarySeats(): Promise<void> {
  if (!auth.isAuthenticated.value) {
    librarySeatsEnvelope.value = makeLoginRequiredEnvelope("https://space.tongji.edu.cn/");
    return;
  }
  librarySeatsLoading.value = true;
  librarySeatsLoaded.value = true;
  try {
    const res = await fetchLibrarySeats({ signal: controller.signal });
    if (res.ok) {
      librarySeatsEnvelope.value = res.value;
    }
  } catch {
    // Keep graceful state.
  } finally {
    librarySeatsLoading.value = false;
  }
}

async function handleBookSearch(): Promise<void> {
  const kw = bookKeyword.value.trim();
  if (kw.length === 0) return;
  bookSearchLoading.value = true;
  bookSearchError.value = null;
  try {
    const res = await searchLibraryBooks(kw, { signal: controller.signal });
    if (res.ok) {
      bookResultsEnvelope.value = res.value;
    } else {
      bookSearchError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      bookSearchError.value = "馆藏检索失败";
    }
  } finally {
    bookSearchLoading.value = false;
  }
}

async function handleGuideSearch(preset?: string): Promise<void> {
  if (preset !== undefined) {
    guideKeyword.value = preset;
  }
  const kw = guideKeyword.value.trim();
  if (kw.length === 0) return;
  guideSearchLoading.value = true;
  try {
    const res = await searchServiceGuides(kw, { signal: controller.signal });
    if (res.ok) {
      guideResultsEnvelope.value = res.value;
    }
  } catch {
    // Keep graceful state.
  } finally {
    guideSearchLoading.value = false;
  }
}

async function handleYourTjWikiSearch(preset?: string): Promise<void> {
  if (preset !== undefined) {
    yourtjWikiKeyword.value = preset;
  }
  const kw = yourtjWikiKeyword.value.trim();
  if (kw.length === 0) return;
  yourtjWikiLoading.value = true;
  yourtjWikiError.value = null;
  try {
    const res = await searchYourTjWiki(kw, { signal: controller.signal });
    if (res.ok) {
      yourtjWikiEnvelope.value = res.value;
    } else {
      yourtjWikiError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      yourtjWikiError.value = "百科检索失败";
    }
  } finally {
    yourtjWikiLoading.value = false;
  }
}

watch(activeTab, (tab) => {
  if (tab === "curriculum" && !schemesLoaded.value) {
    void loadCurriculumTab();
  }
  if (tab === "life" || tab === "library") {
    void loadOverviewIfNeeded();
  }
  if (tab === "library" && auth.isAuthenticated.value && !librarySeatsLoaded.value) {
    void loadLibrarySeats();
  }
});

watch(selectedScene, () => {
  void loadPublicEntries();
});

watch(
  () => auth.authVersion.value,
  () => {
    if (!auth.isAuthenticated.value) {
      jwNoticesEnvelope.value = makeLoginRequiredEnvelope("https://1.tongji.edu.cn/workbench");
      schemesEnvelope.value = makeLoginRequiredEnvelope("https://1.tongji.edu.cn/workbench");
      examsEnvelope.value = makeLoginRequiredEnvelope("https://1.tongji.edu.cn/workbench");
      academicsEnvelope.value = makeLoginRequiredEnvelope("https://1.tongji.edu.cn/workbench");
      librarySeatsEnvelope.value = makeLoginRequiredEnvelope("https://space.tongji.edu.cn/");
      jwNoticesLoaded.value = false;
      schemesLoaded.value = false;
      librarySeatsLoaded.value = false;
      return;
    }
    if (activeTab.value === "notices") {
      void loadJwNotices();
    } else if (activeTab.value === "curriculum") {
      void loadCurriculumTab();
    } else if (activeTab.value === "library") {
      void loadLibrarySeats();
    }
  },
);

onMounted(() => {
  void loadPublicEntries();
  if (auth.isAuthenticated.value) {
    void loadJwNotices();
  }
});

onUnmounted(() => {
  controller.abort();
});
</script>

<template>
  <section data-testid="portal-toolbox-view" class="space-y-5 text-foreground">
    <!-- Compact Magpie-Icon Tab Strip -->
    <div class="flex flex-wrap items-center justify-between gap-3">
      <HTabs
        :model-value="activeTab"
        :items="tabs"
        aria-label="校园百宝箱功能分区"
        @update:model-value="selectToolboxTab"
      />
    </div>

    <Transition :name="portalTabTransition" mode="out-in">
    <!-- TAB 1: 1系统公告 & 校内公开通知 -->
    <div v-if="activeTab === 'notices'" key="tab-notices" class="space-y-5">
      <!-- 1系统教务工作台公告 -->
      <HCard data-testid="jw-notices-card">
        <template #header>
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex items-center gap-2">
              <span class="flex h-6 w-6 items-center justify-center rounded-lg bg-accent-soft text-accent-soft-foreground">
                <MagpieIcon name="network" :size="13" />
              </span>
              <h2 class="text-[13.5px] font-semibold text-foreground">1系统教务公告</h2>
              <HBadge
                v-if="jwNoticesEnvelope?.data && jwNoticesEnvelope.data.length > 0"
                color="primary"
                size="sm"
              >
                {{ jwNoticesEnvelope.data.length }}
              </HBadge>
            </div>

            <div class="flex items-center gap-2">
              <form
                v-if="auth.isAuthenticated.value"
                class="flex items-center gap-1.5"
                @submit.prevent="loadJwNotices()"
              >
                <div class="relative">
                  <MagpieIcon
                    name="search"
                    :size="12"
                    class="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-muted"
                  />
                  <input
                    v-model="jwNoticeSearch"
                    type="text"
                    aria-label="搜索1系统教务公告"
                    data-testid="jw-notices-search-input"
                    placeholder="筛选标题..."
                    class="h-7 w-44 rounded-full bg-surface-secondary pl-7 pr-3 text-xs text-foreground placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/45"
                  />
                </div>
                <HButton type="submit" variant="bordered" size="sm" :loading="jwNoticesLoading">
                  <MagpieIcon name="sync" :size="12" />
                </HButton>
              </form>
              <a
                href="https://1.tongji.edu.cn/myAnnouncement"
                target="_blank"
                rel="noopener noreferrer"
                aria-label="打开1系统公告页"
                class="inline-flex h-7 w-7 items-center justify-center rounded-full text-muted hover:bg-default hover:text-foreground"
              >
                <MagpieIcon name="open" :size="13" />
              </a>
            </div>
          </div>
        </template>

        <CampusStateGate
          :envelope="jwNoticesEnvelope"
          :loading="jwNoticesLoading"
          :error="null"
          empty-title="登录查看 1系统教务公告"
          @retry="loadJwNotices()"
        >
          <div
            v-if="jwNoticesEnvelope?.data && jwNoticesEnvelope.data.length > 0"
            class="divide-y divide-[var(--hud-hairline)]"
          >
            <div
              v-for="item in jwNoticesEnvelope.data.slice(0, 20)"
              :key="item.id"
              data-testid="jw-notice-row"
              class="py-2.5 first:pt-0 last:pb-0"
            >
              <div class="flex items-center justify-between gap-3">
                <button
                  type="button"
                  class="flex min-w-0 flex-1 items-center gap-2 text-left cursor-pointer group"
                  @click="toggleJwNoticeDetail(item)"
                >
                  <MagpieIcon
                    name="chev-right"
                    :size="12"
                    :class="[
                      'text-muted transition-transform duration-150',
                      expandedNoticeId === item.id ? 'rotate-90' : '',
                    ]"
                  />
                  <span class="truncate text-[13px] font-medium text-foreground group-hover:text-accent-soft-foreground">
                    {{ item.title }}
                  </span>
                </button>

                <div class="flex shrink-0 items-center gap-2">
                  <span v-if="item.publishedAt" class="text-[11px] text-muted hud-tabular">
                    {{ item.publishedAt }}
                  </span>
                  <button
                    type="button"
                    aria-label="问助手解读该公告"
                    title="问助手"
                    class="flex h-6 w-6 items-center justify-center rounded-full text-muted hover:bg-accent-soft hover:text-accent-soft-foreground cursor-pointer"
                    @click="jumpToAssistant(`请帮我总结 1系统教务公告「${item.title}」的关键时间与要求`)"
                  >
                    <MagpieIcon name="sessions" :size="12" />
                  </button>
                </div>
              </div>

              <!-- Expanded Notice Detail -->
              <Transition name="hud-reveal">
                <div
                  v-if="expandedNoticeId === item.id"
                  data-testid="jw-notice-detail"
                  class="mt-2.5 ml-5 rounded-2xl bg-surface-secondary p-3.5 text-xs space-y-2"
                >
                  <HSkeleton v-if="noticeDetailLoadingId === item.id" :lines="3" />
                  <p v-else-if="noticeDetailError" class="text-danger-soft-foreground">
                    {{ noticeDetailError }}
                  </p>
                  <template v-else-if="noticeDetailCache[item.id]">
                    <p class="whitespace-pre-wrap leading-relaxed text-foreground">
                      {{ noticeDetailCache[item.id]?.body || "无正文文本" }}
                    </p>
                    <div
                      v-if="(noticeDetailCache[item.id]?.links.length ?? 0) > 0"
                      class="flex flex-wrap gap-2 pt-1"
                    >
                      <a
                        v-for="(lnk, lIdx) in noticeDetailCache[item.id]?.links"
                        :key="`lnk-${lIdx}`"
                        :href="lnk.url"
                        target="_blank"
                        rel="noopener noreferrer"
                        class="inline-flex items-center gap-1 rounded-full bg-accent-soft px-2.5 py-1 text-[11px] font-medium text-accent-soft-foreground hover:underline"
                      >
                        <span>{{ lnk.title }}</span>
                        <MagpieIcon name="open" :size="10" />
                      </a>
                    </div>
                    <div
                      v-if="(noticeDetailCache[item.id]?.attachments.length ?? 0) > 0"
                      class="flex flex-wrap gap-1.5 pt-1"
                    >
                      <HBadge
                        v-for="(att, aIdx) in noticeDetailCache[item.id]?.attachments"
                        :key="`att-${aIdx}`"
                        color="default"
                        size="sm"
                      >
                        <MagpieIcon name="doc" :size="10" />
                        {{ att }}
                      </HBadge>
                    </div>
                  </template>
                </div>
              </Transition>
            </div>
          </div>

          <p v-else class="text-xs text-muted">暂无 1系统教务公告</p>
        </CampusStateGate>
      </HCard>

      <!-- 部门公开通知 + 校内已核实讲座公告 -->
      <div class="grid grid-cols-1 gap-4 lg:grid-cols-2 items-start">
        <!-- 校内已核实公告与讲座 (Knowledge Base DES-04 / BR-09) -->
        <HCard data-testid="verified-announcements-card">
          <template #header>
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div class="flex items-center gap-2">
                <span class="flex h-6 w-6 items-center justify-center rounded-lg bg-[var(--hud-rose-tint)] text-[var(--hud-rose-text)]">
                  <MagpieIcon name="doc" :size="13" />
                </span>
                <h2 class="text-[13.5px] font-semibold text-foreground">校内讲座与公告</h2>
                <HBadge color="default" size="sm">{{ publicEntries.length }}</HBadge>
              </div>

              <div class="flex flex-wrap gap-1">
                <HChip :selected="selectedScene === 'all'" @click="selectedScene = 'all'">
                  全部
                </HChip>
                <HChip
                  v-for="scene in SCENE_CODES"
                  :key="scene"
                  :selected="selectedScene === scene"
                  @click="selectedScene = scene"
                >
                  {{ SCENE_LABELS[scene] }}
                </HChip>
              </div>
            </div>
          </template>

          <HSkeleton v-if="publicEntriesLoading" :lines="4" />
          <p v-else-if="publicEntriesError" class="text-xs text-danger-soft-foreground">
            {{ publicEntriesError }}
          </p>
          <div v-else-if="publicEntries.length > 0" class="space-y-2.5">
            <div
              v-for="entry in publicEntries"
              :key="entry.entryId"
              class="rounded-2xl bg-surface-secondary p-3.5 space-y-2"
            >
              <div class="flex flex-wrap items-center justify-between gap-2">
                <div class="flex flex-wrap items-center gap-1.5">
                  <HBadge color="primary" size="sm">{{ SCENE_LABELS[entry.scene] }}</HBadge>
                  <HBadge
                    v-if="entry.kind === 'pending_change'"
                    color="warning"
                    size="sm"
                    dot
                  >
                    {{ entry.pendingFields.includes("location") ? "地点待核实" : "变更待核实" }}
                  </HBadge>
                </div>

                <a
                  :href="entry.sourceUrl"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="inline-flex items-center gap-1 text-[11px] text-muted hover:text-foreground"
                >
                  <span>原文</span>
                  <MagpieIcon name="open" :size="11" />
                </a>
              </div>

              <p class="text-[13px] font-semibold text-foreground">{{ entry.title }}</p>

              <p
                v-if="entry.kind === 'pending_change'"
                class="rounded-xl bg-warning-soft px-2.5 py-1.5 text-[11.5px] text-warning-soft-foreground"
              >
                {{ entry.pendingNotice }}
              </p>

              <div class="flex flex-wrap items-center justify-between gap-2 text-[11.5px] text-muted">
                <div class="flex flex-wrap items-center gap-3 hud-tabular">
                  <span v-if="entry.confirmedTime">{{ entry.confirmedTime }}</span>
                  <span v-if="entry.kind === 'published' && entry.confirmedLocation">
                    {{ entry.confirmedLocation }}
                  </span>
                </div>

                <button
                  type="button"
                  class="inline-flex items-center gap-1 font-medium text-accent-soft-foreground hover:underline cursor-pointer"
                  @click="jumpToAssistant(`请介绍「${entry.title}」的最新时间、地点和参与方式`)"
                >
                  <MagpieIcon name="sessions" :size="11" />
                  <span>就此公告问助手</span>
                </button>
              </div>
            </div>
          </div>
          <p v-else class="text-xs text-muted">暂无条目</p>
        </HCard>

        <!-- 各学院/部门公开通知检索 -->
        <HCard data-testid="dept-notices-card">
          <template #header>
            <div class="flex items-center justify-between gap-2">
              <div class="flex items-center gap-2">
                <span class="flex h-6 w-6 items-center justify-center rounded-lg bg-[var(--hud-cyan-tint)] text-[var(--hud-cyan-text)]">
                  <MagpieIcon name="search" :size="13" />
                </span>
                <h2 class="text-[13.5px] font-semibold text-foreground">部门公开通知</h2>
              </div>
              <a
                href="https://bksy.tongji.edu.cn"
                target="_blank"
                rel="noopener noreferrer"
                aria-label="打开本科生院"
                class="inline-flex h-6 w-6 items-center justify-center rounded-full text-muted hover:bg-default hover:text-foreground"
              >
                <MagpieIcon name="open" :size="12" />
              </a>
            </div>
          </template>

          <div class="space-y-3">
            <form class="flex items-center gap-2" @submit.prevent="handlePublicNoticeSearch()">
              <div class="relative flex-1">
                <MagpieIcon
                  name="search"
                  :size="12"
                  class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted"
                />
                <input
                  v-model="noticeKeyword"
                  type="text"
                  aria-label="检索校内部门通知"
                  placeholder="转专业 / 选课 / 奖学金..."
                  class="h-8 w-full rounded-full bg-surface-secondary pl-8 pr-3 text-xs text-foreground placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/45"
                />
              </div>
              <HButton type="submit" variant="solid" color="primary" size="sm" :loading="publicNoticesLoading">
                检索
              </HButton>
            </form>

            <div class="flex flex-wrap gap-1.5">
              <HChip
                v-for="src in PUBLIC_NOTICE_SOURCES"
                :key="src.id"
                :selected="publicNoticeSource === src.id && noticeKeyword.trim().length === 0"
                @click="handleSelectPublicNoticeSource(src.id)"
              >
                {{ src.label }}
              </HChip>
            </div>

            <HSkeleton v-if="publicNoticesLoading" :lines="4" />

            <ul
              v-else-if="publicNoticesEnvelope?.data && publicNoticesEnvelope.data.length > 0"
              class="divide-y divide-[var(--hud-hairline)] rounded-2xl bg-surface-secondary"
            >
              <li
                v-for="(item, idx) in publicNoticesEnvelope.data.slice(0, 12)"
                :key="`pub-notice-${idx}`"
                class="flex items-center justify-between gap-2 px-3.5 py-2.5 text-xs"
              >
                <div class="min-w-0 flex-1">
                  <p class="truncate font-medium text-foreground">{{ item.title }}</p>
                  <div class="mt-0.5 flex items-center gap-2 text-[11px] text-muted hud-tabular">
                    <span v-if="item.department">{{ item.department }}</span>
                    <span v-if="item.publishedAt">{{ item.publishedAt }}</span>
                  </div>
                </div>
                <a
                  v-if="item.url"
                  :href="item.url"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-muted hover:bg-default hover:text-foreground"
                >
                  <MagpieIcon name="open" :size="12" />
                </a>
              </li>
            </ul>
          </div>
        </HCard>
      </div>
    </div>

    <!-- TAB 2: 培养方案、考试日程与成绩学分 -->
    <div v-else-if="activeTab === 'curriculum'" key="tab-curriculum" class="space-y-5">
      <HCard v-if="!auth.isAuthenticated.value" data-testid="curriculum-auth-gate">
        <template #header>
          <div class="flex items-center gap-2">
            <span class="flex h-6 w-6 items-center justify-center rounded-lg bg-[var(--hud-purple-tint)] text-[var(--hud-purple-text)]">
              <MagpieIcon name="rules" :size="13" />
            </span>
            <h2 class="text-[13.5px] font-semibold text-foreground">培养方案 · 考试 · 成绩</h2>
          </div>
        </template>
        <CampusStateGate
          :envelope="schemesEnvelope"
          :loading="false"
          :error="null"
          empty-title="登录查看培养方案、考试安排与成绩单"
          @retry="loadCurriculumTab()"
        />
      </HCard>

      <template v-else>
      <!-- 培养方案 -->
      <HCard data-testid="jw-schemes-card">
        <template #header>
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex items-center gap-2">
              <span class="flex h-6 w-6 items-center justify-center rounded-lg bg-[var(--hud-purple-tint)] text-[var(--hud-purple-text)]">
                <MagpieIcon name="rules" :size="13" />
              </span>
              <h2 class="text-[13.5px] font-semibold text-foreground">我的培养方案</h2>
            </div>

            <div class="flex items-center gap-2">
              <HButton
                v-if="auth.isAuthenticated.value"
                variant="bordered"
                size="sm"
                :loading="schemesLoading"
                @click="loadCurriculumTab()"
              >
                <MagpieIcon name="sync" :size="12" />
                刷新
              </HButton>
              <a
                href="https://1.tongji.edu.cn/myBclCultureScheme"
                target="_blank"
                rel="noopener noreferrer"
                aria-label="打开1系统培养方案"
                class="inline-flex h-7 w-7 items-center justify-center rounded-full text-muted hover:bg-default hover:text-foreground"
              >
                <MagpieIcon name="open" :size="13" />
              </a>
            </div>
          </div>
        </template>

        <CampusStateGate
          :envelope="schemesEnvelope"
          :loading="schemesLoading"
          :error="null"
          empty-title="登录查看个人培养方案"
          @retry="loadCurriculumTab()"
        >
          <div v-if="schemesEnvelope?.data && schemesEnvelope.data.length > 0" class="space-y-4">
            <div class="flex flex-wrap items-center gap-2">
              <button
                v-for="scheme in schemesEnvelope.data"
                :key="scheme.id"
                type="button"
                data-testid="jw-scheme-btn"
                :class="[
                  'inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-medium transition-colors cursor-pointer',
                  selectedSchemeId === scheme.id
                    ? 'bg-accent text-accent-foreground'
                    : 'bg-surface-secondary text-foreground hover:bg-surface-hover',
                ]"
                @click="loadSchemeDetail(scheme.id)"
              >
                <span>{{ scheme.name }}</span>
                <span v-if="scheme.grade" class="opacity-75 hud-tabular">{{ scheme.grade }}</span>
              </button>

              <HButton
                v-if="selectedSchemeId !== null && activeSchemeDetail === null"
                variant="flat"
                color="primary"
                size="sm"
                data-testid="load-scheme-detail-btn"
                :loading="schemeDetailLoading"
                @click="loadSchemeDetail(selectedSchemeId)"
              >
                展开章节与学分表
              </HButton>
            </div>

            <HSkeleton v-if="schemeDetailLoading" :lines="5" />

            <p v-else-if="schemeDetailError" class="text-xs text-danger-soft-foreground">
              {{ schemeDetailError }}
            </p>

            <div
              v-else-if="activeSchemeDetail !== null"
              data-testid="jw-scheme-detail"
              class="space-y-3"
            >
              <!-- Chapter selector pills -->
              <div class="flex flex-wrap gap-1.5">
                <HChip
                  v-for="(sec, sIdx) in activeSchemeDetail.sections"
                  :key="`chap-${sIdx}`"
                  :selected="activeChapterIndex === sIdx"
                  @click="activeChapterIndex = sIdx"
                >
                  {{ sec.title }}
                </HChip>
              </div>

              <!-- Selected chapter content & structured tables -->
              <Transition name="hud-reveal" mode="out-in">
                <div
                  v-if="activeSchemeChapter !== null"
                  :key="`chapter-${activeChapterIndex}`"
                  class="rounded-2xl bg-surface-secondary p-4 space-y-3"
                >
                <div class="flex items-center justify-between gap-2">
                  <h3 class="text-[13px] font-semibold text-foreground">
                    {{ activeSchemeChapter.title }}
                  </h3>
                  <button
                    type="button"
                    class="inline-flex items-center gap-1 text-[11.5px] font-medium text-accent-soft-foreground hover:underline cursor-pointer"
                    @click="
                      jumpToAssistant(
                        `结合我的培养方案「${activeSchemeDetail.name}」的「${activeSchemeChapter.title}」章节，帮我梳理学分要求与必修课`,
                      )
                    "
                  >
                    <MagpieIcon name="sessions" :size="11" />
                    <span>问助手</span>
                  </button>
                </div>

                <p
                  v-if="activeSchemeChapter.body.length > 0"
                  class="whitespace-pre-wrap text-xs leading-relaxed text-muted"
                >
                  {{ activeSchemeChapter.body }}
                </p>

                <div
                  v-for="(tbl, tIdx) in activeSchemeChapter.tables"
                  :key="`tbl-${tIdx}`"
                  class="overflow-x-auto rounded-xl bg-surface"
                >
                  <table class="w-full text-left text-xs">
                    <thead>
                      <tr class="border-b border-[var(--hud-hairline)] text-[11px] text-muted">
                        <th
                          v-for="col in tbl.columns"
                          :key="col"
                          class="px-3 py-2 font-medium whitespace-nowrap"
                        >
                          {{ col }}
                        </th>
                      </tr>
                    </thead>
                    <tbody class="divide-y divide-[var(--hud-hairline)]">
                      <tr v-for="(row, rIdx) in tbl.rows.slice(0, 60)" :key="`r-${rIdx}`">
                        <template v-if="row['分类'] && Object.keys(row).length <= 2">
                          <td
                            :colspan="Math.max(1, tbl.columns.length)"
                            class="bg-accent-soft/50 px-3 py-1.5 font-semibold text-foreground"
                          >
                            {{ row["分类"] }}
                            <span v-if="row['说明']" class="ml-2 font-normal text-muted">
                              {{ row["说明"] }}
                            </span>
                          </td>
                        </template>
                        <template v-else>
                          <td
                            v-for="col in tbl.columns"
                            :key="`${rIdx}-${col}`"
                            class="px-3 py-2 text-foreground hud-tabular"
                          >
                            {{ row[col] ?? "-" }}
                          </td>
                        </template>
                      </tr>
                    </tbody>
                  </table>
                </div>
                </div>
              </Transition>
            </div>
          </div>

          <p v-else class="text-xs text-muted">暂无培养方案</p>
        </CampusStateGate>
      </HCard>

      <!-- 考试日程 -->
      <HCard data-testid="jw-exams-card">
        <template #header>
          <div class="flex items-center gap-2">
            <span class="flex h-6 w-6 items-center justify-center rounded-lg bg-[var(--hud-amber-tint)] text-[var(--hud-amber-text)]">
              <MagpieIcon name="clock" :size="13" />
            </span>
            <h2 class="text-[13.5px] font-semibold text-foreground">考试安排</h2>
          </div>
        </template>

        <CampusStateGate
          :envelope="examsEnvelope"
          :loading="examsLoading"
          :error="null"
          empty-title="登录查看考试安排"
          @retry="loadCurriculumTab()"
        >
          <div
            v-if="examsEnvelope?.data && examsEnvelope.data.length > 0"
            class="overflow-x-auto rounded-2xl bg-surface-secondary"
          >
            <table class="w-full text-left text-xs">
              <thead>
                <tr class="border-b border-[var(--hud-hairline)] text-[11px] text-muted">
                  <th class="px-3.5 py-2.5 font-medium">课程</th>
                  <th class="px-3.5 py-2.5 font-medium">时间</th>
                  <th class="px-3.5 py-2.5 font-medium">考场</th>
                  <th class="px-3.5 py-2.5 font-medium">座位</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-[var(--hud-hairline)]">
                <tr v-for="(exam, eIdx) in examsEnvelope.data" :key="`exam-${eIdx}`">
                  <td class="px-3.5 py-2.5 font-medium text-foreground">{{ exam.courseName }}</td>
                  <td class="px-3.5 py-2.5 text-muted hud-tabular">{{ exam.examTime ?? "-" }}</td>
                  <td class="px-3.5 py-2.5 text-foreground">{{ exam.location ?? "-" }}</td>
                  <td class="px-3.5 py-2.5 text-muted hud-tabular">{{ exam.seat ?? "-" }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <p v-else class="text-xs text-muted">当前无待考安排</p>
        </CampusStateGate>
      </HCard>

      <!-- 成绩单与学分进度 -->
      <HCard data-testid="academics-card">
        <template #header>
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex items-center gap-2">
              <span class="flex h-6 w-6 items-center justify-center rounded-lg bg-[var(--hud-teal-tint)] text-[var(--hud-teal-text)]">
                <MagpieIcon name="gauge" :size="13" />
              </span>
              <h2 class="text-[13.5px] font-semibold text-foreground">成绩与学分</h2>
            </div>

            <div class="flex items-center gap-2">
              <HButton
                data-testid="toggle-grade-privacy"
                variant="bordered"
                color="default"
                size="sm"
                @click="gradesMasked = !gradesMasked"
              >
                <MagpieIcon :name="gradesMasked ? 'eye' : 'eye-off'" :size="13" />
                <span>{{ gradesMasked ? "显示成绩" : "隐私打码" }}</span>
              </HButton>
            </div>
          </div>
        </template>

        <CampusStateGate
          :envelope="academicsEnvelope"
          :loading="academicsLoading"
          :error="academicsError"
          empty-title="登录查看成绩与学分"
          @retry="loadCurriculumTab()"
        >
          <p v-if="academicsError" class="mb-3 text-xs text-danger-soft-foreground">
            {{ academicsError }}
          </p>

          <div v-if="academicsEnvelope?.data" class="space-y-4">
            <div class="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div class="rounded-2xl bg-surface-secondary p-3.5">
                <p class="text-[11px] text-muted">绩点 (GPA)</p>
                <p
                  data-testid="gpa-value"
                  :class="[
                    'mt-1 text-2xl font-bold text-foreground hud-tabular transition-all',
                    gradesMasked ? 'privacy-blur select-none' : '',
                  ]"
                >
                  {{ academicsEnvelope.data.gpa ?? "--" }}
                </p>
              </div>
              <div class="rounded-2xl bg-surface-secondary p-3.5">
                <p class="text-[11px] text-muted">已获学分</p>
                <p class="mt-1 text-2xl font-bold text-foreground hud-tabular">
                  {{ academicsEnvelope.data.earnedCredits ?? "--" }}
                </p>
              </div>
              <div class="rounded-2xl bg-surface-secondary p-3.5">
                <p class="text-[11px] text-muted">已出分课程</p>
                <p class="mt-1 text-2xl font-bold text-foreground hud-tabular">
                  {{ academicsEnvelope.data.grades.length }}
                </p>
              </div>
            </div>

            <div
              v-if="academicsEnvelope.data.creditMetrics.length > 0"
              class="grid grid-cols-2 gap-2.5 sm:grid-cols-4"
            >
              <div
                v-for="metric in academicsEnvelope.data.creditMetrics"
                :key="metric.label"
                class="rounded-2xl bg-surface-secondary px-3 py-2.5"
              >
                <p class="truncate text-[11px] text-muted">{{ metric.label }}</p>
                <p class="mt-0.5 text-sm font-semibold text-foreground hud-tabular">
                  {{ metric.value }}
                </p>
              </div>
            </div>

            <div
              v-if="academicsEnvelope.data.grades.length > 0"
              class="overflow-x-auto rounded-2xl bg-surface-secondary"
            >
              <table class="w-full text-left text-xs">
                <thead>
                  <tr class="border-b border-[var(--hud-hairline)] text-[11px] text-muted">
                    <th class="px-3.5 py-2.5 font-medium">课程</th>
                    <th class="px-3.5 py-2.5 font-medium">学期</th>
                    <th class="px-3.5 py-2.5 font-medium">学分</th>
                    <th class="px-3.5 py-2.5 font-medium">成绩</th>
                    <th class="px-3.5 py-2.5 font-medium">绩点</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-[var(--hud-hairline)]">
                  <tr
                    v-for="(grade, idx) in academicsEnvelope.data.grades.slice(0, 30)"
                    :key="`${grade.courseName}-${idx}`"
                  >
                    <td class="px-3.5 py-2.5 font-medium text-foreground">{{ grade.courseName }}</td>
                    <td class="px-3.5 py-2.5 text-muted hud-tabular">{{ grade.semester ?? "-" }}</td>
                    <td class="px-3.5 py-2.5 text-muted hud-tabular">{{ grade.credit ?? "-" }}</td>
                    <td class="px-3.5 py-2.5">
                      <span
                        data-testid="grade-score-cell"
                        :class="[
                          'font-semibold text-foreground hud-tabular transition-all',
                          gradesMasked ? 'privacy-blur select-none' : '',
                        ]"
                      >
                        {{ grade.score }}
                      </span>
                    </td>
                    <td class="px-3.5 py-2.5">
                      <span
                        :class="[
                          'text-muted hud-tabular transition-all',
                          gradesMasked ? 'privacy-blur select-none' : '',
                        ]"
                      >
                        {{ grade.gradePoint ?? "-" }}
                      </span>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </CampusStateGate>
      </HCard>
      </template>
    </div>

    <!-- TAB 3: 班车·教室·场馆 + 校医院 -->
    <div v-else-if="activeTab === 'life'" key="tab-life" class="space-y-4">
      <CampusLifeQuickCards @ask-assistant="handleQuickAsk" />

      <HCard v-if="overviewEnvelope?.data">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div class="flex items-start gap-2.5 min-w-0">
            <MagpieIcon name="info" :size="14" class="mt-0.5 text-muted" />
            <div class="min-w-0">
              <h3 class="text-[13px] font-semibold text-foreground">校医院</h3>
              <p class="mt-0.5 text-xs text-muted line-clamp-2">
                {{ overviewEnvelope.data.clinicGuide }}
              </p>
            </div>
          </div>
          <a
            href="https://hospital.tongji.edu.cn/"
            target="_blank"
            rel="noopener noreferrer"
            class="inline-flex shrink-0 items-center gap-1 text-xs font-medium text-accent-soft-foreground hover:underline"
          >
            <span>官网</span>
            <MagpieIcon name="open" :size="11" />
          </a>
        </div>
      </HCard>
    </div>

    <!-- TAB 4: 图书馆（开放时段 + 馆藏检索 + 余座与借阅） -->
    <div v-else-if="activeTab === 'library'" key="tab-library" class="space-y-4">
      <div v-if="overviewEnvelope?.data" class="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div class="rounded-[18px] bg-surface p-4">
          <div class="flex items-center gap-1.5 text-[11.5px] text-muted">
            <MagpieIcon name="clock" :size="12" />
            <span>四平图书馆</span>
          </div>
          <p class="mt-1 text-xs font-medium text-foreground">
            {{ overviewEnvelope.data.libraryHoursSiping }}
          </p>
        </div>
        <div class="rounded-[18px] bg-surface p-4">
          <div class="flex items-center gap-1.5 text-[11.5px] text-muted">
            <MagpieIcon name="clock" :size="12" />
            <span>嘉定图书馆</span>
          </div>
          <p class="mt-1 text-xs font-medium text-foreground">
            {{ overviewEnvelope.data.libraryHoursJiading }}
          </p>
        </div>
      </div>

      <div class="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <!-- 馆藏直查 -->
        <HCard>
          <template #header>
            <div class="flex items-center gap-2">
              <span class="flex h-6 w-6 items-center justify-center rounded-lg bg-[var(--hud-teal-tint)] text-[var(--hud-teal-text)]">
                <MagpieIcon name="library" :size="13" />
              </span>
              <h2 class="text-[13.5px] font-semibold text-foreground">馆藏检索</h2>
            </div>
          </template>

          <div class="space-y-3">
            <form class="flex items-center gap-2" @submit.prevent="handleBookSearch()">
              <div class="relative flex-1">
                <MagpieIcon
                  name="search"
                  :size="12"
                  class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted"
                />
                <input
                  v-model="bookKeyword"
                  type="text"
                  aria-label="检索同济馆藏图书"
                  placeholder="书名 / 作者 / 索书号..."
                  class="h-8 w-full rounded-full bg-surface-secondary pl-8 pr-3 text-xs text-foreground placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/45"
                />
              </div>
              <HButton type="submit" variant="solid" color="primary" size="sm" :loading="bookSearchLoading">
                搜索
              </HButton>
            </form>

            <div class="flex flex-wrap gap-1.5">
              <HChip
                v-for="kw in QUICK_BOOKS"
                :key="kw"
                :selected="bookKeyword === kw"
                @click="
                  bookKeyword = kw;
                  handleBookSearch();
                "
              >
                {{ kw }}
              </HChip>
            </div>

            <p v-if="bookSearchError" class="text-xs text-danger-soft-foreground">{{ bookSearchError }}</p>
            <HSkeleton v-else-if="bookSearchLoading" :lines="4" />

            <ul
              v-else-if="bookResultsEnvelope?.data && bookResultsEnvelope.data.length > 0"
              class="divide-y divide-[var(--hud-hairline)] rounded-2xl bg-surface-secondary"
            >
              <li
                v-for="(book, idx) in bookResultsEnvelope.data.slice(0, 8)"
                :key="`book-${idx}`"
                class="px-3.5 py-2.5 text-xs space-y-1"
              >
                <div class="flex items-center justify-between gap-2">
                  <span class="font-semibold text-foreground">{{ book.title }}</span>
                  <HBadge v-if="book.availability" color="success" size="sm">
                    {{ book.availability }}
                  </HBadge>
                </div>
                <p class="text-[11px] text-muted hud-tabular">
                  <span v-if="book.author">{{ book.author }}</span>
                  <span v-if="book.callNumber" class="ml-2 font-mono">{{ book.callNumber }}</span>
                  <span v-if="book.location" class="ml-2">{{ book.location }}</span>
                </p>
              </li>
            </ul>
          </div>
        </HCard>

        <!-- 余座与个人借阅 -->
        <HCard>
          <template #header>
            <div class="flex items-center justify-between gap-2">
              <div class="flex items-center gap-2">
                <span class="flex h-6 w-6 items-center justify-center rounded-lg bg-[var(--hud-cyan-tint)] text-[var(--hud-cyan-text)]">
                  <MagpieIcon name="cube" :size="13" />
                </span>
                <h2 class="text-[13.5px] font-semibold text-foreground">余座与借阅</h2>
              </div>
              <HButton
                v-if="auth.isAuthenticated.value"
                variant="ghost"
                size="sm"
                :loading="librarySeatsLoading"
                @click="loadLibrarySeats()"
              >
                <MagpieIcon name="sync" :size="12" />
              </HButton>
            </div>
          </template>

          <CampusStateGate
            :envelope="librarySeatsEnvelope"
            :loading="librarySeatsLoading"
            :error="null"
            empty-title="登录查看图书馆余座与借阅"
            @retry="loadLibrarySeats()"
          >
            <div v-if="librarySeatsEnvelope?.data" class="space-y-3">
              <div
                v-if="librarySeatsEnvelope.data.areas.length > 0"
                class="grid grid-cols-1 gap-2 sm:grid-cols-2"
              >
                <div
                  v-for="area in librarySeatsEnvelope.data.areas.slice(0, 6)"
                  :key="area.name"
                  class="flex items-center justify-between rounded-2xl bg-surface-secondary px-3 py-2 text-xs"
                >
                  <span class="truncate font-medium text-foreground">{{ area.name }}</span>
                  <HBadge color="success" size="sm">{{ area.statusText }}</HBadge>
                </div>
              </div>

              <div v-if="librarySeatsEnvelope.data.loans.length > 0" class="space-y-1.5">
                <p class="text-[11px] font-medium text-muted">当前借阅</p>
                <ul class="divide-y divide-[var(--hud-hairline)] rounded-2xl bg-surface-secondary">
                  <li
                    v-for="(loan, idx) in librarySeatsEnvelope.data.loans"
                    :key="`loan-${idx}`"
                    class="flex items-center justify-between gap-2 px-3 py-2 text-xs"
                  >
                    <span class="truncate font-medium text-foreground">{{ loan.title }}</span>
                    <span v-if="loan.dueDate" class="shrink-0 text-[11px] text-muted hud-tabular">
                      {{ loan.dueDate }}
                    </span>
                  </li>
                </ul>
              </div>
            </div>
          </CampusStateGate>
        </HCard>
      </div>
    </div>

    <!-- TAB 5: 一网通办办事指南 + YourTJ 百科 + 选课对照 -->
    <div v-else-if="activeTab === 'guides'" key="tab-guides" class="space-y-4">
      <div class="grid grid-cols-1 gap-4 lg:grid-cols-2 items-start">
      <!-- 一网通办办事指南 -->
      <HCard>
        <template #header>
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-center gap-2">
              <span class="flex h-6 w-6 items-center justify-center rounded-lg bg-accent-soft text-accent-soft-foreground">
                <MagpieIcon name="info" :size="13" />
              </span>
              <h2 class="text-[13.5px] font-semibold text-foreground">一网通办办事指南</h2>
            </div>
            <a
              href="https://all.tongji.edu.cn/"
              target="_blank"
              rel="noopener noreferrer"
              class="inline-flex items-center gap-1 text-[11.5px] text-muted hover:text-foreground"
            >
              <span>all.tongji.edu.cn</span>
              <MagpieIcon name="open" :size="11" />
            </a>
          </div>
        </template>

        <div class="space-y-3">
          <form class="flex items-center gap-2" @submit.prevent="handleGuideSearch()">
            <div class="relative flex-1">
              <MagpieIcon
                name="search"
                :size="12"
                class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted"
              />
              <input
                v-model="guideKeyword"
                type="text"
                aria-label="检索办事指南"
                placeholder="成绩单 / 在读证明 / 请假..."
                class="h-8 w-full rounded-full bg-surface-secondary pl-8 pr-3 text-xs text-foreground placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/45"
              />
            </div>
            <HButton type="submit" variant="solid" color="primary" size="sm" :loading="guideSearchLoading">
              搜索
            </HButton>
          </form>

          <div class="flex flex-wrap gap-1.5">
            <HChip
              v-for="kw in QUICK_GUIDES"
              :key="kw"
              :selected="guideKeyword === kw"
              @click="handleGuideSearch(kw)"
            >
              {{ kw }}
            </HChip>
          </div>

          <HSkeleton v-if="guideSearchLoading" :lines="3" />
          <div
            v-else-if="guideResultsEnvelope?.data && guideResultsEnvelope.data.length > 0"
            class="space-y-2"
          >
            <div
              v-for="(guide, idx) in guideResultsEnvelope.data.slice(0, 6)"
              :key="`guide-${idx}`"
              class="rounded-2xl bg-surface-secondary p-3 text-xs space-y-1"
            >
              <div class="flex items-center justify-between gap-2">
                <span class="font-semibold text-foreground">{{ guide.title }}</span>
                <a
                  v-if="guide.url"
                  :href="guide.url"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="text-muted hover:text-foreground"
                >
                  <MagpieIcon name="open" :size="12" />
                </a>
              </div>
              <p v-if="guide.department" class="text-[11px] text-muted">{{ guide.department }}</p>
              <p v-if="guide.summary" class="line-clamp-2 text-muted">{{ guide.summary }}</p>
            </div>
          </div>
        </div>
      </HCard>

      <!-- YourTJ 校园百科 -->
      <HCard>
        <template #header>
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-center gap-2">
              <span class="flex h-6 w-6 items-center justify-center rounded-lg bg-[var(--hud-purple-tint)] text-[var(--hud-purple-text)]">
                <MagpieIcon name="library" :size="13" />
              </span>
              <h2 class="text-[13.5px] font-semibold text-foreground">校园百科</h2>
              <HBadge color="secondary" size="sm">社区经验 · YourTJ</HBadge>
            </div>
            <a
              href="https://f.yourtj.de/wiki"
              target="_blank"
              rel="noopener noreferrer"
              class="inline-flex items-center gap-1 text-[11.5px] text-muted hover:text-foreground"
            >
              <span>Wiki</span>
              <MagpieIcon name="open" :size="11" />
            </a>
          </div>
        </template>

        <div class="space-y-3">
          <form class="flex items-center gap-2" @submit.prevent="handleYourTjWikiSearch()">
            <div class="relative flex-1">
              <MagpieIcon
                name="search"
                :size="12"
                class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted"
              />
              <input
                v-model="yourtjWikiKeyword"
                type="text"
                aria-label="搜索 YourTJ 百科"
                placeholder="转专业 / 选课 / 四平..."
                class="h-8 w-full rounded-full bg-surface-secondary pl-8 pr-3 text-xs text-foreground placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/45"
              />
            </div>
            <HButton type="submit" variant="solid" color="primary" size="sm" :loading="yourtjWikiLoading">
              搜索
            </HButton>
          </form>

          <div class="flex flex-wrap gap-1.5">
            <HChip
              v-for="topic in QUICK_WIKI_TOPICS"
              :key="topic"
              :selected="yourtjWikiKeyword === topic"
              @click="handleYourTjWikiSearch(topic)"
            >
              {{ topic }}
            </HChip>
          </div>

          <p v-if="yourtjWikiError" class="text-xs text-danger-soft-foreground">
            {{ yourtjWikiError }}
          </p>
          <HSkeleton v-else-if="yourtjWikiLoading" :lines="3" />

          <div
            v-else-if="yourtjWikiEnvelope?.data && yourtjWikiEnvelope.data.length > 0"
            class="space-y-2"
          >
            <div
              v-for="(wiki, idx) in yourtjWikiEnvelope.data.slice(0, 6)"
              :key="`wiki-${idx}`"
              class="rounded-2xl bg-surface-secondary p-3 text-xs space-y-1"
            >
              <div class="flex items-center justify-between gap-2">
                <span class="font-semibold text-foreground">{{ wiki.title }}</span>
                <a
                  v-if="wiki.url"
                  :href="wiki.url"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="text-muted hover:text-foreground"
                >
                  <MagpieIcon name="open" :size="12" />
                </a>
              </div>
              <p v-if="wiki.snippet" class="line-clamp-2 text-muted">{{ wiki.snippet }}</p>
            </div>
          </div>
        </div>
      </HCard>
      </div>

      <!-- 选课口碑与 PK 排课对照 -->
      <CourseDecisionExplorer @ask-assistant="handleQuickAsk" />
    </div>
    </Transition>
  </section>
</template>
