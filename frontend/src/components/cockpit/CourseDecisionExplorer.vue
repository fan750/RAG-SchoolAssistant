<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";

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
import MagpieIcon from "../ui/MagpieIcon.vue";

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
      error.value = "课程检索暂不可用";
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
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="flex items-center gap-2">
          <span class="flex h-6 w-6 items-center justify-center rounded-lg bg-[var(--hud-amber-tint)] text-[var(--hud-amber-text)]">
            <MagpieIcon name="people" :size="13" />
          </span>
          <h2 class="text-[13.5px] font-semibold text-foreground">选课口碑与 PK 排课</h2>
          <HBadge color="secondary" size="sm">YourTJ</HBadge>
        </div>

        <a
          href="https://f.yourtj.de"
          target="_blank"
          rel="noopener noreferrer"
          class="inline-flex items-center gap-1 text-[11.5px] font-medium text-muted hover:text-foreground"
        >
          <span>f.yourtj.de</span>
          <MagpieIcon name="open" :size="11" />
        </a>
      </div>
    </template>

    <div class="space-y-3">
      <form class="flex flex-col gap-2 sm:flex-row" @submit.prevent="runSearch()">
        <div class="relative flex-1">
          <MagpieIcon
            name="search"
            :size="13"
            class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted"
          />
          <input
            v-model="searchInput"
            type="text"
            aria-label="检索课程名称、教师或排课关键词"
            data-testid="course-explorer-input"
            placeholder="课程名或教师..."
            class="h-8 w-full rounded-full bg-surface-secondary pl-9 pr-3 text-xs text-foreground placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/45"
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
          检索
        </HButton>
      </form>

      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="flex flex-wrap items-center gap-1.5">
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

        <p
          data-testid="yourtj-community-notice"
          class="text-[11px] text-muted truncate"
          :title="communityNoticeText"
        >
          {{ communityNoticeText }}
        </p>
      </div>

      <div v-if="loading" class="space-y-3 py-2">
        <HSkeleton :lines="4" height-class="h-5" />
      </div>

      <div
        v-else-if="error !== null || envelope?.status === 'unavailable'"
        role="alert"
        class="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-warning-soft p-3 text-xs text-warning-soft-foreground"
      >
        <div class="flex items-center gap-2">
          <MagpieIcon name="warn" :size="13" />
          <span>{{ envelope?.notice ?? error ?? "检索暂不可用" }}</span>
        </div>
        <HButton variant="bordered" color="default" size="sm" @click="runSearch()">重试</HButton>
      </div>

      <div v-else-if="hasSearched && exploreData !== null" class="space-y-4">
        <div class="space-y-2.5">
          <div class="flex items-center justify-between">
            <h3 class="text-[11.5px] font-semibold text-muted hud-tabular">
              课程口碑（{{ exploreData.courses.length }}）
            </h3>
            <span v-if="exploreData.query.length > 0" class="text-[11px] text-muted">
              {{ exploreData.query }}
            </span>
          </div>

          <p
            v-if="exploreData.courses.length === 0"
            class="rounded-2xl bg-surface-secondary px-4 py-3 text-xs text-muted"
          >
            无匹配课程
          </p>

          <div v-else class="grid grid-cols-1 gap-3 md:grid-cols-2">
            <div
              v-for="course in exploreData.courses"
              :key="course.id"
              data-testid="course-result-card"
              class="flex flex-col justify-between rounded-2xl bg-surface-secondary p-3.5 transition-colors hover:bg-surface-hover"
            >
              <div class="space-y-2">
                <div class="flex items-start justify-between gap-2">
                  <div class="min-w-0">
                    <h4 class="text-[13px] font-semibold text-foreground">{{ course.title }}</h4>
                    <p class="mt-0.5 flex flex-wrap items-center gap-x-2 text-xs text-muted">
                      <span v-if="course.code !== null" class="font-mono text-[11px] hud-tabular">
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

                <div class="flex flex-wrap items-center gap-1.5">
                  <HBadge v-if="course.ratingLabel !== null" color="warning" size="sm">
                    <span class="hud-tabular">{{ course.ratingLabel }} 分</span>
                  </HBadge>
                  <HBadge v-if="course.reviewCount !== null" color="default" size="sm">
                    <span class="hud-tabular">{{ course.reviewCount }} 评</span>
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

                <p v-if="course.summary !== null" class="line-clamp-2 text-xs leading-relaxed text-muted">
                  {{ course.summary }}
                </p>
              </div>

              <div class="mt-3 flex items-center justify-between gap-2 border-t border-[var(--hud-hairline)] pt-2.5">
                <a
                  v-if="course.url !== null"
                  :href="course.url"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="inline-flex items-center gap-1 text-xs text-muted hover:text-foreground"
                >
                  <span>原帖</span>
                  <MagpieIcon name="open" :size="11" />
                </a>
                <span v-else />

                <HButton
                  variant="flat"
                  color="primary"
                  size="sm"
                  data-testid="ask-course-advice-btn"
                  @click="askCourseAdvice(course)"
                >
                  <MagpieIcon name="sessions" :size="12" />
                  问助手
                </HButton>
              </div>
            </div>
          </div>
        </div>

        <div
          v-if="exploreData.pkSections.length > 0"
          data-testid="pk-sections-panel"
          class="space-y-3 rounded-2xl bg-surface-secondary p-3.5"
        >
          <div class="flex flex-wrap items-center justify-between gap-2">
            <h3 class="text-xs font-semibold text-foreground hud-tabular">
              PK 排课（{{ filteredPkSections.length }}）
            </h3>
            <div class="flex flex-wrap items-center gap-1.5">
              <HChip
                v-for="campus in PK_CAMPUS_FILTERS"
                :key="campus"
                :selected="selectedPkCampus === campus"
                @click="selectedPkCampus = campus"
              >
                {{ campus === "all" ? "全部" : campus }}
              </HChip>
            </div>
          </div>

          <div class="flex flex-wrap gap-2.5">
            <div
              v-for="(sec, idx) in filteredPkSections"
              :key="`${sec.courseCode ?? sec.courseName}-${idx}`"
              data-testid="pk-section-chip"
              class="flex flex-col gap-1.5 rounded-2xl bg-surface px-3 py-2.5 text-xs transition-colors hover:bg-surface-hover"
            >
              <div class="flex items-center gap-2">
                <span class="font-semibold text-foreground">{{ sec.courseName }}</span>
                <HBadge :color="campusBadgeColor(sec.campus)" size="sm">{{ sec.campus }}</HBadge>
                <span v-if="sec.courseCode !== null" class="font-mono text-[11px] text-muted hud-tabular">
                  {{ sec.courseCode }}
                </span>
              </div>
              <div class="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-muted">
                <span v-if="sec.teacher !== null">{{ sec.teacher }}</span>
                <span v-if="sec.schedule !== null" class="font-medium text-foreground hud-tabular">
                  {{ sec.schedule }}
                </span>
                <span v-if="sec.location !== null">{{ sec.location }}</span>
                <span v-if="sec.capacity !== null" class="hud-tabular">
                  名额 {{ sec.capacity }}
                </span>
              </div>
              <div class="pt-0.5">
                <button
                  type="button"
                  class="inline-flex items-center gap-1 text-[11px] font-medium text-accent-soft-foreground hover:underline cursor-pointer"
                  @click="askPkAdvice(sec)"
                >
                  <MagpieIcon name="sessions" :size="11" />
                  <span>核对冲突</span>
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </HCard>
</template>
