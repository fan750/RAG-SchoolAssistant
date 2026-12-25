<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import {
  AlertTriangle,
  Building2,
  Bus,
  Clock,
  DoorOpen,
  Dumbbell,
  MapPin,
  RefreshCw,
  Search,
  Sparkles,
} from "lucide-vue-next";

import {
  type CampusRoomsData,
  type CampusShuttleData,
  type CampusSportsData,
  type TongjiCampus,
  fetchCampusRooms,
  fetchCampusShuttle,
  fetchCampusSports,
} from "../../api/campus_deep";
import { type CampusServiceEnvelope } from "../../types/domain";
import HBadge, { type BadgeColor } from "../ui/HBadge.vue";
import HButton from "../ui/HButton.vue";
import HCard from "../ui/HCard.vue";
import HSkeleton from "../ui/HSkeleton.vue";

const props = withDefaults(
  defineProps<{
    autoLoad?: boolean;
  }>(),
  {
    autoLoad: true,
  },
);

const emit = defineEmits<{
  "ask-assistant": [question: string, contextLabel: string];
}>();

const controller = new AbortController();

// 1. Shuttle state
const shuttleEnvelope = ref<CampusServiceEnvelope<CampusShuttleData> | null>(null);
const shuttleLoading = ref(false);
const shuttleError = ref<string | null>(null);

// 2. Rooms state
const roomQuery = ref("");
const activeBuildingFilter = ref<string | null>(null);
const roomsEnvelope = ref<CampusServiceEnvelope<CampusRoomsData> | null>(null);
const roomsLoading = ref(false);
const roomsError = ref<string | null>(null);

// 3. Sports state
const sportsEnvelope = ref<CampusServiceEnvelope<CampusSportsData> | null>(null);
const sportsLoading = ref(false);
const sportsError = ref<string | null>(null);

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

async function loadShuttle(): Promise<void> {
  shuttleLoading.value = true;
  shuttleError.value = null;
  try {
    const res = await fetchCampusShuttle({ signal: controller.signal });
    if (res.ok) {
      shuttleEnvelope.value = res.value;
    } else {
      shuttleError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      shuttleError.value = "暂未能获取校车与短驳信息。";
    }
  } finally {
    shuttleLoading.value = false;
  }
}

async function loadRooms(queryOverride?: string, building?: string): Promise<void> {
  if (queryOverride !== undefined) {
    roomQuery.value = queryOverride;
  }
  activeBuildingFilter.value = building ?? null;
  roomsLoading.value = true;
  roomsError.value = null;
  try {
    const res = await fetchCampusRooms(roomQuery.value, {
      building,
      signal: controller.signal,
    });
    if (res.ok) {
      roomsEnvelope.value = res.value;
    } else {
      roomsError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      roomsError.value = "暂未能获取教学楼与空闲教室数据。";
    }
  } finally {
    roomsLoading.value = false;
  }
}

async function loadSports(): Promise<void> {
  sportsLoading.value = true;
  sportsError.value = null;
  try {
    const res = await fetchCampusSports({ signal: controller.signal });
    if (res.ok) {
      sportsEnvelope.value = res.value;
    } else {
      sportsError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      sportsError.value = "暂未能获取体育场馆开放时段。";
    }
  } finally {
    sportsLoading.value = false;
  }
}

async function refreshAll(): Promise<void> {
  await Promise.allSettled([
    loadShuttle(),
    loadRooms(roomQuery.value, activeBuildingFilter.value ?? undefined),
    loadSports(),
  ]);
}

function askShuttleAssistant(): void {
  emit(
    "ask-assistant",
    "请帮我查看同济四平与嘉定校区校车、地铁短驳车今天最新的发车时间与乘车地点。",
    "校车与地铁短驳",
  );
}

function askRoomsAssistant(): void {
  const focus = roomQuery.value.trim();
  const question =
    focus.length > 0
      ? `请帮我查询同济「${focus}」附近当前哪些教室空闲，适合自习。`
      : "请帮我查询同济四平与嘉定校区当前哪些教学楼有空闲自习教室？";
  emit("ask-assistant", question, "教学楼与空闲教室");
}

function askSportsAssistant(): void {
  emit(
    "ask-assistant",
    "请帮我查看同济大学各校区体育场馆本学期开放时段、羽毛球/游泳馆预约方式和注意事项。",
    "体育场馆开放时段",
  );
}

onMounted(() => {
  if (props.autoLoad) {
    void refreshAll();
  }
});

onUnmounted(() => {
  controller.abort();
});
</script>

<template>
  <section class="space-y-4">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div>
        <h2 class="text-[13px] font-semibold text-[var(--hud-ink)]">同济校园生活实时速览</h2>
        <p class="text-[11px] text-[var(--hud-dim)]">
          免登录公开直查校车时刻、教学楼空闲教室与体育场馆开放时段
        </p>
      </div>
      <HButton
        variant="bordered"
        color="default"
        size="sm"
        :loading="shuttleLoading || roomsLoading || sportsLoading"
        data-testid="life-refresh-all-btn"
        @click="refreshAll()"
      >
        <RefreshCw class="h-3.5 w-3.5" />
        刷新全部生活服务
      </HButton>
    </div>

    <div class="grid grid-cols-1 gap-4 lg:grid-cols-3">
      <!-- Card 1: 校车与地铁短驳 -->
      <HCard hoverable data-testid="life-card-shuttle" class="flex flex-col">
        <template #header>
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-center gap-2">
              <div class="flex h-8 w-8 items-center justify-center rounded-[8px] bg-[var(--hud-blue,#0a84ff)]/15 text-[var(--hud-blue,#0a84ff)]">
                <Bus class="h-4 w-4" />
              </div>
              <div>
                <h3 class="text-[13px] font-semibold text-[var(--hud-ink)]">校车与地铁短驳</h3>
                <p class="text-[11px] text-[var(--hud-muted)]">四平 ↔ 嘉定班车与短驳时刻</p>
              </div>
            </div>
            <HButton
              variant="ghost"
              color="default"
              size="sm"
              aria-label="刷新校车与短驳信息"
              :loading="shuttleLoading"
              @click="loadShuttle()"
            >
              <RefreshCw class="h-3.5 w-3.5" aria-hidden="true" />
            </HButton>
          </div>
        </template>

        <div class="space-y-3">
          <HSkeleton v-if="shuttleLoading" :lines="4" height-class="h-4" />

          <div
            v-else-if="shuttleError !== null || shuttleEnvelope?.status === 'unavailable'"
            role="alert"
            class="rounded-[10px] border border-[var(--hud-warn,#ffd23f)]/30 bg-[var(--hud-warn,#ffd23f)]/10 p-3 text-xs"
          >
            <p class="font-medium text-[var(--hud-warn,#ffd23f)]">校车数据暂不可达</p>
            <p class="mt-1 text-[var(--hud-dim)]">{{ shuttleEnvelope?.notice ?? shuttleError }}</p>
          </div>

          <template v-else-if="shuttleEnvelope?.data !== null && shuttleEnvelope?.data !== undefined">
            <!-- Degraded Notice Banner -->
            <div
              v-if="shuttleEnvelope.data.degradedNotice !== null"
              data-testid="shuttle-degraded-notice"
              class="flex items-start gap-2 rounded-[8px] border border-[var(--hud-warn,#ffd23f)]/30 bg-[var(--hud-warn,#ffd23f)]/10 px-3 py-2 text-xs text-[var(--hud-ink)]"
            >
              <AlertTriangle class="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--hud-warn,#ffd23f)]" />
              <span>{{ shuttleEnvelope.data.degradedNotice }}</span>
            </div>

            <!-- Next Buses (Real-time departures) -->
            <div v-if="shuttleEnvelope.data.nextBuses.length > 0" class="space-y-2">
              <p class="text-[11px] font-semibold uppercase tracking-wider text-[var(--hud-muted)]">
                即将发车
              </p>
              <ul class="overflow-hidden rounded-[8px] border border-[var(--hud-blue,#0a84ff)]/25 bg-[var(--hud-blue,#0a84ff)]/8 divide-y divide-[var(--hud-hairline)]">
                <li
                  v-for="(bus, idx) in shuttleEnvelope.data.nextBuses.slice(0, 4)"
                  :key="`bus-${idx}`"
                  class="flex items-center justify-between gap-2 px-3 py-2 text-xs"
                >
                  <div class="min-w-0">
                    <p class="truncate font-semibold text-[var(--hud-ink)]">{{ bus.route }}</p>
                    <p v-if="bus.status !== null" class="text-[11px] text-[var(--hud-dim)]">
                      {{ bus.status }}
                    </p>
                  </div>
                  <div class="flex shrink-0 items-center gap-1.5">
                    <HBadge v-if="bus.departureTime !== null" color="primary" size="sm">
                      <Clock class="h-3 w-3" />
                      <span class="hud-tabular">{{ bus.departureTime }}</span>
                    </HBadge>
                    <HBadge v-if="bus.seatsLeft !== null" color="success" size="sm">
                      <span class="hud-tabular">余 {{ bus.seatsLeft }}</span>
                    </HBadge>
                  </div>
                </li>
              </ul>
            </div>

            <!-- Public Shuttle Lines -->
            <div v-if="shuttleEnvelope.data.shuttleLines.length > 0" class="space-y-2">
              <p class="text-[11px] font-semibold uppercase tracking-wider text-[var(--hud-muted)]">
                常规班车与短驳线路
              </p>
              <ul class="overflow-hidden rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] divide-y divide-[var(--hud-hairline)]">
                <li
                  v-for="(line, idx) in shuttleEnvelope.data.shuttleLines.slice(0, 5)"
                  :key="`line-${idx}`"
                  class="px-3 py-2 text-xs transition-colors hover:bg-[var(--hud-card-hover)]"
                >
                  <div class="flex items-center justify-between gap-2">
                    <span class="font-semibold text-[var(--hud-ink)]">{{ line.name }}</span>
                    <HBadge v-if="line.campus !== null" :color="campusBadgeColor(line.campus)" size="sm">
                      {{ line.campus }}
                    </HBadge>
                  </div>
                  <p v-if="line.direction !== null" class="mt-0.5 text-[11px] text-[var(--hud-dim)]">
                    {{ line.direction }}
                  </p>
                  <p v-if="line.schedule !== null" class="mt-1 font-medium text-[var(--hud-ink)] hud-tabular">
                    {{ line.schedule }}
                  </p>
                  <p v-if="line.boardingPoint !== null" class="mt-0.5 flex items-center gap-1 text-[11px] text-[var(--hud-dim)]">
                    <MapPin class="h-3 w-3 shrink-0" />
                    {{ line.boardingPoint }}
                  </p>
                </li>
              </ul>
            </div>

            <p
              v-if="
                shuttleEnvelope.data.nextBuses.length === 0 &&
                shuttleEnvelope.data.shuttleLines.length === 0
              "
              class="rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] px-3 py-4 text-center text-xs text-[var(--hud-dim)]"
            >
              暂无可展示的校车班次记录。
            </p>
          </template>
        </div>

        <template #footer>
          <div class="flex items-center justify-between gap-2">
            <span class="text-[11px] text-[var(--hud-muted)]">支持实时降级展示时刻表</span>
            <HButton
              variant="flat"
              color="primary"
              size="sm"
              data-testid="ask-shuttle-btn"
              @click="askShuttleAssistant()"
            >
              <Sparkles class="h-3.5 w-3.5" />
              问助手
            </HButton>
          </div>
        </template>
      </HCard>

      <!-- Card 2: 教学楼与空闲教室 -->
      <HCard hoverable data-testid="life-card-rooms" class="flex flex-col">
        <template #header>
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-center gap-2">
              <div class="flex h-8 w-8 items-center justify-center rounded-[8px] bg-[var(--hud-ok,#3ddc84)]/15 text-[var(--hud-ok,#3ddc84)]">
                <DoorOpen class="h-4 w-4" />
              </div>
              <div>
                <h3 class="text-[13px] font-semibold text-[var(--hud-ink)]">教学楼与空闲教室</h3>
                <p class="text-[11px] text-[var(--hud-muted)]">快速检索自习楼宇与教室状态</p>
              </div>
            </div>
            <HButton
              variant="ghost"
              color="default"
              size="sm"
              aria-label="刷新教学楼与教室信息"
              :loading="roomsLoading"
              @click="loadRooms()"
            >
              <RefreshCw class="h-3.5 w-3.5" aria-hidden="true" />
            </HButton>
          </div>
        </template>

        <div class="space-y-3">
          <!-- Inline Quick Search -->
          <form class="flex items-center gap-1.5" @submit.prevent="loadRooms()">
            <div class="relative flex-1">
              <Search
                aria-hidden="true"
                class="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--hud-muted)]"
              />
              <input
                v-model="roomQuery"
                type="text"
                aria-label="搜索教学楼或教室名称"
                data-testid="rooms-search-input"
                placeholder="搜索教学楼或教室（如 南楼 / 济事）"
                class="h-7 w-full rounded-[6px] border border-[var(--hud-border)] bg-[var(--hud-input)] pl-8 pr-2.5 text-xs text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:border-[var(--hud-blue,#0a84ff)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue,#0a84ff)]/25"
              />
            </div>
            <HButton
              type="submit"
              variant="bordered"
              color="primary"
              size="sm"
              data-testid="rooms-search-submit"
            >
              搜索
            </HButton>
          </form>

          <HSkeleton v-if="roomsLoading" :lines="4" height-class="h-4" />

          <div
            v-else-if="roomsError !== null || roomsEnvelope?.status === 'unavailable'"
            role="alert"
            class="rounded-[10px] border border-[var(--hud-warn,#ffd23f)]/30 bg-[var(--hud-warn,#ffd23f)]/10 p-3 text-xs"
          >
            <p class="font-medium text-[var(--hud-warn,#ffd23f)]">教室状态暂不可达</p>
            <p class="mt-1 text-[var(--hud-dim)]">{{ roomsEnvelope?.notice ?? roomsError }}</p>
          </div>

          <template v-else-if="roomsEnvelope?.data !== null && roomsEnvelope?.data !== undefined">
            <!-- Building Chips -->
            <div v-if="roomsEnvelope.data.buildings.length > 0" class="space-y-1.5">
              <p class="text-[11px] font-semibold uppercase tracking-wider text-[var(--hud-muted)]">
                教学楼快捷筛选
              </p>
              <div class="flex flex-wrap gap-1.5">
                <button
                  v-for="building in roomsEnvelope.data.buildings.slice(0, 6)"
                  :key="building.id"
                  type="button"
                  data-testid="room-building-pill"
                  class="inline-flex items-center gap-1 rounded-[6px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] px-2 py-1 text-[11px] font-medium text-[var(--hud-ink)] transition-colors hover:border-[var(--hud-blue,#0a84ff)]/45 hover:bg-[var(--hud-card-hover)] cursor-pointer"
                  @click="loadRooms(building.name, building.name)"
                >
                  <Building2 class="h-3 w-3 text-[var(--hud-muted)]" />
                  <span>{{ building.name }}</span>
                  <HBadge :color="campusBadgeColor(building.campus)" size="sm">
                    {{ building.campus }}
                  </HBadge>
                  <span
                    v-if="building.freeCount !== null"
                    class="font-semibold text-[var(--hud-ok,#3ddc84)] hud-tabular"
                  >
                    {{ building.freeCount }}空
                  </span>
                </button>
              </div>
            </div>

            <!-- Room Rows -->
            <div v-if="roomsEnvelope.data.rooms.length > 0" class="space-y-1.5">
              <p class="text-[11px] font-semibold uppercase tracking-wider text-[var(--hud-muted)] hud-tabular">
                教室列表（{{ roomsEnvelope.data.rooms.length }}）
              </p>
              <ul class="overflow-hidden rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] divide-y divide-[var(--hud-hairline)]">
                <li
                  v-for="(room, idx) in roomsEnvelope.data.rooms.slice(0, 6)"
                  :key="`room-${room.name}-${idx}`"
                  data-testid="room-result-row"
                  class="flex items-center justify-between gap-2 px-3 py-2 text-xs transition-colors hover:bg-[var(--hud-card-hover)]"
                >
                  <div class="min-w-0">
                    <div class="flex items-center gap-1.5">
                      <span class="truncate font-semibold text-[var(--hud-ink)]">{{ room.name }}</span>
                      <HBadge :color="campusBadgeColor(room.campus)" size="sm">
                        {{ room.campus }}
                      </HBadge>
                    </div>
                    <p class="mt-0.5 text-[11px] text-[var(--hud-dim)]">
                      <span v-if="room.building !== null">{{ room.building }}</span>
                      <span v-if="room.capacity !== null" class="ml-2 hud-tabular">
                        {{ room.capacity }} 座
                      </span>
                    </p>
                  </div>
                  <HBadge
                    :color="
                      room.isFree === true
                        ? 'success'
                        : room.isFree === false
                          ? 'warning'
                          : 'default'
                    "
                    size="sm"
                    dot
                  >
                    {{ room.status ?? (room.isFree === true ? "空闲" : "状态待核") }}
                  </HBadge>
                </li>
              </ul>
            </div>

            <p
              v-if="
                roomsEnvelope.data.buildings.length === 0 &&
                roomsEnvelope.data.rooms.length === 0
              "
              class="rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] px-3 py-4 text-center text-xs text-[var(--hud-dim)]"
            >
              未检索到匹配的教学楼或教室，请更换关键词重试。
            </p>
          </template>
        </div>

        <template #footer>
          <div class="flex items-center justify-between gap-2">
            <span class="text-[11px] text-[var(--hud-muted)]">按校区着色便于定位</span>
            <HButton
              variant="flat"
              color="primary"
              size="sm"
              data-testid="ask-rooms-btn"
              @click="askRoomsAssistant()"
            >
              <Sparkles class="h-3.5 w-3.5" />
              问助手
            </HButton>
          </div>
        </template>
      </HCard>

      <!-- Card 3: 体育场馆开放时段 -->
      <HCard hoverable data-testid="life-card-sports" class="flex flex-col">
        <template #header>
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-center gap-2">
              <div class="flex h-8 w-8 items-center justify-center rounded-[8px] bg-[var(--hud-warn,#ffd23f)]/15 text-[var(--hud-warn,#ffd23f)]">
                <Dumbbell class="h-4 w-4" />
              </div>
              <div>
                <div class="flex items-center gap-1.5">
                  <h3 class="text-[13px] font-semibold text-[var(--hud-ink)]">体育场馆开放时段</h3>
                </div>
                <p class="text-[11px] text-[var(--hud-muted)]">各校区运动场馆开放时间与提示</p>
              </div>
            </div>
            <HButton
              variant="ghost"
              color="default"
              size="sm"
              aria-label="刷新体育场馆开放时段"
              :loading="sportsLoading"
              @click="loadSports()"
            >
              <RefreshCw class="h-3.5 w-3.5" aria-hidden="true" />
            </HButton>
          </div>
        </template>

        <div class="space-y-3">
          <HSkeleton v-if="sportsLoading" :lines="4" height-class="h-4" />

          <div
            v-else-if="sportsError !== null || sportsEnvelope?.status === 'unavailable'"
            role="alert"
            class="rounded-[10px] border border-[var(--hud-warn,#ffd23f)]/30 bg-[var(--hud-warn,#ffd23f)]/10 p-3 text-xs"
          >
            <p class="font-medium text-[var(--hud-warn,#ffd23f)]">体育场馆数据暂不可达</p>
            <p class="mt-1 text-[var(--hud-dim)]">{{ sportsEnvelope?.notice ?? sportsError }}</p>
          </div>

          <template v-else-if="sportsEnvelope?.data !== null && sportsEnvelope?.data !== undefined">
            <div
              v-if="sportsEnvelope.data.semesterLabel !== null"
              data-testid="sports-semester-label"
              class="flex items-center justify-between rounded-[8px] border border-[var(--hud-warn,#ffd23f)]/25 bg-[var(--hud-warn,#ffd23f)]/10 px-3 py-2 text-xs text-[var(--hud-ink)]"
            >
              <span class="font-medium">{{ sportsEnvelope.data.semesterLabel }}</span>
              <HBadge color="warning" size="sm">只读查询</HBadge>
            </div>

            <ul
              v-if="sportsEnvelope.data.venues.length > 0"
              class="overflow-hidden rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] divide-y divide-[var(--hud-hairline)]"
            >
              <li
                v-for="(venue, idx) in sportsEnvelope.data.venues.slice(0, 6)"
                :key="`venue-${venue.name}-${idx}`"
                data-testid="sports-venue-row"
                class="px-3 py-2.5 text-xs transition-colors hover:bg-[var(--hud-card-hover)]"
              >
                <div class="flex items-start justify-between gap-2">
                  <div class="min-w-0">
                    <p class="font-semibold text-[var(--hud-ink)]">{{ venue.name }}</p>
                    <p v-if="venue.sportType !== null" class="text-[11px] text-[var(--hud-dim)]">
                      {{ venue.sportType }}
                    </p>
                  </div>
                  <HBadge :color="campusBadgeColor(venue.campus)" size="sm">
                    {{ venue.campus }}
                  </HBadge>
                </div>
                <p
                  v-if="venue.openHours !== null"
                  class="mt-1.5 flex items-center gap-1 font-medium text-[var(--hud-ink)] hud-tabular"
                >
                  <Clock class="h-3 w-3 shrink-0 text-[var(--hud-warn,#ffd23f)]" />
                  {{ venue.openHours }}
                </p>
                <p v-if="venue.notice !== null" class="mt-1 text-[11px] text-[var(--hud-dim)]">
                  {{ venue.notice }}
                </p>
              </li>
            </ul>

            <p
              v-else
              class="rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] px-3 py-4 text-center text-xs text-[var(--hud-dim)]"
            >
              暂无体育场馆开放时段信息。
            </p>
          </template>
        </div>

        <template #footer>
          <div class="flex items-center justify-between gap-2">
            <span class="text-[11px] text-[var(--hud-muted)]">严禁自动预约，仅展示时段</span>
            <HButton
              variant="flat"
              color="primary"
              size="sm"
              data-testid="ask-sports-btn"
              @click="askSportsAssistant()"
            >
              <Sparkles class="h-3.5 w-3.5" />
              问助手
            </HButton>
          </div>
        </template>
      </HCard>
    </div>
  </section>
</template>
