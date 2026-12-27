<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";

import { fetchCampusOverview, fetchLibrarySeats, searchLibraryBooks } from "../../api/campus";
import { useAuthStore } from "../../composables/useAuthStore";
import { postNativeHudMessage } from "../../composables/useHudTheme";
import type { CampusOverviewData, CampusServiceEnvelope, LibraryBookItem, LibrarySeatsData } from "../../types/domain";
import { isSafeExternalUrl } from "../../utils/campusFormat";
import HSkeleton from "../ui/HSkeleton.vue";
import MagpieIcon from "../ui/MagpieIcon.vue";

const auth = useAuthStore();
const controller = new AbortController();
const overview = ref<CampusOverviewData | null>(null);
const loadingHours = ref(true);
const library = ref<CampusServiceEnvelope<LibrarySeatsData> | null>(null);
const loadingLibrary = ref(false);
const libraryError = ref("");
const keyword = ref("");
const searched = ref("");
const books = ref<readonly LibraryBookItem[]>([]);
const searching = ref(false);
const searchError = ref("");
const shortcuts = ["数据结构", "机器学习", "建筑空间"];
const areas = computed(() => library.value?.data?.areas ?? []);
const loans = computed(() => library.value?.data?.loans ?? []);
const branches = computed(() => [
  { name: "四平路校区", hours: overview.value?.libraryHoursSiping },
  { name: "嘉定校区", hours: overview.value?.libraryHoursJiading },
]);
const needsLogin = computed(() => !auth.isAuthenticated.value || library.value?.status === "login_required");
const updatedAt = computed(() => library.value?.fetchedAt && new Date(library.value.fetchedAt)
  .toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Shanghai" }));

async function loadHours(): Promise<void> {
  loadingHours.value = true;
  try {
    const result = await fetchCampusOverview({ signal: controller.signal });
    if (result.ok && result.value.data) {
      overview.value = result.value.data;
      auth.setSemesterWeekPill(overview.value.calendarWeek.label);
    }
  } catch {
    overview.value = null;
  } finally {
    loadingHours.value = false;
  }
}

async function loadLibrary(): Promise<void> {
  if (!auth.isAuthenticated.value) return;
  loadingLibrary.value = true;
  libraryError.value = "";
  try {
    const result = await fetchLibrarySeats({ signal: controller.signal });
    if (!result.ok) {
      libraryError.value = "暂时无法更新余座与借阅";
      return;
    }
    library.value = result.value;
    if (result.value.status !== "ok" && result.value.status !== "login_required") {
      libraryError.value = result.value.notice ?? "部分馆藏信息待核实";
    }
  } catch {
    libraryError.value = "暂时无法更新余座与借阅";
  } finally {
    loadingLibrary.value = false;
  }
}

async function search(term: string): Promise<void> {
  if (!term.trim() || searching.value) return;
  keyword.value = searched.value = term.trim();
  searching.value = true;
  books.value = [];
  searchError.value = "";
  try {
    const res = await searchLibraryBooks(searched.value, { signal: controller.signal });
    if (res.ok && res.value.status === "ok") {
      books.value = res.value.data ?? [];
    } else {
      if (res.ok && res.value.status === "partial") books.value = res.value.data ?? [];
      searchError.value = "未能获取完整馆藏";
    }
  } catch {
    searchError.value = "馆藏查询暂不可用";
  } finally {
    searching.value = false;
  }
}

function openSource(event: MouseEvent): void {
  const link = event.currentTarget as HTMLAnchorElement;
  if (postNativeHudMessage({ action: "openExternal", url: link.href })) event.preventDefault();
}

onMounted(() => {
  void loadHours();
  void loadLibrary();
});
onUnmounted(() => controller.abort());
</script>

<template>
  <div class="pt-split library" data-testid="library-panel">
    <section class="pt-panel" aria-label="图书馆余座">
      <div class="pt-head">
        <h2>分馆余座</h2>
        <span v-if="updatedAt && !needsLogin" class="pt-muted">{{ updatedAt }}</span>
        <button v-if="!needsLogin" class="pt-tool ml-auto" type="button" aria-label="刷新余座与借阅" :disabled="loadingLibrary" @click="loadLibrary">
          <MagpieIcon name="sync" :size="14" :class="{ 'animate-spin': loadingLibrary }" />
        </button>
        <a class="pt-action inline-flex items-center gap-1" :class="{ 'ml-auto': needsLogin }"
          href="https://space.tongji.edu.cn/" target="_blank" rel="noopener noreferrer" @click="openSource">
          空间预约 <MagpieIcon name="open" :size="12" />
        </a>
      </div>
      <div class="pt-scroll">
        <HSkeleton v-if="loadingLibrary && !library" :lines="4" />
        <button v-else-if="needsLogin" type="button" class="pt-action my-3" @click="auth.loginOrManage(auth.isAuthenticated.value ? 'space' : 'all')">
          {{ auth.isAuthenticated.value ? "连接空间预约" : "登录查看余座与借阅" }}
        </button>
        <template v-else>
          <p v-if="libraryError" role="alert" class="pt-muted">{{ libraryError }}</p>
          <div v-for="area in areas" :key="area.name" class="seat" data-testid="library-area">
            <div class="flex items-baseline justify-between gap-2">
              <div>
                <strong>{{ area.name }}</strong>
                <span v-if="area.campus && !area.name.includes(area.campus)" class="ml-2 pt-muted">{{ area.campus }}</span>
              </div>
              <span v-if="area.available !== null" class="whitespace-nowrap tabular-nums">
                <b class="text-lg font-semibold">{{ area.available }}</b>
                <span class="pt-muted">{{ area.total === null ? " 座" : " / " + area.total }}</span>
              </span>
              <span v-else class="pt-muted">{{ area.statusText }}</span>
            </div>
            <div v-if="area.available !== null && area.total" class="seat-track">
              <div :style="{ transform: 'scaleX(' + Math.min(area.available / area.total, 1) + ')' }" />
            </div>
          </div>
          <p v-if="!areas.length && !libraryError" class="pt-muted py-3">未查到余座信息</p>
        </template>
        <div class="pt-head mt-3">
          <h2>开放时间</h2>
          <button type="button" class="pt-tool ml-auto" aria-label="刷新开馆时间" :disabled="loadingHours" @click="loadHours">
            <MagpieIcon name="sync" :size="14" :class="{ 'animate-spin': loadingHours }" />
          </button>
          <a class="pt-action inline-flex items-center gap-1" href="https://www.lib.tongji.edu.cn/index.php?classid=11974"
            target="_blank" rel="noopener noreferrer" @click="openSource">查看馆方安排 <MagpieIcon name="open" :size="12" /></a>
        </div>
        <HSkeleton v-if="loadingHours" :lines="2" />
        <dl v-else>
          <div v-for="branch in branches" :key="branch.name" class="hours">
            <dt>{{ branch.name }}</dt>
            <dd class="text-right text-muted tabular-nums">
              <p v-for="line in (branch.hours ?? '开放时间待核实').split(' · ')" :key="line">{{ line }}</p>
            </dd>
          </div>
        </dl>
      </div>
    </section>
    <section class="pt-panel">
      <div class="pt-head">
        <h2>馆藏检索</h2>
        <a href="https://www.lib.tongji.edu.cn/" target="_blank" rel="noopener noreferrer" class="pt-action ml-auto inline-flex items-center gap-1" @click="openSource">
          图书馆 <MagpieIcon name="open" :size="12" />
        </a>
      </div>
      <form class="flex items-center gap-2" @submit.prevent="search(keyword)">
        <input v-model="keyword" class="pt-input min-w-0 flex-1" type="search" aria-label="检索同济馆藏图书" placeholder="书名、作者或索书号" />
        <button class="pt-action" type="submit" :disabled="!keyword.trim() || searching">搜索</button>
      </form>
      <div class="flex flex-wrap gap-x-3 gap-y-1 py-3">
        <button v-for="term in shortcuts" :key="term" class="pt-muted hover:text-foreground" type="button" :disabled="searching" @click="search(term)">{{ term }}</button>
      </div>
      <div v-if="searched" class="pt-head">
        <h2>检索结果</h2>
        <button type="button" class="pt-action ml-auto" :disabled="searching" @click="searched = ''; keyword = ''">{{ needsLogin ? "清空结果" : "返回借阅" }}</button>
      </div>
      <div v-else-if="!needsLogin" class="pt-head">
        <h2>当前借阅</h2>
        <span v-if="loans.length" class="pt-muted">{{ loans.length }} 本</span>
      </div>
      <div class="pt-scroll" aria-live="polite">
        <template v-if="searched">
          <HSkeleton v-if="searching" :lines="4" />
          <p v-else-if="searchError" class="pt-muted">{{ searchError }}</p>
          <p v-else-if="!books.length" class="pt-muted">未找到与“{{ searched }}”匹配的书目</p>
          <article v-for="(book, idx) in books" :key="book.url ?? idx" class="book">
            <a v-if="book.url && isSafeExternalUrl(book.url)" class="hover:underline" :href="book.url" target="_blank" rel="noopener noreferrer" @click="openSource">
              <strong>{{ book.title }}</strong> <MagpieIcon name="open" class="inline text-muted" :size="11" />
            </a>
            <strong v-else>{{ book.title }}</strong>
            <p class="pt-muted">{{ [book.author, book.publisher, book.callNumber, book.location].filter(Boolean).join(" · ") }}</p>
            <p v-if="book.availability">{{ book.availability }}</p>
          </article>
        </template>
        <template v-else-if="!needsLogin">
          <HSkeleton v-if="loadingLibrary && !library" :lines="3" />
          <p v-else-if="!loans.length" class="pt-muted">{{ library?.status === "ok" && !libraryError ? "当前没有借阅" : "借阅信息待核实" }}</p>
          <article v-for="(loan, idx) in loans" :key="idx" class="book">
            <strong>{{ loan.title }}</strong>
            <p class="pt-muted">{{ [loan.author, loan.location, loan.status].filter(Boolean).join(" · ") }}</p>
            <time v-if="loan.dueDate" class="tabular-nums">{{ loan.dueDate }} 到期</time>
          </article>
        </template>
      </div>
    </section>
  </div>
</template>

<style scoped>
.library { font-size: 13px; }
@container portal (min-width: 680px) {
  .pt-split.library { grid-template-columns: minmax(0, 1fr) minmax(0, 1.08fr); }
}
.library .seat, .library .book { padding-block: 10px; overflow-wrap: anywhere; }
.library .hours { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 12px; padding-block: 9px; }
.library .seat-track { height: 5px; border-radius: 8px; overflow: hidden; background: var(--surface-secondary); margin-top: 6px; }
.seat-track > div { background: var(--muted); height: 100%; transform-origin: left; transition: transform 250ms ease-out; }
.library strong { font-weight: 560; }
.library button:disabled { opacity: .5; }
.library button:enabled { cursor: pointer; }
@media (prefers-reduced-motion: reduce) { .seat-track > div { transition: none; } }
</style>
