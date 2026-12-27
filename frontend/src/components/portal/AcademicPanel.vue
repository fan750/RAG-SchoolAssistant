<script setup lang="ts">
import { computed, onDeactivated, onUnmounted, ref, shallowReactive, watch } from "vue";

import { fetchCampusAcademics, fetchJwExams, fetchJwSchemeDetail, fetchJwSchemes } from "../../api/campus";
import type { FetchOptions, ParseResult } from "../../api/guards";
import { useAuthStore } from "../../composables/useAuthStore";
import { postNativeHudMessage } from "../../composables/useHudTheme";
import type { CampusServiceEnvelope, JwExamItem, JwSchemeDetail, JwSchemeSummary } from "../../types/domain";
import HSkeleton from "../ui/HSkeleton.vue";
import MagpieIcon from "../ui/MagpieIcon.vue";

const auth = useAuthStore();
const controller = new AbortController();
const exams = source(fetchJwExams);
const academics = source(fetchCampusAcademics);
const schemes = source(fetchJwSchemes);
const gradesMasked = ref(true);
const creditsOpen = ref(false);
const selected = ref<JwSchemeSummary | null>(null);
const details = new Map<string, JwSchemeDetail>();
const detail = ref<JwSchemeDetail | null>(null);
const detailLoading = ref(false);
const detailError = ref("");
const chapterIndex = ref(0);
const chapter = computed(() => detail.value?.sections[chapterIndex.value]);

const weekdays = ["一", "二", "三", "四", "五", "六", "日"];
const dayFilter = ref("");
const monthFilter = ref("");
const schedule = computed(() => (exams.data ?? []).map(examRow).sort((a, b) =>
  a.sortKey.localeCompare(b.sortKey),
));
const months = computed(() => [...new Set(schedule.value.map(item => item.month).filter(Boolean))]);
const month = computed(() => months.value.includes(monthFilter.value)
  ? monthFilter.value : months.value[0] ?? "");
const calendar = computed(() => {
  if (!month.value) return null;
  const [year = 0, m = 0] = month.value.split("-").map(Number);
  const first = new Date(Date.UTC(year, m - 1, 1));
  const offset = (first.getUTCDay() + 6) % 7;
  const days = new Date(Date.UTC(year, m, 0)).getUTCDate();
  const dates = new Set(schedule.value.map(item => item.date));
  const today = new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Shanghai" });
  return {
    label: `${year} 年 ${m} 月`,
    index: months.value.indexOf(month.value),
    offset,
    cells: Array.from({ length: days }, (_, i) => {
      const date = `${month.value}-${String(i + 1).padStart(2, "0")}`;
      return { number: i + 1, date, hasExam: dates.has(date), today: date === today };
    }),
  };
});
const visibleExams = computed(() => {
  if (dayFilter.value) return schedule.value.filter(item => item.date === dayFilter.value);
  if (monthFilter.value) return schedule.value.filter(item => item.month === monthFilter.value);
  return schedule.value;
});
const noExams = computed(() => !schedule.value.length && (exams.data !== null || !exams.loading));

watch(auth.isAuthenticated, (signedIn) => {
  if (signedIn) {
    void exams.reload();
    void academics.reload();
    void schemes.reload();
  } else {
    gradesMasked.value = true;
    selected.value = null;
    details.clear();
    detail.value = null;
  }
}, { immediate: true });
watch(schedule, (items) => {
  if (!items.some(item => item.date === dayFilter.value)) dayFilter.value = "";
  if (!months.value.includes(monthFilter.value)) monthFilter.value = "";
});
onDeactivated(() => { gradesMasked.value = true; });
onUnmounted(() => controller.abort());

function openOfficial(event: MouseEvent) {
  const anchor = event.currentTarget as HTMLAnchorElement;
  if (postNativeHudMessage({ action: "openExternal", url: anchor.href })) event.preventDefault();
}

function source<T>(fetch: (options: FetchOptions) => Promise<ParseResult<CampusServiceEnvelope<T>>>) {
  const state = shallowReactive({
    data: null as T | null, loading: false, message: "", needsLogin: false, reload,
  });
  async function reload(): Promise<void> {
    state.loading = true;
    state.message = "";
    state.needsLogin = false;
    try {
      const result = await fetch({ signal: controller.signal });
      if (result.ok) {
        const entry = result.value;
        state.needsLogin = entry.status === "login_required";
        state.data = entry.status === "ok" || entry.status === "partial" ? entry.data : null;
        if (state.data === null || entry.status === "partial") {
          state.message = entry.notice ?? (entry.status === "partial" ? "部分记录暂未同步" : "暂时无法获取");
        }
      } else {
        state.message = result.reason;
      }
    } catch {
      state.message = "更新失败，请稍后再试";
    } finally {
      state.loading = false;
    }
  }
  return state;
}

function examRow(exam: JwExamItem) {
  const raw = exam.examTime ?? "";
  const match = raw.match(/^(\d{4})[-./年](\d{1,2})[-./月](\d{1,2})日?/);
  if (match) {
    const y = Number(match[1]), m = Number(match[2]), d = Number(match[3]);
    const point = new Date(Date.UTC(y, m - 1, d));
    if (point.getUTCFullYear() === y && point.getUTCMonth() === m - 1 && point.getUTCDate() === d) {
      const date = point.toISOString().slice(0, 10);
      const time = raw.slice(match[0].length)
        .replace(/^\s*(?:T|[（(]?(?:星期|周)[一二三四五六日天][）)]?)?\s*/u, "")
        .replace(/^(\d):/u, "0$1:");
      return {
        ...exam, date, month: date.slice(0, 7), dateLabel: `${m} 月 ${d} 日`,
        weekday: `周${weekdays[(point.getUTCDay() + 6) % 7]}`, time, sortKey: `${date} ${time}`,
      };
    }
  }
  return { ...exam, date: "", month: "", dateLabel: "", weekday: "", time: raw, sortKey: "z" };
}

function selectMonth(index: number) {
  monthFilter.value = months.value[index] ?? "";
  dayFilter.value = "";
}

async function readScheme(scheme: JwSchemeSummary): Promise<void> {
  selected.value = scheme;
  chapterIndex.value = 0;
  detailError.value = "";
  detail.value = details.get(scheme.id) ?? null;
  detailLoading.value = !detail.value;
  if (detail.value) return;
  try {
    const result = await fetchJwSchemeDetail(scheme.id, undefined, { signal: controller.signal });
    if (selected.value?.id !== scheme.id) return;
    if (result.ok && result.value.data) {
      details.set(scheme.id, result.value.data);
      detail.value = result.value.data;
    } else {
      detailError.value = result.ok ? result.value.notice ?? "暂时无法读取章节" : result.reason;
    }
  } catch {
    if (selected.value?.id === scheme.id) detailError.value = "培养方案读取失败";
  } finally {
    if (selected.value?.id === scheme.id) detailLoading.value = false;
  }
}
</script>

<template>
  <div v-if="!auth.isAuthenticated.value" class="pt-panel h-full" data-testid="curriculum-auth-gate">
    <div class="pt-empty flex-col gap-4">
      <h2 class="text-lg font-semibold text-foreground">考试与学业</h2>
      <button class="button button--primary button--sm" @click="auth.loginOrManage()">连接同济统一认证</button>
      <a href="https://1.tongji.edu.cn/workbench" target="_blank" rel="noopener noreferrer" @click="openOfficial">打开 1 系统 ↗</a>
    </div>
  </div>
  <div v-else class="pt-split academics" :class="{ 'no-exams': noExams && !selected }" @keydown.esc="selected = null">
    <section v-show="!selected" class="pt-panel schedule" data-testid="jw-exams-card" :aria-busy="exams.loading">
      <div class="pt-head">
        <h2>考试安排</h2>
        <span v-if="schedule.length" class="pt-muted">{{ visibleExams.length }} 场</span>
        <button class="pt-tool ml-auto" aria-label="刷新考试安排" :disabled="exams.loading" @click="exams.reload()">
          <MagpieIcon name="sync" :class="{ 'animate-spin': exams.loading }" :size="13" />
        </button>
        <a class="pt-tool" href="https://1.tongji.edu.cn/StuExamEnquiries" target="_blank" rel="noopener noreferrer" @click="openOfficial" aria-label="打开考试原页"><MagpieIcon name="open" :size="13" /></a>
      </div>
      <HSkeleton v-if="exams.loading && !exams.data" :lines="5" />
      <div v-else-if="!schedule.length" class="pt-empty gap-2" role="status">
        <button v-if="exams.needsLogin" class="pt-action" @click="auth.loginOrManage('jw')">重新连接教务</button>
        <span v-else>{{ exams.message || "暂无考试安排" }}</span>
      </div>
      <template v-else>
        <div v-if="calendar" class="month" data-testid="exam-calendar">
          <div class="flex h-[26px] items-center gap-2">
            <strong class="text-sm tabular-nums">{{ calendar.label }}</strong>
            <template v-if="months.length > 1">
              <button class="pt-tool" aria-label="上个考试月" :disabled="calendar.index === 0" @click="selectMonth(calendar.index - 1)"><MagpieIcon name="chev-left" :size="12" /></button>
              <button class="pt-tool" aria-label="下个考试月" :disabled="calendar.index === months.length - 1" @click="selectMonth(calendar.index + 1)"><MagpieIcon name="chev-right" :size="12" /></button>
            </template>
            <button v-if="dayFilter || monthFilter" class="pt-action ml-auto" @click="selectMonth(-1)">全部考试</button>
          </div>
          <div :key="month" class="days enter">
            <span v-for="day in weekdays" :key="day" class="weekday">{{ day }}</span>
            <span v-for="n in calendar.offset" :key="`before-${n}`" />
            <template v-for="cell in calendar.cells" :key="cell.date">
              <button v-if="cell.hasExam" :aria-label="`查看 ${cell.date} 考试`" :aria-pressed="dayFilter === cell.date"
                :aria-current="cell.today ? 'date' : undefined" @click="dayFilter = dayFilter === cell.date ? '' : cell.date">{{ cell.number }}</button>
              <span v-else :aria-current="cell.today ? 'date' : undefined">{{ cell.number }}</span>
            </template>
          </div>
        </div>
        <p v-if="exams.message" class="pt-muted">{{ exams.message }}</p>
        <div class="list-window exams">
          <ol :key="dayFilter || monthFilter" class="pt-scroll enter" aria-label="考试清单">
            <li v-for="(item, i) in visibleExams" :key="i" class="exam-row" data-testid="exam-row">
              <div v-if="item.date" class="exam-date"><time :datetime="item.date">{{ item.dateLabel }}</time><small>{{ item.weekday }}</small></div>
              <div class="min-w-0">
                <div class="flex flex-wrap items-baseline gap-x-2">
                  <strong>{{ item.courseName }}</strong>
                  <small v-if="item.status">{{ item.status }}</small>
                </div>
                <div class="exam-meta">
                  <time>{{ item.time || "时间待定" }}</time><span>{{ item.location || "地点待定" }}</span>
                  <span v-if="item.seat">座位 {{ item.seat }}</span>
                </div>
              </div>
            </li>
          </ol>
        </div>
      </template>
    </section>

    <section v-if="selected" class="pt-panel schedule enter" data-testid="jw-scheme-detail" :aria-busy="detailLoading">
      <div class="pt-head scheme-head">
        <button class="pt-action flex shrink-0 items-center gap-1" @click="selected = null"><MagpieIcon name="chev-left" :size="13" />考试安排</button>
        <h2>{{ selected.name }}</h2>
      </div>
      <HSkeleton v-if="detailLoading" :lines="6" />
      <div v-else-if="detailError" class="pt-empty flex-col gap-2">
        {{ detailError }} <button class="pt-action" @click="readScheme(selected)">重试</button>
      </div>
      <template v-else-if="detail && chapter">
        <select v-model="chapterIndex" aria-label="培养方案章节" class="pt-input mb-4 w-full shrink-0">
          <option v-for="(part, i) in detail.sections" :key="i" :value="i">{{ part.title }}</option>
        </select>
        <div :key="chapterIndex" class="pt-scroll enter">
          <p v-if="chapter.body" class="mb-3 whitespace-pre-wrap leading-relaxed">{{ chapter.body }}</p>
          <div v-for="(table, i) in chapter.tables" :key="i" class="overflow-x-auto">
            <table>
              <thead><tr><th v-for="col in table.columns" :key="col">{{ col }}</th></tr></thead>
              <tbody>
                <tr v-for="(row, index) in table.rows" :key="index">
                  <td v-if="row['分类'] && Object.keys(row).length <= 2" :colspan="table.columns.length" class="font-semibold">
                    {{ row["分类"] }} {{ row["说明"] }}
                  </td>
                  <template v-else><td v-for="col in table.columns" :key="col">{{ row[col] ?? "—" }}</td></template>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </template>
      <p v-else class="pt-empty">暂无章节</p>
    </section>

    <section class="pt-panel grades" data-testid="academics-card" :aria-busy="academics.loading">
      <div class="pt-head">
        <h2>成绩与学分</h2>
        <button data-testid="toggle-grade-privacy" class="pt-tool ml-auto" :aria-label="gradesMasked ? '显示成绩' : '隐藏成绩'"
          :title="gradesMasked ? '显示成绩' : '隐藏成绩'" @click="gradesMasked = !gradesMasked">
          <MagpieIcon :name="gradesMasked ? 'eye' : 'eye-off'" :size="15" />
        </button>
        <button class="pt-tool" aria-label="刷新成绩与学分" :disabled="academics.loading" @click="academics.reload()">
          <MagpieIcon name="sync" :class="{ 'animate-spin': academics.loading }" :size="13" />
        </button>
      </div>
      <HSkeleton v-if="academics.loading && !academics.data" :lines="4" />
      <div v-else-if="!academics.data" class="pt-empty">
        <button v-if="academics.needsLogin" class="pt-action" @click="auth.loginOrManage('jw')">重新连接教务</button>
        <span v-else>{{ academics.message || "暂无成绩记录" }}</span>
      </div>
      <template v-else>
        <dl class="summary">
          <div v-if="academics.data.gpa"><dt>平均绩点</dt><dd data-testid="gpa-value" :class="{ 'privacy-blur': gradesMasked }">{{ gradesMasked ? "••••" : academics.data.gpa }}</dd></div>
          <div v-if="academics.data.earnedCredits"><dt>已获学分</dt><dd>{{ academics.data.earnedCredits }}</dd></div>
          <div v-if="academics.data.grades.length"><dt>课程数</dt><dd>{{ academics.data.grades.length }}</dd></div>
        </dl>
        <p v-if="academics.message" class="pt-muted">{{ academics.message }}</p>
        <div v-if="academics.data.creditMetrics.length && academics.data.grades.length" class="mt-2 flex gap-4">
          <button class="pt-action" :aria-pressed="!creditsOpen" @click="creditsOpen = false">成绩单</button>
          <button class="pt-action" :aria-pressed="creditsOpen" @click="creditsOpen = true">学分进度</button>
        </div>
        <dl v-if="academics.data.creditMetrics.length && (creditsOpen || !academics.data.grades.length)" class="pt-scroll enter">
          <div v-for="(metric, i) in academics.data.creditMetrics" :key="i" class="metric"><dt>{{ metric.label }}</dt><dd>{{ metric.value }}</dd></div>
        </dl>
        <div v-else-if="academics.data.grades.length" class="list-window transcript enter">
          <div class="pt-scroll">
            <table class="scores">
              <thead><tr><th>课程</th><th>学分</th><th>成绩</th><th>绩点</th></tr></thead>
              <tbody>
                <tr v-for="(grade, index) in academics.data.grades" :key="index">
                  <td>{{ grade.courseName }}<small v-if="grade.semester">{{ grade.semester }}</small></td>
                  <td>{{ grade.credit ?? "—" }}</td>
                  <td><span data-testid="grade-score-cell" :class="{ 'privacy-blur': gradesMasked }">{{ gradesMasked ? "••" : grade.score }}</span></td>
                  <td><span :class="{ 'privacy-blur': gradesMasked }">{{ gradesMasked ? "••" : grade.gradePoint ?? "—" }}</span></td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
        <p v-else class="pt-muted">没有可显示的课程记录</p>
      </template>
    </section>

    <section class="pt-panel schemes" data-testid="jw-schemes-card" :aria-busy="schemes.loading">
      <div class="pt-head">
        <h2>培养方案</h2>
        <button class="pt-tool ml-auto" aria-label="刷新培养方案" :disabled="schemes.loading" @click="selected = null; details.clear(); schemes.reload()">
          <MagpieIcon name="sync" :class="{ 'animate-spin': schemes.loading }" :size="13" />
        </button>
        <a class="pt-tool" href="https://1.tongji.edu.cn/myBclCultureScheme" target="_blank" rel="noopener noreferrer" @click="openOfficial" aria-label="打开1系统培养方案"><MagpieIcon name="open" :size="13" /></a>
      </div>
      <HSkeleton v-if="schemes.loading && !schemes.data" :lines="3" />
      <div v-else-if="schemes.data?.length" class="pt-scroll">
        <p v-if="schemes.message" class="pt-muted">{{ schemes.message }}</p>
        <button v-for="scheme in schemes.data" :key="scheme.id" data-testid="jw-scheme-btn" class="scheme"
          :disabled="selected?.id === scheme.id && detailLoading" :aria-pressed="selected?.id === scheme.id" @click="readScheme(scheme)">
          <span>{{ scheme.name }}</span>
          <small v-if="scheme.grade && !scheme.name.includes(scheme.grade)">{{ scheme.grade.replace(/级$/u,"") }} 级</small>
          <MagpieIcon name="chev-right" :size="13" class="shrink-0" />
        </button>
      </div>
      <div v-else class="pt-empty">
        <button v-if="schemes.needsLogin" class="pt-action" @click="auth.loginOrManage('jw')">重新连接教务</button>
        <span v-else>{{ schemes.message || "暂无培养方案" }}</span>
      </div>
    </section>
  </div>
</template>

<style scoped>
.academics.pt-split {
  height: 100%;
  min-height: 0;
  grid-template-rows: minmax(0, 1.55fr) minmax(0, 1fr);
  grid-template-areas: "schedule grades" "schedule schemes";
  font-variant-numeric: tabular-nums;
  font-size: 13px;
  overflow-wrap: anywhere;
}
.schedule { grid-area: schedule; }
.grades { grid-area: grades; }
.schemes { grid-area: schemes; container-type: inline-size; }
.schedule .scheme-head { height: auto; min-height: 45px; padding-block: 10px; }
.scheme-head h2 { line-height: 1.3; text-wrap: balance; }
.academics.no-exams {
  grid-template-areas: "grades schedule" "grades schemes";
  grid-template-rows: minmax(106px, 0.4fr) minmax(0, 1fr);
}
.scheme:hover { background: var(--surface-secondary); color: var(--foreground); }
.month { flex-shrink: 0; background: var(--surface-secondary); border-radius: 12px; padding: 10px 14px 12px; margin-bottom: 6px; }
.days { display: grid; grid-template-columns: repeat(7, minmax(0,1fr)); place-items: center; gap: 3px; margin-top: 5px; color: var(--hud-ink-2); }
.days > * { line-height: 1; display: grid; place-items: center; width: 28px; height: 28px; }
.days .weekday { font-size: 11px; }
.days button { background: var(--surface-tertiary); color: var(--foreground); font-weight: 650; border-radius: 100%; cursor: pointer; transition: transform 180ms ease; }
.days button:hover { transform: scale(1.09); }
.days [aria-current=date] { color: var(--hud-blue-text); font-weight: 700; }
.days button[aria-current=date] { background: var(--hud-blue-tint); }
.days button[aria-pressed=true] { box-shadow: inset 0 0 0 1.5px currentColor; }
.exams { --row-height: 73px; --header-height: 0px; }
.exam-row { display: flex; align-items: center; gap: 22px; min-height: var(--row-height); padding-block: 8px; }
.exam-date { min-width: 6.4em; flex-shrink: 0; }
.exam-date time { white-space: nowrap; font-size: 14px; font-weight: 600; }
small { display: block; color: var(--muted); font-size: 11px; }
.exam-row strong { font-weight: 600; font-size: 15px; }
.exam-meta { display: flex; align-items: baseline; flex-wrap: wrap; gap: 3px 14px; margin-top: 4px; color: var(--hud-ink-2); font-size: 12px; }
.exam-meta time { color: var(--foreground); font-weight: 550; }
.summary { display: flex; gap: 12px; }
.summary > div { flex: 1; white-space: nowrap; }
.summary dt { font-size: 12px; color: var(--muted); }
.summary dd { font-size: 21px; line-height: 1.45; font-weight: 600; }
.privacy-blur { filter: none; color: var(--muted); }
.metric, .scheme { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 10px 0; }
.metric dd, .scheme small { white-space: nowrap; }
.scheme { width: 100%; cursor: pointer; text-align: left; padding-inline: 6px; border-radius: 9px; transition: background 150ms ease; }
.scheme span { flex: 1; text-wrap: balance; }
.scheme svg { transition: transform 170ms var(--pt-motion); }
.scheme:hover svg { transform: translateX(2px); }
.scheme[aria-pressed=true], .pt-action[aria-pressed=true] { color: var(--foreground); font-weight: 600; }
.scheme[aria-pressed=true] { background: var(--surface-secondary); }
.pt-action[aria-pressed=false] { color: var(--muted); }
table { width: 100%; text-align: left; font-size: 12.5px; }
th, td { padding: 8px; }
th { color: var(--muted); font-size: 11.5px; font-weight: 500; white-space: nowrap; }
th:first-child, td:first-child { padding-left: 0; }
th:last-child, td:last-child { padding-right: 0; }
.transcript { --row-height: 46px; --header-height: 30px; }
.list-window { flex: 1; min-height: 0; margin-bottom: 7px; }
.list-window .pt-scroll {
  height: 100%;
  height: calc(var(--header-height) + round(down, 100% - var(--header-height), var(--row-height)));
  padding-bottom: 0;
}
.scores th { height: var(--header-height); padding-block: 0; }
.scores td { height: var(--row-height); padding-block: 3px; line-height: 18px; }
.scores small { line-height: 15px; }
.scores :is(th, td):not(:first-child) { text-align: right; white-space: nowrap; }
.scores thead { position: sticky; top: 0; background: var(--surface); }
.enter { animation: enter 210ms cubic-bezier(.22, 1, .36, 1); }
@keyframes enter { from { transform: translateY(4px); opacity: .4; } }
@container portal (max-width: 860px) {
  .exam-row { gap: 8px; }
  .exams { --row-height: 64px; }
  .days > * { width: 25px; height: 25px; }
  .transcript { --row-height: 40px; }
  .scores :is(th, td) { padding-inline: 4px; }
}
@container (max-width: 310px) {
  .scheme { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 0 6px; padding: 6px 4px; line-height: 18px; }
  .scheme svg { grid-column: 2; grid-row: 1 / 3; }
}
@container portal (max-width: 679px) {
  .academics.pt-split, .academics.no-exams {
    height: 100%;
    grid-template-areas: "schedule" "grades" "schemes";
    grid-template-rows: clamp(360px, 100%, 610px) 360px max-content;
  }
  .academics.no-exams { grid-template-rows: 110px 360px max-content; }
  .no-exams .schedule { min-height: 0; }
  .academics .schemes { max-height: 400px; min-height: 144px; }
}
@media (prefers-reduced-motion: reduce) {
  .enter { animation: none; }
  .days button:hover, .scheme:hover svg { transform: none; }
}
</style>
