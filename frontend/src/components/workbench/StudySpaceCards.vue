<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, watch } from "vue";

import { fetchLibrarySeats } from "../../api/campus";
import { type CampusRoom, fetchCampusRooms } from "../../api/campus_deep";
import { useAuthStore } from "../../composables/useAuthStore";
import { postNativeHudMessage } from "../../composables/useHudTheme";
import { vSlidingPill } from "../../composables/useSlidingIndicator";
import type {
  CampusServiceEnvelope,
  LibrarySeatArea,
  LibrarySeatsData,
} from "../../types/domain";
import HModal from "../ui/HModal.vue";
import MagpieIcon from "../ui/MagpieIcon.vue";

type SeatCampusFilter = "all" | "四平" | "嘉定";

const props = defineProps<{
  readonly isDemo: boolean;
  readonly isAuthenticated: boolean;
  readonly preferredCampus?: string | undefined;
}>();

const emit = defineEmits<{
  "ask-assistant": [prompt: string];
}>();

const SPACE_PORTAL_URL = "https://space.tongji.edu.cn/";
const ROOMS_PORTAL_URL = "http://classroom.tongji.edu.cn:10010/classroom-info-release/";

const SEAT_CAMPUS_FILTERS: readonly { readonly id: SeatCampusFilter; readonly label: string }[] = [
  { id: "all", label: "全部" },
  { id: "四平", label: "四平" },
  { id: "嘉定", label: "嘉定" },
] as const;

const QUICK_BUILDINGS = ["博楼", "安楼", "广楼", "济事楼", "南楼", "北楼"] as const;

const DEMO_SEAT_AREAS: readonly LibrarySeatArea[] = [
  { name: "德文图书馆 4F 东区", campus: "嘉定", available: 68, total: 150, statusText: "余座 68 / 150" },
  { name: "德文图书馆 2F 研习区", campus: "嘉定", available: 34, total: 90, statusText: "余座 34 / 90" },
  { name: "四平总馆 3F 阅览区", campus: "四平", available: 42, total: 120, statusText: "余座 42 / 120" },
  { name: "四平总馆 5F 静音自习", campus: "四平", available: 18, total: 80, statusText: "余座 18 / 80" },
] as const;

const DEMO_ROOMS: readonly CampusRoom[] = [
  { name: "博楼 B204", building: "博楼", campus: "嘉定", floor: "2F", capacity: 96, status: "空闲", isFree: true },
  { name: "安楼 A216", building: "安楼", campus: "嘉定", floor: "2F", capacity: 72, status: "空闲", isFree: true },
  { name: "广楼 G405", building: "广楼", campus: "嘉定", floor: "4F", capacity: 120, status: "空闲", isFree: true },
  { name: "济事楼 430", building: "济事楼", campus: "嘉定", floor: "4F", capacity: 64, status: "3-4节占用", isFree: false },
  { name: "南楼 201", building: "南楼", campus: "四平", floor: "2F", capacity: 108, status: "空闲", isFree: true },
  { name: "北楼 305", building: "北楼", campus: "四平", floor: "3F", capacity: 84, status: "空闲", isFree: true },
] as const;

const auth = useAuthStore();
const lifecycleController = new AbortController();

const section = ref<"seats" | "rooms">("seats");
const open = ref(false);
const seatCampusFilter = ref<SeatCampusFilter>("all");
const seatsEnvelope = ref<CampusServiceEnvelope<LibrarySeatsData> | null>(null);
const seatsLoading = ref(false);
const seatsError = ref<string | null>(null);
const roomQuery = ref("");
const searched = ref("");
const rooms = ref<readonly CampusRoom[]>([]);
const roomsLoading = ref(false);
const roomsError = ref<string | null>(null);
const checkingRoom = ref("");
let roomSearchController = new AbortController();

const seatNeedsLogin = computed(() =>
  !props.isDemo && (!props.isAuthenticated || seatsEnvelope.value?.status === "login_required"),
);

const filteredSeatAreas = computed(() => {
  const areas = props.isDemo ? DEMO_SEAT_AREAS : seatsEnvelope.value?.data?.areas ?? [];
  if (seatCampusFilter.value === "all") return areas;
  return areas.filter((area) => {
    const campus = `${area.campus ?? ""} ${area.name}`;
    return seatCampusFilter.value === "嘉定" ? /嘉定|德文/.test(campus) : /四平|总馆/.test(campus);
  });
});

const totalAvailableSeats = computed(() => {
  if (!filteredSeatAreas.value.length) return null;
  let count = 0;
  for (const area of filteredSeatAreas.value) {
    if (area.available === null) return null;
    count += area.available;
  }
  return count;
});

const seatSummary = computed(() => {
  if (seatNeedsLogin.value) return props.isAuthenticated ? "连接空间预约" : "登录查询";
  if (totalAvailableSeats.value !== null) {
    const count = `余 ${totalAvailableSeats.value} 座`;
    const observed = props.isDemo ? null : seatsEnvelope.value?.fetchedAt;
    const time = observed && new Date(observed).toLocaleTimeString("zh-CN", {
      hour: "2-digit", minute: "2-digit", timeZone: "Asia/Shanghai",
    });
    return [seatCampusFilter.value === "all" ? "" : seatCampusFilter.value, count, time].filter(Boolean).join(" · ");
  }
  if (seatsLoading.value) return "查询中…";
  return "查余座";
});

const displayedRooms = computed(() => {
  if (!props.isDemo) return rooms.value;
  const query = searched.value.toLowerCase();
  return DEMO_ROOMS.filter((room) => room.name.toLowerCase().includes(query) || room.campus.includes(query));
});

const roomSummary = computed(() => {
  const list = displayedRooms.value;
  if (roomsLoading.value) return "查询中…";
  if (!list.length) return "按楼栋查询";
  const free = list.filter((room) => room.isFree === true).length;
  const unknown = list.filter((room) => room.isFree === null).length;
  if (unknown === list.length) return `找到 ${list.length} 间 · 待核实`;
  if (!free && unknown) return `${list.length - unknown} 间不可用 · ${unknown} 间待核实`;
  return `已确认空闲 ${free} 间` + (unknown ? ` · ${unknown} 间待核实` : "");
});

function handleExternalClick(event: MouseEvent, url: string): void {
  if (postNativeHudMessage({ action: "openExternal", url })) event.preventDefault();
}

function openSeats(): void {
  section.value = "seats";
  open.value = true;
  if (!seatNeedsLogin.value && !seatsLoading.value) void loadLibrarySeats(false);
}

function openRooms(): void {
  section.value = "rooms";
  open.value = true;
  if (!props.isDemo && !searched.value) {
    void searchRooms(props.preferredCampus?.includes("四平") ? "南楼" : "博楼");
  }
}

async function loadLibrarySeats(cachedOnly: boolean): Promise<void> {
  if (props.isDemo || !props.isAuthenticated) return;
  seatsLoading.value = true;
  seatsError.value = null;
  try {
    const res = await fetchLibrarySeats({ seatsOnly: true, cachedOnly, signal: lifecycleController.signal });
    if (!res.ok) {
      seatsError.value = res.reason;
    } else if (res.value.status === "unavailable") {
      seatsError.value = "余座更新失败";
    } else {
      seatsEnvelope.value = res.value;
    }
  } catch {
    seatsError.value = "余座更新失败";
  } finally {
    seatsLoading.value = false;
  }
}

function connectSpace(): void {
  open.value = false;
  void auth.loginOrManage(props.isAuthenticated ? "space" : "all");
}

async function searchRooms(preset?: string): Promise<void> {
  const query = (preset ?? roomQuery.value).trim();
  if (!query) return;
  roomQuery.value = searched.value = query;
  roomsError.value = null;
  if (props.isDemo) return;

  roomSearchController.abort();
  const controller = new AbortController();
  roomSearchController = controller;
  roomsLoading.value = true;
  checkingRoom.value = "";
  rooms.value = [];
  try {
    const res = await fetchCampusRooms(query, { signal: controller.signal });
    if (controller.signal.aborted) return;
    if (res.ok) {
      rooms.value = res.value.data?.rooms ?? [];
      if (!rooms.value.length) {
        roomsError.value = res.value.status === "ok" ? "未找到匹配的教室" : "教室目录暂不可用";
      }
    } else {
      roomsError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) roomsError.value = "教室目录暂不可用";
  } finally {
    if (!controller.signal.aborted) roomsLoading.value = false;
  }
}

async function checkRoom(name: string): Promise<void> {
  const signal = roomSearchController.signal;
  checkingRoom.value = name;
  roomsError.value = null;
  try {
    const res = await fetchCampusRooms(name, { checkStatus: true, signal });
    if (signal.aborted) return;
    const match = res.ok ? res.value.data?.rooms.find((item) => item.name === name) : null;
    if (!match) {
      roomsError.value = `${name} 暂时无法核实`;
      return;
    }
    if (match.isFree === null) roomsError.value = `${name} 空闲状态待确认`;
    const { status, isFree, studyTime = null, observedAt = null } = match;
    rooms.value = rooms.value.map((room) =>
      room.name === name ? { ...room, status, isFree, studyTime, observedAt } : room,
    );
  } catch {
    if (!signal.aborted) roomsError.value = `${name} 查询失败`;
  } finally {
    if (!signal.aborted) checkingRoom.value = "";
  }
}

function askAboutStudySpace(): void {
  open.value = false;
  const campus = seatCampusFilter.value === "all" ? "四平与嘉定" : seatCampusFilter.value;
  const question = section.value === "seats"
    ? `查看同济${campus}图书馆今天的余座与开放时段`
    : `查看同济${searched.value || "各教学楼"}的自习教室，标明哪些已核实空闲`;
  emit("ask-assistant", question);
}

watch(
  [() => props.isAuthenticated, () => props.isDemo, auth.authVersion],
  ([authenticated, demo]) => {
    if (!authenticated || demo) {
      seatsEnvelope.value = null;
      return;
    }
    // Opening the dashboard must never queue a browser ahead of the timetable.
    void nextTick(() => loadLibrarySeats(true));
  },
  { immediate: true },
);

onUnmounted(() => {
  roomSearchController.abort();
  lifecycleController.abort();
});
</script>

<template>
  <section
    data-testid="study-space-section"
    aria-label="自习空间"
    class="grid min-w-0 grid-cols-2 gap-2"
  >
    <article data-testid="home-library-seats-card" class="min-w-0">
      <button
        type="button"
        data-testid="home-library-seats-toggle"
        aria-haspopup="dialog"
        class="space-link"
        @click="openSeats"
      >
        <MagpieIcon name="library" :size="15" class="shrink-0 text-[var(--hud-teal-text)]" />
        <span class="shrink-0 font-medium">图书馆座位</span>
        <span data-testid="home-library-seats-total" class="hud-tabular ml-auto truncate text-muted">
          {{ seatSummary }}
        </span>
        <MagpieIcon name="chev-right" :size="12" class="shrink-0 text-muted" />
      </button>
    </article>
    <article data-testid="home-free-rooms-card" class="min-w-0">
      <button
        type="button"
        data-testid="home-free-rooms-toggle"
        aria-haspopup="dialog"
        class="space-link"
        @click="openRooms"
      >
        <MagpieIcon name="cube" :size="15" class="shrink-0 text-[var(--hud-cyan-text)]" />
        <span class="shrink-0 font-medium">查空教室</span>
        <span data-testid="home-free-rooms-count" class="hud-tabular ml-auto truncate text-muted">
          {{ roomSummary }}
        </span>
        <MagpieIcon name="chev-right" :size="12" class="shrink-0 text-muted" />
      </button>
    </article>

    <HModal
      :open="open"
      :title="section === 'seats' ? '图书馆座位' : '查空教室'"
      @close="open = false"
    >
      <div v-if="section === 'seats'" class="space-y-3">
        <div v-if="seatNeedsLogin" data-testid="home-library-seats-login" class="flex items-center justify-between gap-3 text-[13px]">
          <span class="text-muted">{{ isAuthenticated ? "空间预约未连接" : "登录后查看图书馆余座" }}</span>
          <button
            type="button"
            data-testid="home-library-connect-btn"
            class="button button--primary button--sm"
            @click="connectSpace"
          >
            {{ isAuthenticated ? "连接空间预约" : "一键登录" }}
          </button>
        </div>
        <template v-else>
          <div class="flex items-center justify-between gap-2">
            <div v-sliding-pill="seatCampusFilter" class="hud-seg-track" role="tablist" aria-label="图书馆校区">
              <button
                v-for="tab in SEAT_CAMPUS_FILTERS"
                :key="tab.id"
                type="button"
                role="tab"
                :data-testid="`seat-campus-${tab.id}`"
                :aria-selected="seatCampusFilter === tab.id"
                :class="['hud-seg-pill', seatCampusFilter === tab.id ? 'hud-seg-pill-active' : '']"
                @click="seatCampusFilter = tab.id"
              >{{ tab.label }}</button>
            </div>
            <span class="hud-tabular ml-auto text-[12px] text-muted" aria-live="polite">
              {{ seatsLoading ? "查询中…" : totalAvailableSeats === null ? "" : seatSummary }}
            </span>
            <button
              v-if="!isDemo"
              type="button"
              data-testid="home-library-seats-refresh"
              aria-label="刷新图书馆余座"
              :disabled="seatsLoading"
              class="button button--ghost button--icon-only button--sm"
              @click="loadLibrarySeats(false)"
            >
              <MagpieIcon name="sync" :size="14" :class="{ 'animate-spin': seatsLoading }" />
            </button>
          </div>

          <p v-if="seatsError" class="text-[12px] text-warning-soft-foreground" role="status">{{ seatsError }}</p>
          <ul v-if="filteredSeatAreas.length" data-testid="home-library-seats-list" class="space-y-1">
            <li
              v-for="area in filteredSeatAreas"
              :key="`${area.campus}-${area.name}`"
              data-testid="home-library-seat-row"
              class="flex items-center gap-3 rounded-xl bg-surface-secondary/65 px-3 py-2.5 text-[13px]"
            >
              <span class="min-w-0 flex-1">{{ area.name }}</span>
              <span class="hud-tabular shrink-0" :class="area.available === 0 ? 'text-warning-soft-foreground' : 'text-foreground'">
                <template v-if="area.available !== null">
                  余 {{ area.available }}<span v-if="area.total !== null" class="text-muted"> / {{ area.total }}</span>
                </template>
                <template v-else>{{ area.statusText }}</template>
              </span>
            </li>
          </ul>
          <p v-else-if="!seatsLoading && !seatsError" data-testid="home-library-seats-empty" class="py-4 text-center text-[13px] text-muted">
            {{ seatsEnvelope?.notice ?? "暂无该校区余座信息" }}
          </p>
        </template>
      </div>

      <div v-else class="space-y-3">
        <form class="flex items-center gap-2" @submit.prevent="searchRooms()">
          <input
            v-model="roomQuery"
            data-testid="home-rooms-search-input"
            aria-label="搜索教学楼或教室"
            placeholder="教学楼或教室名"
            class="h-9 min-w-0 flex-1 rounded-xl bg-surface-secondary px-3 text-[13px] text-foreground outline-none focus:ring-2 focus:ring-accent/45"
          />
          <button
            type="submit"
            data-testid="home-rooms-search-btn"
            class="button button--primary button--sm"
            :disabled="!roomQuery.trim()"
          >搜索</button>
        </form>
        <div class="flex flex-wrap gap-1.5">
          <button
            v-for="building in QUICK_BUILDINGS"
            :key="building"
            type="button"
            data-testid="home-room-building-chip"
            :class="['rounded-full px-3 py-1 text-[12px] cursor-pointer', searched === building
              ? 'bg-accent-soft text-accent-soft-foreground' : 'bg-default text-muted hover:bg-default-hover']"
            @click="searchRooms(building)"
          >{{ building }}</button>
        </div>
        <p v-if="roomsError" class="text-[12px] text-warning-soft-foreground" role="status">{{ roomsError }}</p>
        <p v-if="roomsLoading" class="py-5 text-center text-[13px] text-muted" aria-busy="true">正在查找教室…</p>
        <template v-else-if="displayedRooms.length">
          <div class="flex justify-between gap-2 text-[12px] text-muted" aria-live="polite">
            <span>找到 {{ displayedRooms.length }} 间</span>
            <span v-if="displayedRooms.some((item) => item.isFree !== null)">{{ roomSummary }}</span>
            <span v-else>空闲情况待核实</span>
          </div>
          <ul data-testid="home-free-rooms-list" class="space-y-1">
            <li
              v-for="room in displayedRooms"
              :key="room.name"
              data-testid="home-free-room-row"
              class="flex items-center gap-3 rounded-xl bg-surface-secondary/65 px-3 py-2 text-[13px]"
            >
              <div class="min-w-0 flex-1">
                <p class="font-medium">{{ room.name }}</p>
                <p class="text-[11.5px] text-muted">
                  {{ [room.campus === "未知" ? "" : room.campus, room.capacity && room.capacity + ' 座', room.studyTime, room.observedAt].filter(Boolean).join(' · ') }}
                </p>
              </div>
              <span
                v-if="room.isFree !== null || room.status"
                :class="room.isFree === true ? 'text-success-soft-foreground' : 'text-muted'"
              >{{ room.status ?? (room.isFree ? "空闲" : "不可用") }}</span>
              <button
                v-if="!isDemo"
                type="button"
                data-testid="home-room-check"
                :aria-label="`核实${room.name}空闲情况`"
                :disabled="!!checkingRoom"
                class="button button--tertiary button--sm !text-[12px]"
                @click="checkRoom(room.name)"
              >{{ checkingRoom === room.name ? "查询中…" : room.isFree === null ? "查状态" : "刷新" }}</button>
            </li>
          </ul>
        </template>
        <p v-else-if="!roomsError" data-testid="home-free-rooms-empty" class="py-4 text-center text-[13px] text-muted">未找到匹配的教室</p>
      </div>
      <template #footer>
        <div class="flex w-full items-center justify-between text-[12px]">
          <button type="button" class="cursor-pointer text-muted hover:text-foreground" @click="askAboutStudySpace">
            {{ section === "seats" ? "查开放时段" : "问自习安排" }}
          </button>
          <a
            :href="section === 'seats' ? SPACE_PORTAL_URL : ROOMS_PORTAL_URL"
            target="_blank"
            rel="noopener noreferrer"
            class="inline-flex items-center gap-1 text-muted hover:text-foreground"
            @click="handleExternalClick($event, section === 'seats' ? SPACE_PORTAL_URL : ROOMS_PORTAL_URL)"
          >
            {{ section === "seats" ? "空间预约" : "教室系统" }}
            <MagpieIcon name="open" :size="12" />
          </a>
        </div>
      </template>
    </HModal>
  </section>
</template>

<style scoped>
.space-link {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 48px;
  width: 100%;
  padding: 0 14px;
  background: var(--surface);
  color: var(--foreground);
  font-size: 13px;
  border-radius: 14px;
  cursor: pointer;
  transition: background-color 150ms;
}

.space-link:hover {
  background: var(--surface-hover);
}
</style>
