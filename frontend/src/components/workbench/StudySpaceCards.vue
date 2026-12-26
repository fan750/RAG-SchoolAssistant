<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";

import { fetchLibrarySeats } from "../../api/campus";
import {
  type CampusRoom,
  type CampusRoomsData,
  type TongjiCampus,
  fetchCampusRooms,
} from "../../api/campus_deep";
import { useAuthStore } from "../../composables/useAuthStore";
import { postNativeHudMessage } from "../../composables/useHudTheme";
import { vSlidingPill } from "../../composables/useSlidingIndicator";
import type {
  CampusServiceEnvelope,
  LibrarySeatArea,
  LibrarySeatsData,
} from "../../types/domain";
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

const QUICK_BUILDINGS: readonly { readonly name: string; readonly campus: "嘉定" | "四平" }[] = [
  { name: "博楼", campus: "嘉定" },
  { name: "安楼", campus: "嘉定" },
  { name: "广楼", campus: "嘉定" },
  { name: "济事楼", campus: "嘉定" },
  { name: "南楼", campus: "四平" },
  { name: "北楼", campus: "四平" },
] as const;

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

// Library seats state
const seatCampusFilter = ref<SeatCampusFilter>("all");
const seatsEnvelope = ref<CampusServiceEnvelope<LibrarySeatsData> | null>(null);
const seatsLoading = ref(false);
const seatsError = ref<string | null>(null);

// Free classrooms state with client-side < 1 ms SWR cache
const roomsSwrCache = new Map<string, CampusServiceEnvelope<CampusRoomsData>>();
const roomQuery = ref("");
const activeBuilding = ref<string>("");
const roomsEnvelope = ref<CampusServiceEnvelope<CampusRoomsData> | null>(null);
const roomsLoading = ref(false);
const roomsError = ref<string | null>(null);
const roomsLatencyLabel = ref<string | null>(null);
let roomSearchController: AbortController | null = null;

function handleExternalClick(event: MouseEvent, url: string): void {
  if (url.length === 0) return;
  if (postNativeHudMessage({ action: "openExternal", url })) {
    event.preventDefault();
  }
}

function inferCampusTag(area: LibrarySeatArea): "四平" | "嘉定" | null {
  const hay = `${area.campus ?? ""} ${area.name}`;
  if (hay.includes("嘉定") || hay.includes("德文")) return "嘉定";
  if (hay.includes("四平") || hay.includes("总馆")) return "四平";
  return null;
}

function campusBadgeClass(campus: TongjiCampus | "四平" | "嘉定" | null): string {
  if (campus === "嘉定") return "bg-[var(--hud-purple-tint)] text-[var(--hud-purple-text)]";
  if (campus === "四平") return "bg-accent-soft text-accent-soft-foreground";
  return "bg-default text-muted";
}

const rawSeatAreas = computed<readonly LibrarySeatArea[]>(() => {
  if (props.isDemo) return DEMO_SEAT_AREAS;
  return seatsEnvelope.value?.data?.areas ?? [];
});

const filteredSeatAreas = computed<readonly LibrarySeatArea[]>(() => {
  if (seatCampusFilter.value === "all") return rawSeatAreas.value;
  return rawSeatAreas.value.filter((area) => inferCampusTag(area) === seatCampusFilter.value);
});

const totalAvailableSeats = computed<number | null>(() => {
  let sum = 0;
  let hasNumeric = false;
  for (const area of filteredSeatAreas.value) {
    if (area.available !== null && Number.isFinite(area.available)) {
      sum += area.available;
      hasNumeric = true;
    }
  }
  return hasNumeric ? sum : null;
});

function seatOccupancyPercent(area: LibrarySeatArea): number | null {
  if (area.available === null || area.total === null || area.total <= 0) return null;
  return Math.max(0, Math.min(100, Math.round((area.available / area.total) * 100)));
}

function seatToneClass(area: LibrarySeatArea): string {
  const pct = seatOccupancyPercent(area);
  if (area.available === 0) return "bg-danger-soft text-danger-soft-foreground";
  if (pct !== null && pct < 20) return "bg-warning-soft text-warning-soft-foreground";
  if (area.available !== null) return "bg-success-soft text-success-soft-foreground";
  return "bg-default text-muted";
}

function seatBarFillClass(area: LibrarySeatArea): string {
  const pct = seatOccupancyPercent(area);
  if (area.available === 0) return "bg-danger";
  if (pct !== null && pct < 20) return "bg-warning";
  return "bg-success";
}

const seatNeedsLogin = computed<boolean>(
  () =>
    !props.isDemo &&
    (!props.isAuthenticated || seatsEnvelope.value?.status === "login_required"),
);

const displayedRooms = computed<readonly CampusRoom[]>(() => {
  if (props.isDemo) {
    const q = roomQuery.value.trim().toLowerCase();
    if (q.length === 0) return DEMO_ROOMS;
    return DEMO_ROOMS.filter(
      (r) =>
        r.name.toLowerCase().includes(q) ||
        (r.building?.toLowerCase().includes(q) ?? false) ||
        r.campus.toLowerCase().includes(q),
    );
  }
  return roomsEnvelope.value?.data?.rooms ?? [];
});

async function loadLibrarySeats(options: {
  readonly cachedOnly?: boolean;
  readonly silent?: boolean;
} = {}): Promise<void> {
  if (props.isDemo) return;
  if (!props.isAuthenticated) {
    seatsEnvelope.value = {
      status: "login_required",
      fetchedAt: new Date().toISOString(),
      officialPortalUrl: SPACE_PORTAL_URL,
      data: null,
      notice: null,
    };
    return;
  }

  seatsLoading.value = true;
  if (options.silent !== true) seatsError.value = null;
  try {
    const res = await fetchLibrarySeats({
      seatsOnly: true,
      cachedOnly: options.cachedOnly === true,
      signal: lifecycleController.signal,
    });
    if (res.ok) {
      seatsEnvelope.value = res.value;
      seatsError.value = null;
    } else if (options.silent !== true && !lifecycleController.signal.aborted) {
      seatsError.value = res.reason;
    }
  } catch {
    if (options.silent !== true && !lifecycleController.signal.aborted) {
      seatsError.value = "图书馆余座暂不可用";
    }
  } finally {
    seatsLoading.value = false;
  }
}

async function handleConnectSpace(): Promise<void> {
  if (!props.isAuthenticated) {
    auth.openAuthModal();
    return;
  }
  auth.openAuthModal();
  await auth.startInteractiveSignIn("space");
}

async function searchRooms(
  preset?: string,
  options: { readonly silent?: boolean } = {},
): Promise<void> {
  if (preset !== undefined) {
    roomQuery.value = preset;
    activeBuilding.value = QUICK_BUILDINGS.some((b) => b.name === preset) ? preset : "";
  } else {
    const trimmed = roomQuery.value.trim();
    activeBuilding.value = QUICK_BUILDINGS.some((b) => b.name === trimmed) ? trimmed : "";
  }

  if (props.isDemo) {
    roomsLatencyLabel.value = "< 1 ms";
    roomsError.value = null;
    return;
  }

  const keyword = roomQuery.value.trim();
  if (keyword.length === 0) return;

  roomsError.value = null;
  const cacheKey = keyword.toLowerCase();
  const cached = roomsSwrCache.get(cacheKey);
  if (cached !== undefined) {
    roomsEnvelope.value = cached;
    roomsLatencyLabel.value = "< 1 ms";
  } else {
    roomsLoading.value = true;
  }

  roomSearchController?.abort();
  const controller = new AbortController();
  roomSearchController = controller;
  const startedAt = typeof performance !== "undefined" ? performance.now() : Date.now();

  try {
    const res = await fetchCampusRooms(keyword, { signal: controller.signal });
    if (roomSearchController !== controller) return;
    if (res.ok) {
      roomsSwrCache.set(cacheKey, res.value);
      roomsEnvelope.value = res.value;
      if (cached === undefined) {
        const ms = Math.max(
          1,
          Math.round(
            (typeof performance !== "undefined" ? performance.now() : Date.now()) - startedAt,
          ),
        );
        roomsLatencyLabel.value = `${ms} ms`;
      }
    } else if (cached === undefined && options.silent !== true && !controller.signal.aborted) {
      roomsError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted && cached === undefined && options.silent !== true) {
      roomsError.value = "教室查询暂不可用";
    }
  } finally {
    if (roomSearchController === controller) {
      roomsLoading.value = false;
    }
  }
}

function askSeatsInAssistant(): void {
  const campusPart = seatCampusFilter.value === "all" ? "四平与嘉定" : seatCampusFilter.value;
  emit("ask-assistant", `帮我查看同济${campusPart}图书馆今天各楼层余座与开放时段`);
}

function askRoomsInAssistant(roomName?: string): void {
  const target = roomName ?? roomQuery.value.trim();
  const prompt =
    target.length > 0
      ? `帮我查询同济「${target}」当前空闲教室与自习推荐`
      : "帮我查询同济四平与嘉定校区当前哪些教学楼有空教室适合自习";
  emit("ask-assistant", prompt);
}

watch(
  () => [props.isAuthenticated, props.isDemo, auth.authVersion.value] as const,
  ([authed, demo]) => {
    if (demo) return;
    if (authed) {
      const spaceAuthed = auth.sites.value.space === "authenticated";
      void loadLibrarySeats({ cachedOnly: !spaceAuthed, silent: true });
      if (roomsEnvelope.value === null && roomQuery.value.trim().length === 0) {
        const defaultBuilding = props.preferredCampus?.includes("四平") ? "南楼" : "博楼";
        void searchRooms(defaultBuilding, { silent: true });
      }
    } else {
      seatsEnvelope.value = null;
    }
  },
);

onMounted(() => {
  if (props.isDemo || !props.isAuthenticated) return;
  queueMicrotask(() => {
    if (lifecycleController.signal.aborted || props.isDemo || !props.isAuthenticated) return;
    void loadLibrarySeats({ cachedOnly: true, silent: true });
    const defaultBuilding = props.preferredCampus?.includes("四平") ? "南楼" : "博楼";
    void searchRooms(defaultBuilding, { silent: true });
  });
});

onUnmounted(() => {
  roomSearchController?.abort();
  lifecycleController.abort();
});
</script>

<template>
  <section
    data-testid="study-space-section"
    aria-label="图书馆座位与空教室"
    class="grid grid-cols-1 @[620px]:grid-cols-2 gap-4 items-stretch"
  >
    <!-- Card 1: 图书馆座位 -->
    <article
      data-testid="home-library-seats-card"
      class="flex min-w-0 flex-col justify-between rounded-[18px] bg-surface"
    >
      <div>
        <div class="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--hud-hairline)] px-4 py-3">
          <div class="flex min-w-0 items-center gap-2">
            <span class="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-[var(--hud-teal-tint)] text-[var(--hud-teal-text)]">
              <MagpieIcon name="library" :size="13" />
            </span>
            <h3 class="truncate text-[13.5px] font-semibold text-foreground">图书馆座位</h3>
            <span
              v-if="totalAvailableSeats !== null"
              data-testid="home-library-seats-total"
              class="hud-tabular shrink-0 whitespace-nowrap rounded-full bg-success-soft px-2 py-0.5 text-[10.5px] font-semibold leading-none text-success-soft-foreground"
            >
              余 {{ totalAvailableSeats }} 座
            </span>
          </div>

          <div class="flex shrink-0 items-center gap-1.5">
            <div
              v-sliding-pill="seatCampusFilter"
              class="hud-seg-track"
              role="tablist"
              aria-label="图书馆校区筛选"
            >
              <button
                v-for="tab in SEAT_CAMPUS_FILTERS"
                :key="tab.id"
                type="button"
                role="tab"
                :data-testid="`seat-campus-${tab.id}`"
                :aria-selected="seatCampusFilter === tab.id"
                :class="[
                  'hud-seg-pill !px-2 !text-[11px]',
                  seatCampusFilter === tab.id ? 'hud-seg-pill-active' : '',
                ]"
                @click="seatCampusFilter = tab.id"
              >
                {{ tab.label }}
              </button>
            </div>

            <button
              v-if="!isDemo"
              type="button"
              data-testid="home-library-seats-refresh"
              aria-label="刷新图书馆余座"
              title="刷新余座"
              :disabled="seatsLoading"
              class="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-surface-secondary text-muted transition-colors hover:bg-surface-hover hover:text-foreground disabled:opacity-50 cursor-pointer"
              @click="loadLibrarySeats({ cachedOnly: false })"
            >
              <MagpieIcon name="sync" :size="12" :class="seatsLoading ? 'animate-spin' : ''" />
            </button>
          </div>
        </div>

        <div class="p-4">
          <div
            v-if="seatsLoading && filteredSeatAreas.length === 0"
            class="space-y-2"
            aria-busy="true"
          >
            <div
              v-for="idx in 3"
              :key="`seat-skel-${idx}`"
              class="h-11 rounded-2xl bg-surface-secondary animate-pulse"
            />
          </div>

          <TransitionGroup
            v-else-if="filteredSeatAreas.length > 0"
            name="hud-list"
            tag="ul"
            data-testid="home-library-seats-list"
            class="relative space-y-2"
          >
            <li
              v-for="area in filteredSeatAreas.slice(0, 4)"
              :key="`${area.campus ?? ''}-${area.name}`"
              data-testid="home-library-seat-row"
              class="hud-spring-card rounded-2xl bg-surface-secondary px-3 py-2.5 space-y-1.5 hover:bg-surface-hover"
            >
              <div class="flex items-center justify-between gap-2">
                <div class="flex min-w-0 items-center gap-1.5">
                  <span class="truncate text-[12.5px] font-medium text-foreground">
                    {{ area.name }}
                  </span>
                  <span
                    v-if="inferCampusTag(area) !== null"
                    :class="[
                      'shrink-0 whitespace-nowrap rounded-full px-1.5 py-[1px] text-[9.5px] font-medium leading-tight',
                      campusBadgeClass(inferCampusTag(area)),
                    ]"
                  >
                    {{ inferCampusTag(area) }}
                  </span>
                </div>

                <span
                  :class="[
                    'hud-tabular shrink-0 whitespace-nowrap rounded-full px-2 py-0.5 text-[10.5px] font-semibold leading-none',
                    seatToneClass(area),
                  ]"
                >
                  {{
                    area.available !== null && area.total !== null
                      ? `${area.available} / ${area.total}`
                      : area.statusText
                  }}
                </span>
              </div>

              <div
                v-if="seatOccupancyPercent(area) !== null"
                class="h-[3px] w-full overflow-hidden rounded-full bg-fill"
              >
                <div
                  :class="['h-full rounded-full transition-all duration-300', seatBarFillClass(area)]"
                  :style="{ width: `${seatOccupancyPercent(area)}%` }"
                />
              </div>
            </li>
          </TransitionGroup>

          <div
            v-else-if="seatNeedsLogin"
            data-testid="home-library-seats-login"
            class="flex flex-wrap items-center justify-between gap-2.5 rounded-2xl bg-surface-secondary px-3.5 py-3 text-[12px]"
          >
            <div class="flex min-w-0 items-center gap-2 text-muted">
              <MagpieIcon name="lock" :size="13" class="shrink-0 text-accent" />
              <span class="truncate">
                {{ isAuthenticated ? "空间预约未连接" : "登录后查看实时余座" }}
              </span>
            </div>

            <button
              type="button"
              data-testid="home-library-connect-btn"
              class="button button--primary button--sm !h-7 !px-3 !text-[11.5px] shrink-0 whitespace-nowrap cursor-pointer"
              @click="handleConnectSpace"
            >
              {{ isAuthenticated ? "连接空间预约" : "一键登录" }}
            </button>
          </div>

          <div
            v-else
            data-testid="home-library-seats-empty"
            class="flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-surface-secondary px-3.5 py-3 text-[12px] text-muted"
          >
            <span class="min-w-0 flex-1">
              {{ seatsError ?? seatsEnvelope?.notice ?? "点击刷新获取今日图书馆余座" }}
            </span>
            <button
              type="button"
              class="button button--tertiary button--sm !h-7 !px-2.5 !text-[11.5px] shrink-0 whitespace-nowrap cursor-pointer"
              @click="loadLibrarySeats({ cachedOnly: false })"
            >
              查询余座
            </button>
          </div>
        </div>
      </div>

      <div class="flex items-center justify-between gap-2 border-t border-[var(--hud-hairline)] px-4 py-2.5 text-[11.5px]">
        <button
          type="button"
          class="inline-flex items-center gap-1 font-medium text-accent-soft-foreground hover:underline cursor-pointer"
          @click="askSeatsInAssistant"
        >
          <MagpieIcon name="sessions" :size="11" />
          <span>问助手</span>
        </button>

        <a
          :href="SPACE_PORTAL_URL"
          target="_blank"
          rel="noopener noreferrer"
          class="inline-flex items-center gap-1 text-muted transition-colors hover:text-foreground"
          @click="handleExternalClick($event, SPACE_PORTAL_URL)"
        >
          <span>space.tongji.edu.cn</span>
          <MagpieIcon name="open" :size="11" />
        </a>
      </div>
    </article>

    <!-- Card 2: 空教室 -->
    <article
      data-testid="home-free-rooms-card"
      class="flex min-w-0 flex-col justify-between rounded-[18px] bg-surface"
    >
      <div>
        <div class="flex items-center justify-between gap-2 border-b border-[var(--hud-hairline)] px-4 py-3">
          <div class="flex min-w-0 items-center gap-2">
            <span class="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-[var(--hud-cyan-tint)] text-[var(--hud-cyan-text)]">
              <MagpieIcon name="cube" :size="13" />
            </span>
            <h3 class="truncate text-[13.5px] font-semibold text-foreground">空教室</h3>
            <span
              v-if="displayedRooms.length > 0"
              data-testid="home-free-rooms-count"
              class="hud-tabular shrink-0 whitespace-nowrap rounded-full bg-default px-2 py-0.5 text-[10.5px] font-medium leading-none text-muted"
            >
              {{ displayedRooms.length }}
            </span>
          </div>

          <span
            v-if="roomsLatencyLabel !== null"
            data-testid="home-rooms-latency"
            class="hud-tabular font-mono text-[10px] text-success-soft-foreground"
          >
            {{ roomsLatencyLabel }}
          </span>
        </div>

        <div class="p-4 space-y-2.5">
          <form class="flex items-center gap-2" @submit.prevent="searchRooms()">
            <div class="relative flex-1 min-w-0">
              <MagpieIcon
                name="search"
                :size="13"
                class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted"
              />
              <input
                v-model="roomQuery"
                type="text"
                data-testid="home-rooms-search-input"
                aria-label="搜索教学楼或空教室"
                placeholder="博楼 / 安楼 / 南楼..."
                class="h-8 w-full rounded-full bg-surface-secondary pl-9 pr-3 text-[12px] text-foreground placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/45"
              />
            </div>

            <button
              type="submit"
              data-testid="home-rooms-search-btn"
              :disabled="roomsLoading"
              class="button button--primary button--sm !h-8 !px-3 !text-[11.5px] shrink-0 whitespace-nowrap cursor-pointer"
            >
              <MagpieIcon v-if="roomsLoading" name="spin" :size="12" class="animate-spin" />
              <span v-else>搜索</span>
            </button>
          </form>

          <div class="flex flex-wrap items-center gap-1.5">
            <button
              v-for="b in QUICK_BUILDINGS"
              :key="b.name"
              type="button"
              data-testid="home-room-building-chip"
              :class="[
                'rounded-full px-2.5 py-0.5 text-[10.5px] font-medium transition-colors cursor-pointer whitespace-nowrap',
                activeBuilding === b.name
                  ? 'bg-accent-soft text-accent-soft-foreground'
                  : 'bg-default text-muted hover:bg-default-hover hover:text-foreground',
              ]"
              @click="searchRooms(b.name)"
            >
              {{ b.name }}
            </button>
          </div>

          <div
            v-if="roomsLoading && displayedRooms.length === 0"
            class="space-y-2"
            aria-busy="true"
          >
            <div
              v-for="idx in 3"
              :key="`room-skel-${idx}`"
              class="h-10 rounded-2xl bg-surface-secondary animate-pulse"
            />
          </div>

          <TransitionGroup
            v-else-if="displayedRooms.length > 0"
            name="hud-list"
            tag="ul"
            data-testid="home-free-rooms-list"
            class="relative space-y-1.5"
          >
            <li
              v-for="room in displayedRooms.slice(0, 4)"
              :key="`${room.campus}-${room.name}`"
              data-testid="home-free-room-row"
              class="hud-spring-card flex items-center justify-between gap-2 rounded-2xl bg-surface-secondary px-3 py-2 hover:bg-surface-hover"
            >
              <div class="flex min-w-0 items-center gap-1.5">
                <span class="truncate text-[12.5px] font-medium text-foreground">
                  {{ room.name }}
                </span>
                <span
                  v-if="room.campus !== '未知'"
                  :class="[
                    'shrink-0 whitespace-nowrap rounded-full px-1.5 py-[1px] text-[9.5px] font-medium leading-tight',
                    campusBadgeClass(room.campus),
                  ]"
                >
                  {{ room.campus }}
                </span>
                <span
                  v-if="room.capacity !== null"
                  class="hud-tabular hidden sm:inline shrink-0 text-[10.5px] text-muted"
                >
                  {{ room.capacity }}座
                </span>
              </div>

              <span
                :class="[
                  'shrink-0 whitespace-nowrap rounded-full px-2 py-0.5 text-[10.5px] font-medium leading-none',
                  room.isFree === true
                    ? 'bg-success-soft text-success-soft-foreground'
                    : room.isFree === false
                      ? 'bg-warning-soft text-warning-soft-foreground'
                      : 'bg-default text-muted',
                ]"
              >
                {{ room.status ?? (room.isFree === true ? "空闲" : "公开") }}
              </span>
            </li>
          </TransitionGroup>

          <p
            v-else
            data-testid="home-free-rooms-empty"
            class="rounded-2xl bg-surface-secondary px-3.5 py-3 text-[12px] text-muted"
          >
            {{ roomsError ?? roomsEnvelope?.notice ?? "点选上方教学楼或输入教室名查询空教室" }}
          </p>
        </div>
      </div>

      <div class="flex items-center justify-between gap-2 border-t border-[var(--hud-hairline)] px-4 py-2.5 text-[11.5px]">
        <button
          type="button"
          class="inline-flex items-center gap-1 font-medium text-accent-soft-foreground hover:underline cursor-pointer"
          @click="askRoomsInAssistant()"
        >
          <MagpieIcon name="sessions" :size="11" />
          <span>问助手</span>
        </button>

        <a
          :href="ROOMS_PORTAL_URL"
          target="_blank"
          rel="noopener noreferrer"
          class="inline-flex items-center gap-1 text-muted transition-colors hover:text-foreground"
          @click="handleExternalClick($event, ROOMS_PORTAL_URL)"
        >
          <span>教室系统</span>
          <MagpieIcon name="open" :size="11" />
        </a>
      </div>
    </article>
  </section>
</template>
