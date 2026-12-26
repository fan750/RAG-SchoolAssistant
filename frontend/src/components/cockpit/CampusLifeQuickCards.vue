<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";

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
import MagpieIcon from "../ui/MagpieIcon.vue";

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

const shuttleEnvelope = ref<CampusServiceEnvelope<CampusShuttleData> | null>(null);
const shuttleLoading = ref(false);
const shuttleError = ref<string | null>(null);

const QUICK_ROOM_BUILDINGS = ["博楼", "安楼", "广楼", "济事楼", "南楼", "北楼"] as const;

const roomQuery = ref("");
const activeBuildingFilter = ref<string | null>(null);
const roomsEnvelope = ref<CampusServiceEnvelope<CampusRoomsData> | null>(null);
const roomsLoading = ref(false);
const roomsError = ref<string | null>(null);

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
      shuttleError.value = "校车数据暂不可用";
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
      roomsError.value = "教室数据暂不可用";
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
      sportsError.value = "场馆数据暂不可用";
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
    <div class="flex items-center justify-between gap-2">
      <div class="flex items-center gap-2 text-[13.5px] font-semibold text-foreground">
        <MagpieIcon name="discover" :size="14" class="text-muted" />
        <h2>校园出行与场馆</h2>
      </div>
      <HButton
        variant="bordered"
        color="default"
        size="sm"
        :loading="shuttleLoading || roomsLoading || sportsLoading"
        data-testid="life-refresh-all-btn"
        @click="refreshAll()"
      >
        <MagpieIcon name="sync" :size="12" />
        刷新
      </HButton>
    </div>

    <div class="grid grid-cols-1 gap-4 lg:grid-cols-3">
      <!-- Card 1: 校车与短驳 -->
      <HCard hoverable data-testid="life-card-shuttle" class="flex flex-col">
        <template #header>
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-center gap-2">
              <span class="flex h-6 w-6 items-center justify-center rounded-lg bg-accent-soft text-accent-soft-foreground">
                <MagpieIcon name="requests" :size="13" />
              </span>
              <h3 class="text-[13.5px] font-semibold text-foreground">校车与短驳</h3>
            </div>
            <HButton
              variant="ghost"
              color="default"
              size="sm"
              aria-label="刷新校车"
              :loading="shuttleLoading"
              @click="loadShuttle()"
            >
              <MagpieIcon name="sync" :size="12" />
            </HButton>
          </div>
        </template>

        <div class="space-y-3">
          <HSkeleton v-if="shuttleLoading" :lines="4" height-class="h-4" />

          <div
            v-else-if="shuttleError !== null || shuttleEnvelope?.status === 'unavailable'"
            role="alert"
            class="rounded-2xl bg-warning-soft p-3 text-xs text-warning-soft-foreground"
          >
            {{ shuttleEnvelope?.notice ?? shuttleError }}
          </div>

          <template v-else-if="shuttleEnvelope?.data !== null && shuttleEnvelope?.data !== undefined">
            <div
              v-if="shuttleEnvelope.data.degradedNotice !== null"
              data-testid="shuttle-degraded-notice"
              class="flex items-start gap-2 rounded-2xl bg-warning-soft px-3 py-2 text-xs text-warning-soft-foreground"
            >
              <MagpieIcon name="warn" :size="13" class="mt-0.5" />
              <span>{{ shuttleEnvelope.data.degradedNotice }}</span>
            </div>

            <div v-if="shuttleEnvelope.data.nextBuses.length > 0" class="space-y-1.5">
              <p class="text-[11px] font-medium text-muted">即将发车</p>
              <ul class="overflow-hidden rounded-2xl bg-accent-soft divide-y divide-[var(--hud-hairline)]">
                <li
                  v-for="(bus, idx) in shuttleEnvelope.data.nextBuses.slice(0, 4)"
                  :key="`bus-${idx}`"
                  class="flex items-center justify-between gap-2 px-3 py-2 text-xs"
                >
                  <div class="min-w-0">
                    <p class="truncate font-semibold text-foreground">{{ bus.route }}</p>
                    <p v-if="bus.status !== null" class="text-[11px] text-muted">{{ bus.status }}</p>
                  </div>
                  <div class="flex shrink-0 items-center gap-1.5">
                    <HBadge v-if="bus.departureTime !== null" color="primary" size="sm">
                      <MagpieIcon name="clock" :size="11" />
                      <span class="hud-tabular">{{ bus.departureTime }}</span>
                    </HBadge>
                    <HBadge v-if="bus.seatsLeft !== null" color="success" size="sm">
                      <span class="hud-tabular">余 {{ bus.seatsLeft }}</span>
                    </HBadge>
                  </div>
                </li>
              </ul>
            </div>

            <div v-if="shuttleEnvelope.data.shuttleLines.length > 0" class="space-y-1.5">
              <p class="text-[11px] font-medium text-muted">班车线路</p>
              <ul class="overflow-hidden rounded-2xl bg-surface-secondary divide-y divide-[var(--hud-hairline)]">
                <li
                  v-for="(line, idx) in shuttleEnvelope.data.shuttleLines.slice(0, 5)"
                  :key="`line-${idx}`"
                  class="px-3 py-2 text-xs"
                >
                  <div class="flex items-center justify-between gap-2">
                    <span class="font-semibold text-foreground">{{ line.name }}</span>
                    <HBadge v-if="line.campus !== null" :color="campusBadgeColor(line.campus)" size="sm">
                      {{ line.campus }}
                    </HBadge>
                  </div>
                  <p v-if="line.direction !== null" class="mt-0.5 text-[11px] text-muted">
                    {{ line.direction }}
                  </p>
                  <p v-if="line.schedule !== null" class="mt-1 font-medium text-foreground hud-tabular">
                    {{ line.schedule }}
                  </p>
                  <p v-if="line.boardingPoint !== null" class="mt-0.5 text-[11px] text-muted">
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
              class="rounded-2xl bg-surface-secondary px-3 py-4 text-center text-xs text-muted"
            >
              暂无班次
            </p>
          </template>
        </div>

        <template #footer>
          <div class="flex items-center justify-end">
            <HButton
              variant="flat"
              color="primary"
              size="sm"
              data-testid="ask-shuttle-btn"
              @click="askShuttleAssistant()"
            >
              <MagpieIcon name="sessions" :size="12" />
              问助手
            </HButton>
          </div>
        </template>
      </HCard>

      <!-- Card 2: 教学楼与空教室 -->
      <HCard hoverable data-testid="life-card-rooms" class="flex flex-col">
        <template #header>
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-center gap-2">
              <span class="flex h-6 w-6 items-center justify-center rounded-lg bg-[var(--hud-cyan-tint)] text-[var(--hud-cyan-text)]">
                <MagpieIcon name="cube" :size="13" />
              </span>
              <h3 class="text-[13.5px] font-semibold text-foreground">教学楼与空教室</h3>
            </div>
            <HButton
              variant="ghost"
              color="default"
              size="sm"
              aria-label="刷新教室"
              :loading="roomsLoading"
              @click="loadRooms()"
            >
              <MagpieIcon name="sync" :size="12" />
            </HButton>
          </div>
        </template>

        <div class="space-y-3">
          <form class="flex items-center gap-1.5" @submit.prevent="loadRooms()">
            <div class="relative flex-1">
              <MagpieIcon
                name="search"
                :size="12"
                class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted"
              />
              <input
                v-model="roomQuery"
                type="text"
                aria-label="搜索教学楼或教室"
                data-testid="rooms-search-input"
                placeholder="南楼 / 济事楼..."
                class="h-8 w-full rounded-full bg-surface-secondary pl-8 pr-3 text-xs text-foreground placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/45"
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

          <div class="flex flex-wrap gap-1.5">
            <button
              v-for="b in QUICK_ROOM_BUILDINGS"
              :key="b"
              type="button"
              :class="[
                'rounded-full px-2.5 py-0.5 text-[10.5px] font-medium transition-colors cursor-pointer',
                roomQuery === b
                  ? 'bg-accent-soft text-accent-soft-foreground'
                  : 'bg-default text-muted hover:bg-default-hover hover:text-foreground',
              ]"
              @click="loadRooms(b)"
            >
              {{ b }}
            </button>
          </div>

          <HSkeleton v-if="roomsLoading" :lines="4" height-class="h-4" />

          <div
            v-else-if="roomsError !== null || roomsEnvelope?.status === 'unavailable'"
            role="alert"
            class="rounded-2xl bg-warning-soft p-3 text-xs text-warning-soft-foreground"
          >
            {{ roomsEnvelope?.notice ?? roomsError }}
          </div>

          <template v-else-if="roomsEnvelope?.data !== null && roomsEnvelope?.data !== undefined">
            <div v-if="roomsEnvelope.data.buildings.length > 0" class="flex flex-wrap gap-1.5">
              <button
                v-for="building in roomsEnvelope.data.buildings.slice(0, 6)"
                :key="building.id"
                type="button"
                data-testid="room-building-pill"
                class="inline-flex items-center gap-1 rounded-full bg-surface-secondary px-2.5 py-1 text-[11px] font-medium text-foreground transition-colors hover:bg-surface-hover cursor-pointer"
                @click="loadRooms(building.name, building.name)"
              >
                <span>{{ building.name }}</span>
                <HBadge :color="campusBadgeColor(building.campus)" size="sm">
                  {{ building.campus }}
                </HBadge>
                <span
                  v-if="building.freeCount !== null"
                  class="font-semibold text-success-soft-foreground hud-tabular"
                >
                  {{ building.freeCount }}空
                </span>
              </button>
            </div>

            <ul
              v-if="roomsEnvelope.data.rooms.length > 0"
              class="overflow-hidden rounded-2xl bg-surface-secondary divide-y divide-[var(--hud-hairline)]"
            >
              <li
                v-for="(room, idx) in roomsEnvelope.data.rooms.slice(0, 6)"
                :key="`room-${room.name}-${idx}`"
                data-testid="room-result-row"
                class="flex items-center justify-between gap-2 px-3 py-2 text-xs"
              >
                <div class="min-w-0">
                  <div class="flex items-center gap-1.5">
                    <span class="truncate font-semibold text-foreground">{{ room.name }}</span>
                    <HBadge :color="campusBadgeColor(room.campus)" size="sm">
                      {{ room.campus }}
                    </HBadge>
                  </div>
                  <p class="mt-0.5 text-[11px] text-muted">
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
                  {{ room.status ?? (room.isFree === true ? "空闲" : "待核") }}
                </HBadge>
              </li>
            </ul>

            <p
              v-if="
                roomsEnvelope.data.buildings.length === 0 &&
                roomsEnvelope.data.rooms.length === 0
              "
              class="rounded-2xl bg-surface-secondary px-3 py-3 text-xs text-muted"
            >
              {{ roomsEnvelope.notice ?? "点选教学楼或输入教室名查询实时空位" }}
            </p>
          </template>
        </div>

        <template #footer>
          <div class="flex items-center justify-end">
            <HButton
              variant="flat"
              color="primary"
              size="sm"
              data-testid="ask-rooms-btn"
              @click="askRoomsAssistant()"
            >
              <MagpieIcon name="sessions" :size="12" />
              问助手
            </HButton>
          </div>
        </template>
      </HCard>

      <!-- Card 3: 体育场馆 -->
      <HCard hoverable data-testid="life-card-sports" class="flex flex-col">
        <template #header>
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-center gap-2">
              <span class="flex h-6 w-6 items-center justify-center rounded-lg bg-[var(--hud-teal-tint)] text-[var(--hud-teal-text)]">
                <MagpieIcon name="pulse" :size="13" />
              </span>
              <h3 class="text-[13.5px] font-semibold text-foreground">体育场馆</h3>
            </div>
            <HButton
              variant="ghost"
              color="default"
              size="sm"
              aria-label="刷新体育场馆"
              :loading="sportsLoading"
              @click="loadSports()"
            >
              <MagpieIcon name="sync" :size="12" />
            </HButton>
          </div>
        </template>

        <div class="space-y-3">
          <HSkeleton v-if="sportsLoading" :lines="4" height-class="h-4" />

          <div
            v-else-if="sportsError !== null || sportsEnvelope?.status === 'unavailable'"
            role="alert"
            class="rounded-2xl bg-warning-soft p-3 text-xs text-warning-soft-foreground"
          >
            {{ sportsEnvelope?.notice ?? sportsError }}
          </div>

          <template v-else-if="sportsEnvelope?.data !== null && sportsEnvelope?.data !== undefined">
            <div
              v-if="sportsEnvelope.data.semesterLabel !== null"
              data-testid="sports-semester-label"
              class="flex items-center justify-between rounded-2xl bg-warning-soft px-3 py-1.5 text-xs text-warning-soft-foreground"
            >
              <span class="font-medium">{{ sportsEnvelope.data.semesterLabel }}</span>
              <HBadge color="warning" size="sm">只读</HBadge>
            </div>

            <ul
              v-if="sportsEnvelope.data.venues.length > 0"
              class="overflow-hidden rounded-2xl bg-surface-secondary divide-y divide-[var(--hud-hairline)]"
            >
              <li
                v-for="(venue, idx) in sportsEnvelope.data.venues.slice(0, 6)"
                :key="`venue-${venue.name}-${idx}`"
                data-testid="sports-venue-row"
                class="px-3 py-2.5 text-xs"
              >
                <div class="flex items-start justify-between gap-2">
                  <div class="min-w-0">
                    <p class="font-semibold text-foreground">{{ venue.name }}</p>
                    <p v-if="venue.sportType !== null" class="text-[11px] text-muted">
                      {{ venue.sportType }}
                    </p>
                  </div>
                  <HBadge :color="campusBadgeColor(venue.campus)" size="sm">
                    {{ venue.campus }}
                  </HBadge>
                </div>
                <p
                  v-if="venue.openHours !== null"
                  class="mt-1.5 flex items-center gap-1 font-medium text-foreground hud-tabular"
                >
                  <MagpieIcon name="clock" :size="11" class="text-muted" />
                  <span>{{ venue.openHours }}</span>
                </p>
                <p v-if="venue.notice !== null" class="mt-1 text-[11px] text-muted">
                  {{ venue.notice }}
                </p>
              </li>
            </ul>

            <p
              v-else
              class="rounded-2xl bg-surface-secondary px-3 py-4 text-center text-xs text-muted"
            >
              暂无场馆数据
            </p>
          </template>
        </div>

        <template #footer>
          <div class="flex items-center justify-end">
            <HButton
              variant="flat"
              color="primary"
              size="sm"
              data-testid="ask-sports-btn"
              @click="askSportsAssistant()"
            >
              <MagpieIcon name="sessions" :size="12" />
              问助手
            </HButton>
          </div>
        </template>
      </HCard>
    </div>
  </section>
</template>
