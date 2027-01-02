<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from "vue";

import {
  type CourseExploreData,
  type CoursePkSection,
  type TongjiCampus,
  DEFAULT_YOURTJ_COMMUNITY_NOTICE,
  exploreCampusCourses,
} from "../../api/campus_deep";
import { postNativeHudMessage } from "../../composables/useHudTheme";
import { isSafeExternalUrl } from "../../utils/campusFormat";
import { parseCoursePreferences, recommendCourses } from "../../utils/courseRecommendations";
import HButton from "../ui/HButton.vue";
import HSkeleton from "../ui/HSkeleton.vue";
import MagpieIcon from "../ui/MagpieIcon.vue";

const props = withDefaults(defineProps<{ initialQuery?: string; autoLoad?: boolean }>(), {
  initialQuery: "",
  autoLoad: false,
});

const topics = ["数据结构", "机器学习", "同济通识", "体育"] as const;
const query = ref(props.initialQuery);
const searched = ref("");
const data = ref<CourseExploreData | null>(null);
const selectedIndex = ref(0);
const campus = ref<"" | TongjiCampus>("");
const loading = ref(false);
const error = ref("");
const partial = ref(false);
const list = ref<HTMLElement | null>(null);
let request: AbortController | undefined;

const recommendations = ref<Awaited<ReturnType<typeof recommendCourses>> | null>(null);
const courses = computed(() => recommendations.value?.ranked.map(row => row.course) ?? data.value?.courses ?? []);
const selected = computed(() => courses.value[selectedIndex.value]);
const match = computed(() => recommendations.value?.ranked[selectedIndex.value]);
const scheduleList = ref<HTMLElement | null>(null);
const detail = ref<{
  code: string;
  title: string;
  catalog: { campus: "" | TongjiCampus; scrollTop: number };
} | null>(null);
const classes = ref<readonly CoursePkSection[]>([]);
const reading = ref(false);
const readError = ref(false);
let detailRequest: AbortController | undefined;
const sections = computed(() => detail.value ? classes.value : data.value?.pkSections ?? []);
const campuses = computed(() => [...new Set(sections.value.flatMap(section => section.campuses ?? []))]);
const filtered = computed(() => {
  const filter = campus.value;
  return filter ? sections.value.filter(section => section.campuses?.includes(filter)) : sections.value;
});
const otherTeachers = computed(() => {
  const current = selected.value;
  if (!current) return [];
  return courses.value.flatMap((course, index) => {
    if (index === selectedIndex.value || !course.teacher || course.teacher === current.teacher) return [];
    if (course.title !== current.title || (course.code && current.code && course.code !== current.code)) return [];
    return [{ course, index }];
  });
});

async function search(term = query.value): Promise<void> {
  const text = term.trim();
  if (!text) return;
  closeClasses();
  request?.abort();
  const controller = new AbortController();
  request = controller;
  query.value = text;
  searched.value = text;
  loading.value = true;
  error.value = "";
  try {
    const prefs = parseCoursePreferences(text);
    const keyword = prefs ? prefs.keyword || data.value?.query || "通识" : text;
    const result = await exploreCampusCourses(keyword, { signal: controller.signal });
    if (controller.signal.aborted) return;
    if (!result.ok || !result.value.data || !["ok", "partial"].includes(result.value.status)) {
      error.value = "暂时无法读取 YourTJ 课程";
      return;
    }
    const ranked = prefs ? await recommendCourses(result.value.data, prefs, controller.signal) : null;
    if (controller.signal.aborted) return;
    recommendations.value = ranked;
    data.value = result.value.data;
    partial.value = result.value.status === "partial";
    campus.value = "";
    selectedIndex.value = 0;
    if (list.value) list.value.scrollTop = 0;
  } catch {
    if (!controller.signal.aborted) error.value = "检索失败，请检查网络连接";
  } finally {
    if (!controller.signal.aborted) loading.value = false;
  }
}

function closeClasses(): void {
  if (!detail.value) return;
  const { catalog } = detail.value;
  detailRequest?.abort();
  detail.value = null;
  campus.value = catalog.campus;
  reading.value = false;
  readError.value = false;
  void nextTick(() => {
    if (scheduleList.value) scheduleList.value.scrollTop = catalog.scrollTop;
  });
}

async function readClasses(code: string, title: string): Promise<void> {
  detailRequest?.abort();
  const catalog = detail.value?.catalog ?? { campus: campus.value, scrollTop: scheduleList.value?.scrollTop ?? 0 };
  detail.value = { code, title, catalog };
  campus.value = "";
  readError.value = false;
  classes.value = [];
  reading.value = true;
  const controller = new AbortController();
  detailRequest = controller;
  const result = await exploreCampusCourses(code, { sections: true, signal: controller.signal }).catch(() => null);
  if (controller.signal.aborted) return;
  reading.value = false;
  if (result?.ok && result.value.data && ["ok", "partial"].includes(result.value.status)) {
    classes.value = result.value.data.pkSections;
  } else {
    readError.value = true;
  }
}

function select(index: number): void {
  if (selectedIndex.value !== index) closeClasses();
  selectedIndex.value = index;
}

function openExternal(event: MouseEvent, url: string): void {
  if (postNativeHudMessage({ action: "openExternal", url })) event.preventDefault();
}

onMounted(() => { if (props.autoLoad) void search(); });
onUnmounted(() => {
  request?.abort();
  detailRequest?.abort();
});
</script>

<template>
  <div class="pt-split course-grid" data-testid="course-panel">
    <section class="pt-panel">
      <header class="pt-head">
        <h2>{{ recommendations ? "智能选课" : "课程口碑" }}</h2>
        <span v-if="data && !error && !loading" class="pt-muted">{{ courses.length }} 门</span>
        <a class="pt-muted ml-auto inline-flex items-center gap-1 hover:text-foreground" data-testid="yourtj-community-notice"
          href="https://f.yourtj.de/courses" target="_blank" rel="noopener noreferrer"
          :title="data?.communityNotice ?? DEFAULT_YOURTJ_COMMUNITY_NOTICE"
          @click="openExternal($event, 'https://f.yourtj.de/courses')">
          社区经验 · YourTJ <MagpieIcon name="open" :size="12" />
        </a>
      </header>
      <form class="flex items-center gap-2" role="search" @submit.prevent="search()">
        <input v-model="query" type="search" aria-label="检索课程名称、教师或选课偏好" maxlength="100"
          data-testid="course-explorer-input" placeholder="课程名、教师或偏好，如周三下午的高分通识课" class="pt-input min-w-0 flex-1" />
        <HButton type="submit" color="default" class="course-submit" data-testid="course-explorer-submit" :disabled="!query.trim()" :loading="loading">{{ parseCoursePreferences(query) ? "推荐" : "检索" }}</HButton>
      </form>
      <div class="topic-strip">
        <button v-for="topic in topics" :key="topic" type="button" data-testid="course-topic-chip"
          :aria-pressed="searched === topic" @click="search(topic)">{{ topic }}</button>
        <button type="button" @click="search('周三下午 嘉定 高分 通识 不要笔试')">周三下午 · 嘉定高分通识 · 免笔试</button>
      </div>
      <p v-if="recommendations && !error && !loading" class="pt-muted mb-2">
        {{ recommendations.labels }}
      </p>
      <div v-if="error" role="alert" class="pt-empty gap-3">
        {{ error }}<button type="button" class="pt-action" @click="search(searched)">重试</button>
      </div>
      <div v-else-if="loading && !data" class="py-5"><HSkeleton :lines="6" height-class="h-8" /></div>
      <p v-else-if="!data?.courses.length" class="pt-empty">
        {{ !searched ? "选择主题或输入课程名" : partial ? "课程评价暂未返回" : "未找到匹配的评课" }}
      </p>
      <p v-else-if="!courses.length" class="pt-empty">本次比较的课程中没有匹配项</p>
      <template v-else>
        <div class="course-columns column-head pt-muted">
          <span>课程 · 教师</span><span>评分</span><span>评价数</span>
        </div>
        <div class="row-window">
          <div ref="list" class="pt-scroll row-list course-list" :aria-busy="loading">
            <button v-for="(course, idx) in courses" :key="course.id" type="button"
              class="course-columns course-row" data-testid="course-result-card"
              :aria-pressed="selectedIndex === idx" :disabled="loading" @click="select(idx)">
              <span class="grid min-w-0 gap-1">
                <strong class="truncate font-medium" :title="course.title">{{ course.title }}</strong>
                <span class="flex min-w-0 gap-2 pt-muted">
                  <span v-if="course.teacher || course.department" class="truncate">{{ course.teacher || course.department }}</span>
                  <span v-if="course.code" class="shrink-0">{{ course.code }}</span>
                </span>
                <span v-if="recommendations?.ranked[idx]?.details" class="truncate pt-muted">{{ recommendations.ranked[idx]?.details }}</span>
              </span>
              <span class="score">{{ course.ratingLabel ?? "—" }}</span>
              <span class="pt-muted">{{ course.reviewCount ?? "—" }}</span>
            </button>
          </div>
        </div>
      </template>
    </section>
    <div class="course-side">
      <section v-if="selected && !error" class="pt-panel course-detail">
        <header class="pt-head">
          <h2 class="truncate">{{ selected.title }}</h2>
          <a v-if="selected.url && isSafeExternalUrl(selected.url)" :href="selected.url"
            target="_blank" rel="noopener noreferrer" class="pt-action ml-auto inline-flex shrink-0 items-center gap-1"
            @click="openExternal($event, selected.url)">评课原帖 <MagpieIcon name="open" :size="12" /></a>
        </header>
        <div :key="selected.id" class="pt-scroll detail-body" :aria-busy="loading">
          <div class="flex flex-wrap items-center gap-2">
            <span class="text-sm font-medium">{{ selected.teacher || selected.department }}</span>
            <span class="pt-muted">{{ selected.code }}</span>
          </div>
          <p v-if="selected.teacher" class="pt-muted mt-1">{{ selected.department }}</p>
          <div class="metrics">
            <strong class="score">{{ selected.ratingLabel ? selected.ratingLabel + " 分" : "暂无评分" }}</strong>
            <span v-if="selected.reviewCount !== null">{{ selected.reviewCount }} 评</span>
            <span v-if="selected.credits !== null">{{ selected.credits }} 学分</span>
            <span>{{ selected.campuses?.join("、") }}</span>
          </div>
          <p v-if="match?.details" class="mb-2 text-[13px]">{{ match.details }}</p>
          <p v-if="match?.excerpt" class="pt-muted mb-2">YourTJ 评语「{{ match.excerpt }}」</p>
          <p v-if="selected.summary" class="mb-2 text-[13px] leading-5">{{ selected.summary }}</p>
          <p v-if="selected.tags.length" class="pt-muted mb-2">{{ selected.tags.join(" · ") }}</p>
          <p v-if="selected.recentTerms?.length" class="pt-muted mb-2">近期学期　{{ selected.recentTerms.slice(0, 3).join("、") }}</p>
          <div v-if="otherTeachers.length" class="mb-2">
            <p class="pt-muted mb-1">同课其他教师</p>
            <button v-for="{ course: other, index } in otherTeachers" :key="other.id" type="button" class="alt-teacher"
              @click="select(index)">
              <span>{{ other.teacher }}</span><span class="ml-auto">{{ other.ratingLabel ?? "—" }}</span>
              <span v-if="other.reviewCount !== null" class="pt-muted">{{ other.reviewCount }} 评</span>
            </button>
          </div>
        </div>
        <div class="flex items-center gap-3 pb-4">
          <button v-if="selected.code" type="button" class="pt-action" data-testid="course-show-sections"
            :disabled="loading || reading" @click="readClasses(selected.code, selected.title)">查看教学班</button>
          <RouterLink to="/workbench" class="pt-action">查看周课表</RouterLink>
        </div>
      </section>
      <section class="pt-panel schedule" data-testid="pk-sections-panel">
        <header class="pt-head">
          <button v-if="detail" type="button" class="pt-tool" aria-label="返回排课目录" @click="closeClasses">
            <MagpieIcon name="chev-left" :size="15" />
          </button>
          <h2 class="shrink-0">{{ detail ? "教学班" : "PK 排课" }}</h2>
          <span v-if="detail" class="truncate pt-muted" :title="detail.title">{{ detail.title }}</span>
          <span v-else-if="!error && !loading && sections.length" class="truncate pt-muted">{{ data?.query }} · {{ filtered.length }} 条</span>
          <select v-if="!error && campuses.length" :key="detail ? 'classes' : 'catalog'" v-model="campus"
            aria-label="筛选排课校区" class="pt-input ml-auto text-xs">
            <option value="">全部校区</option>
            <option v-for="c in campuses" :key="c" :value="c">{{ c }}</option>
          </select>
        </header>
        <HSkeleton v-if="loading || reading" :lines="3" height-class="h-7" />
        <div v-else-if="detail && readError" class="pt-empty">
          暂时无法读取课时
          <button type="button" class="pt-action" @click="readClasses(detail.code, detail.title)">重试</button>
        </div>
        <p v-else-if="!filtered.length || error" class="pt-empty">
          {{ detail ? "未查到对应教学班" : error || partial ? "排课目录暂不可用" : "暂无匹配的排课" }}
        </p>
        <template v-else>
          <p v-if="detail" class="pt-muted">{{ [detail.code, sections[0]?.semester].filter(Boolean).join(" · ") }}</p>
          <div class="row-window" :class="{ catalog: !detail }">
            <div ref="scheduleList" :key="detail?.code ?? data?.query" class="pt-scroll row-list">
              <article v-for="(section, idx) in filtered" :key="idx" class="schedule-row" data-testid="pk-section-chip">
                <div class="flex items-baseline gap-2">
                  <h3 class="text-[13px] font-medium">{{ detail ? section.teacher || section.courseCode || detail.title : section.courseName }}</h3>
                  <span class="ml-auto shrink-0 pt-muted">{{ section.campuses?.join("、") }}</span>
                </div>
                <p v-if="!detail" class="pt-muted">{{ [section.courseCode, section.teacher, section.credits && section.credits + ' 学分', section.capacity && '名额 ' + section.capacity].filter(Boolean).join(' · ') }}</p>
                <p v-else-if="section.teacher && section.courseCode" class="pt-muted">{{ section.courseCode }}</p>
                <p v-if="section.schedule || section.location" class="text-[13px]">{{ [!detail && section.semester, section.schedule, section.location].filter(Boolean).join(' · ') }}</p>
                <button v-if="!detail && section.courseCode && !section.schedule" type="button" class="pt-action justify-self-start"
                  @click="readClasses(section.courseCode, section.courseName)">查看教学班</button>
                <span v-else-if="detail && !section.schedule" class="pt-muted">课时待确认</span>
              </article>
            </div>
          </div>
        </template>
      </section>
    </div>
  </div>
</template>

<style scoped>
.course-grid.pt-split { grid-template-columns: minmax(0, 1.3fr) minmax(290px, 1fr); }
.course-side { display: flex; flex-direction: column; min-height: 0; min-width: 0; gap: var(--pt-gap); }
.course-side > .course-detail { max-height: 55%; flex: 0 1 auto; }
.course-detail .detail-body { flex: 0 1 auto; padding-bottom: 14px; overflow-wrap: anywhere; }
.schedule { flex: 1; }
.topic-strip { display: flex; gap: 16px; align-items: center; padding: 10px 0; flex-wrap: wrap; }
.topic-strip button { color: var(--muted); cursor: pointer; font-size: 12px; padding: 2px 0; }
.topic-strip button[aria-pressed="true"] { position: relative; color: var(--foreground); font-weight: 650; }
.topic-strip button[aria-pressed="true"]::after {
  content: ""; position: absolute; bottom: -2px; left: calc(50% - 7px); width: 14px; height: 2px;
  background: currentColor; border-radius: 2px;
}
.topic-strip button:hover { color: var(--foreground); }
.course-columns { display: grid; grid-template-columns: minmax(0, 1fr) 42px 48px; align-items: center; gap: 8px; text-align: right; font-variant-numeric: tabular-nums; }
.course-columns > :first-child { text-align: left; }
.column-head { padding: 4px 10px 6px; }
.row-window { flex: 1; min-height: 0; --row-height: 58px; }
.schedule .row-window { --row-height: 76px; }
.row-list.pt-scroll {
  padding-bottom: 0;
  scroll-snap-type: y mandatory;
  height: 100%;
  height: round(down, 100%, var(--row-height));
  min-height: min(100%, var(--row-height));
}
.course-row, .schedule-row { min-height: var(--row-height); scroll-snap-align: start; }
.course-row { width: 100%; padding: 6px 10px; text-align: right; font-size: 13px; border-radius: 10px; cursor: pointer; transition: background .15s ease-out; }
.course-row:hover, .alt-teacher:hover { background: var(--surface-secondary); }
.course-row[aria-pressed="true"], .course-grid .course-submit { background: var(--hud-pill); color: var(--foreground); }
.course-grid .course-submit:hover { background: var(--hud-pill-hover); }
.course-row[aria-pressed="true"] strong { font-weight: 650; }
.course-row[aria-pressed="true"] .pt-muted, .score { color: var(--hud-ink-2); }
.score { font-weight: 600; font-variant-numeric: tabular-nums; }
.metrics { display: flex; align-items: baseline; flex-wrap: wrap; gap: 6px 16px; padding: 13px 0; font-size: 13px; }
.metrics strong { color: var(--foreground); font-size: 20px; }
.alt-teacher { display: flex; align-items: center; gap: 12px; font-size: 12px; width: 100%; text-align: left; cursor: pointer; padding: 5px; border-radius: 6px; }
.schedule-row { display: grid; align-content: center; gap: 3px; padding: 5px 0; line-height: 18px; }
[aria-busy="true"] { opacity: .55; }
@media (prefers-reduced-motion: no-preference) {
  .detail-body { animation: course-change .19s cubic-bezier(.22,1,.36,1); }
}
@keyframes course-change { from { opacity: .45; transform: translateY(4px); } }
@container portal (max-width: 900px) {
  .row-window { --row-height: 54px; }
  .schedule .catalog { --row-height: 92px; }
}
@container portal (max-width:679px) {
  .course-grid.pt-split { grid-template-columns: minmax(0,1fr); }
  .row-window { flex: none; max-height: calc(6 * var(--row-height)); }
  .row-list.pt-scroll { height: auto; max-height: inherit; }
  .course-side > .course-detail, .schedule { max-height: none; }
  .schedule { min-height: 120px; }
}
</style>
