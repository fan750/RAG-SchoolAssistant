<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import {
  AlertTriangle,
  BookOpen,
  ExternalLink,
  Info,
  MapPin,
  Search,
  Sparkles,
  Star,
  Users,
} from "lucide-vue-next";

import {
  type CourseExploreData,
  type CourseExploreItem,
  type CoursePkSection,
  DEFAULT_YOURTJ_COMMUNITY_NOTICE,
  type TongjiCampus,
  exploreCampusCourses,
} from "../../api/campus_deep";
import { type CampusServiceEnvelope } from "../../types/domain";
import HBadge, { type BadgeColor } from "../ui/HBadge.vue";
import HButton from "../ui/HButton.vue";
import HCard from "../ui/HCard.vue";
import HChip from "../ui/HChip.vue";
import HSkeleton from "../ui/HSkeleton.vue";

const props = withDefaults(
  defineProps<{
    initialQuery?: string;
    autoLoad?: boolean;
  }>(),
  {
    initialQuery: "",
    autoLoad: false,
  },
);

const emit = defineEmits<{
  "ask-assistant": [question: string, contextLabel: string];
}>();

const QUICK_TOPICS = ["数据结构", "机器学习", "同济通识", "体育"] as const;
const PK_CAMPUS_FILTERS: readonly ("all" | TongjiCampus)[] = [
  "all",
  "四平",
  "嘉定",
  "彰武",
  "沪西",
];

const controller = new AbortController();
const searchInput = ref(props.initialQuery);
const selectedPkCampus = ref<"all" | TongjiCampus>("all");
const loading = ref(false);
const error = ref<string | null>(null);
const envelope = ref<CampusServiceEnvelope<CourseExploreData> | null>(null);
const hasSearched = ref(false);

function campusBadgeColor(campus: TongjiCampus): BadgeColor {
  switch (campus) {
    case "四平":
      return "primary";
    case "嘉定":
      return "secondary";
    case "彰武":
      return "success";
    case "沪西":
      return "warning";
    case "未知":
      return "default";
    default: {
      const _exhaustive: never = campus;
      return _exhaustive;
    }
  }
}

const exploreData = computed<CourseExploreData | null>(() => envelope.value?.data ?? null);

const communityNoticeText = computed<string>(
  () =>
    exploreData.value?.communityNotice ??
    envelope.value?.notice ??
    DEFAULT_YOURTJ_COMMUNITY_NOTICE,
);

const filteredPkSections = computed<readonly CoursePkSection[]>(() => {
  const sections = exploreData.value?.pkSections ?? [];
  if (selectedPkCampus.value === "all") {
    return sections;
  }
  return sections.filter((section) => section.campus === selectedPkCampus.value);
});

async function runSearch(preset?: string): Promise<void> {
  if (preset !== undefined) {
    searchInput.value = preset;
  }
  const keyword = searchInput.value.trim();
  if (keyword.length === 0) {
    return;
  }
  loading.value = true;
  error.value = null;
  hasSearched.value = true;
  selectedPkCampus.value = "all";
  try {
    const res = await exploreCampusCourses(keyword, { signal: controller.signal });
    if (res.ok) {
      envelope.value = res.value;
    } else {
      error.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      error.value = "暂未能连接后端服务检索课程评价与排课信息。";
    }
  } finally {
    loading.value = false;
  }
}

function askCourseAdvice(course: CourseExploreItem): void {
  const teacherPart = course.teacher !== null ? `（授课教师：${course.teacher}）` : "";
  const ratingPart = course.ratingLabel !== null ? `，YourTJ 评分 ${course.ratingLabel}` : "";
  emit(
    "ask-assistant",
    `请结合 YourTJ 社区评价和同济选课规则，帮我分析课程「${course.title}」${teacherPart}${ratingPart} 的选课建议、作业强度和修读注意点。`,
    course.title,
  );
}

function askPkAdvice(section: CoursePkSection): void {
  const teacherPart = section.teacher !== null ? ` ${section.teacher}` : "";
  const timePart = section.schedule !== null ? `，排课时间 ${section.schedule}` : "";
  emit(
    "ask-assistant",
    `我想选「${section.courseName}」${teacherPart}（${section.campus}校区${timePart}），帮我核对是否与我本周课表冲突或有跨校区换乘风险。`,
    section.courseName,
  );
}

onMounted(() => {
  if (props.autoLoad && props.initialQuery.trim().length > 0) {
    void runSearch(props.initialQuery);
  }
});

onUnmounted(() => {
  controller.abort();
});
</script>

<template>
  <HCard tone="default">
    <template #header>
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="flex items-center gap-2.5">
          <div class="flex h-8 w-8 items-center justify-center rounded-[8px] bg-[var(--hud-purple,#b699eb)]/15 text-[var(--hud-purple,#b699eb)]">
            <BookOpen class="h-4 w-4" />
          </div>
          <div>
            <div class="flex flex-wrap items-center gap-2">
              <h2 class="text-[13px] font-semibold text-[var(--hud-ink)]">同济选课决策与排课速览</h2>
              <HBadge color="secondary" size="sm">YourTJ 评课 + PK 排课</HBadge>
            </div>
            <p class="text-[11px] text-[var(--hud-dim)]">
              一站对照课程口碑、评价数与本学期各校区排课班次，一键咨询助手选课策略
            </p>
          </div>
        </div>
      </div>
    </template>

    <div class="space-y-4">
      <!-- Explicit YourTJ Community Notice Banner -->
      <div
        data-testid="yourtj-community-notice"
        class="flex flex-wrap items-start justify-between gap-2 rounded-[10px] border border-[var(--hud-purple,#b699eb)]/30 bg-[var(--hud-purple,#b699eb)]/10 px-3.5 py-2.5"
      >
        <div class="flex items-start gap-2.5">
          <Info class="mt-0.5 h-4 w-4 shrink-0 text-[var(--hud-purple,#b699eb)]" />
          <div class="space-y-0.5">
            <p class="text-xs font-semibold text-[var(--hud-purple,#b699eb)]">YourTJ 学生社区提示</p>
            <p class="text-xs text-[var(--hud-dim)]">
              {{ communityNoticeText }}
              正式选课退课规则、学分认定及培养方案请以同济大学官方教务系统（1.tongji.edu.cn）为准。
            </p>
          </div>
        </div>
        <a
          href="https://f.yourtj.de"
          target="_blank"
          rel="noopener noreferrer"
          class="inline-flex shrink-0 items-center gap-1 rounded-[6px] border border-[var(--hud-purple,#b699eb)]/30 bg-[var(--hud-purple,#b699eb)]/12 px-2.5 py-1 text-[11px] font-medium text-[var(--hud-purple,#b699eb)] transition-colors hover:bg-[var(--hud-purple,#b699eb)]/20"
        >
          访问 YourTJ
          <ExternalLink class="h-3 w-3" />
        </a>
      </div>

      <!-- Search Form & Quick Topic Chips -->
      <form class="flex flex-col gap-2 sm:flex-row" @submit.prevent="runSearch()">
        <div class="relative flex-1">
          <Search
            aria-hidden="true"
            class="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--hud-muted)]"
          />
          <input
            v-model="searchInput"
            type="text"
            aria-label="检索课程名称、教师或排课关键词"
            data-testid="course-explorer-input"
            placeholder="输入课程名、教师或方向（如：数据结构、机器学习、羽毛球）..."
            class="h-8 w-full rounded-[6px] border border-[var(--hud-border)] bg-[var(--hud-input)] pl-9 pr-3 text-xs text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:border-[var(--hud-blue,#0a84ff)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue,#0a84ff)]/25"
          />
        </div>
        <HButton
          type="submit"
          variant="solid"
          color="primary"
          size="md"
          :loading="loading"
          data-testid="course-explorer-submit"
        >
          检索课程与排课
        </HButton>
      </form>

      <div class="flex flex-wrap items-center gap-2">
        <span class="text-xs text-[var(--hud-muted)]">热门方向：</span>
        <HChip
          v-for="topic in QUICK_TOPICS"
          :key="topic"
          :selected="exploreData?.query === topic"
          data-testid="course-topic-chip"
          @click="runSearch(topic)"
        >
          {{ topic }}
        </HChip>
      </div>

      <!-- Loading -->
      <div v-if="loading" class="space-y-3 py-2">
        <HSkeleton :lines="4" height-class="h-5" />
      </div>

      <!-- Error / Unavailable -->
      <div
        v-else-if="error !== null || envelope?.status === 'unavailable'"
        role="alert"
        class="flex flex-wrap items-center justify-between gap-3 rounded-[10px] border border-[var(--hud-warn,#ffd23f)]/30 bg-[var(--hud-warn,#ffd23f)]/10 p-3.5"
      >
        <div class="flex items-start gap-2.5">
          <AlertTriangle class="mt-0.5 h-4 w-4 shrink-0 text-[var(--hud-warn,#ffd23f)]" />
          <p class="text-xs text-[var(--hud-ink)]">
            {{ envelope?.notice ?? error ?? "课程探索服务暂时不可达，请稍后重试。" }}
          </p>
        </div>
        <HButton variant="bordered" color="default" size="sm" @click="runSearch()">重试</HButton>
      </div>

      <!-- Initial Prompt Before First Search -->
      <div
        v-else-if="!hasSearched"
        class="rounded-[10px] border border-dashed border-[var(--hud-border)] bg-[var(--hud-sidebar)] px-4 py-6 text-center"
      >
        <p class="text-xs font-medium text-[var(--hud-dim)]">
          点击上方热门方向或输入关键词，即可同时查看 YourTJ 课程口碑与 PK 排课班次。
        </p>
      </div>

      <!-- Search Results -->
      <div v-else-if="exploreData !== null" class="space-y-5">
        <!-- Course Reviews Section -->
        <div class="space-y-3">
          <div class="flex items-center justify-between">
            <h3 class="text-[11px] font-semibold uppercase tracking-wider text-[var(--hud-dim)] hud-tabular">
              课程口碑与选课参考（{{ exploreData.courses.length }}）
            </h3>
            <span v-if="exploreData.query.length > 0" class="text-[11px] text-[var(--hud-muted)]">
              关键词：{{ exploreData.query }}
            </span>
          </div>

          <p
            v-if="exploreData.courses.length === 0"
            class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] px-4 py-4 text-xs text-[var(--hud-dim)]"
          >
            未找到匹配的课程评价记录，可尝试缩短关键词（如「数据结构」或「通识」）。
          </p>

          <div v-else class="grid grid-cols-1 gap-3 md:grid-cols-2">
            <div
              v-for="course in exploreData.courses"
              :key="course.id"
              data-testid="course-result-card"
              class="flex flex-col justify-between rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-3.5 transition-colors hover:bg-[var(--hud-card-hover)]"
            >
              <div class="space-y-2">
                <div class="flex items-start justify-between gap-2">
                  <div class="min-w-0">
                    <h4 class="text-[13px] font-semibold text-[var(--hud-ink)]">{{ course.title }}</h4>
                    <p class="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-[var(--hud-dim)]">
                      <span v-if="course.code !== null" class="font-mono text-[11px] text-[var(--hud-muted)] hud-tabular">
                        {{ course.code }}
                      </span>
                      <span v-if="course.teacher !== null">{{ course.teacher }}</span>
                      <span v-if="course.department !== null">{{ course.department }}</span>
                    </p>
                  </div>
                  <HBadge v-if="course.campus !== null" :color="campusBadgeColor(course.campus)" size="sm">
                    {{ course.campus }}
                  </HBadge>
                </div>

                <!-- Rating / Review / Credits Badges -->
                <div class="flex flex-wrap items-center gap-1.5">
                  <HBadge v-if="course.ratingLabel !== null" color="warning" size="sm">
                    <Star class="h-3 w-3 fill-[var(--hud-warn,#ffd23f)] text-[var(--hud-warn,#ffd23f)]" />
                    <span class="hud-tabular">{{ course.ratingLabel }} 分</span>
                  </HBadge>
                  <HBadge v-if="course.reviewCount !== null" color="default" size="sm">
                    <Users class="h-3 w-3" />
                    <span class="hud-tabular">{{ course.reviewCount }} 条评价</span>
                  </HBadge>
                  <HBadge v-if="course.credits !== null" color="primary" size="sm">
                    <span class="hud-tabular">{{ course.credits }} 学分</span>
                  </HBadge>
                  <HBadge
                    v-for="tag in course.tags.slice(0, 3)"
                    :key="tag"
                    color="secondary"
                    size="sm"
                  >
                    {{ tag }}
                  </HBadge>
                </div>

                <p v-if="course.summary !== null" class="line-clamp-2 text-xs leading-relaxed text-[var(--hud-dim)]">
                  {{ course.summary }}
                </p>
              </div>

              <div class="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--hud-hairline)] pt-2.5">
                <a
                  v-if="course.url !== null"
                  :href="course.url"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="inline-flex items-center gap-1 text-xs text-[var(--hud-dim)] transition-colors hover:text-[var(--hud-blue,#0a84ff)]"
                >
                  查看社区原帖
                  <ExternalLink class="h-3 w-3" />
                </a>
                <span v-else class="text-[11px] text-[var(--hud-muted)]">社区评价仅供参考</span>

                <HButton
                  variant="flat"
                  color="primary"
                  size="sm"
                  data-testid="ask-course-advice-btn"
                  @click="askCourseAdvice(course)"
                >
                  <Sparkles class="h-3.5 w-3.5" />
                  问助手选课建议
                </HButton>
              </div>
            </div>
          </div>
        </div>

        <!-- PK Schedule Sections -->
        <div
          v-if="exploreData.pkSections.length > 0"
          data-testid="pk-sections-panel"
          class="space-y-3 rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-3.5"
        >
          <div class="flex flex-wrap items-center justify-between gap-2">
            <h3 class="text-xs font-semibold text-[var(--hud-ink)] hud-tabular">
              PK 排课班次速览（{{ filteredPkSections.length }}）
            </h3>
            <div class="flex flex-wrap items-center gap-1.5">
              <HChip
                v-for="campus in PK_CAMPUS_FILTERS"
                :key="campus"
                :selected="selectedPkCampus === campus"
                @click="selectedPkCampus = campus"
              >
                {{ campus === "all" ? "全部校区" : campus }}
              </HChip>
            </div>
          </div>

          <div class="flex flex-wrap gap-2.5">
            <div
              v-for="(sec, idx) in filteredPkSections"
              :key="`${sec.courseCode ?? sec.courseName}-${idx}`"
              data-testid="pk-section-chip"
              class="flex flex-col gap-1.5 rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-card)] px-3 py-2.5 text-xs transition-colors hover:bg-[var(--hud-card-hover)]"
            >
              <div class="flex items-center gap-2">
                <span class="font-semibold text-[var(--hud-ink)]">{{ sec.courseName }}</span>
                <HBadge :color="campusBadgeColor(sec.campus)" size="sm">{{ sec.campus }}</HBadge>
                <span v-if="sec.courseCode !== null" class="font-mono text-[11px] text-[var(--hud-muted)] hud-tabular">
                  {{ sec.courseCode }}
                </span>
              </div>
              <div class="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-[var(--hud-dim)]">
                <span v-if="sec.teacher !== null">{{ sec.teacher }}</span>
                <span v-if="sec.schedule !== null" class="font-medium text-[var(--hud-ink)] hud-tabular">
                  {{ sec.schedule }}
                </span>
                <span v-if="sec.location !== null" class="inline-flex items-center gap-0.5">
                  <MapPin class="h-3 w-3" /> {{ sec.location }}
                </span>
                <span v-if="sec.capacity !== null" class="hud-tabular">
                  名额 {{ sec.capacity }}
                </span>
              </div>
              <div class="pt-0.5">
                <button
                  type="button"
                  class="inline-flex items-center gap-1 rounded-[6px] text-[11px] font-medium text-[var(--hud-blue,#0a84ff)] hover:underline cursor-pointer"
                  @click="askPkAdvice(sec)"
                >
                  <Sparkles class="h-3 w-3" />
                  问助手核对排课冲突
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </HCard>
</template>
