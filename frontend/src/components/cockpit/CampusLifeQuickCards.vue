<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";

import {
  type CampusRoomsData,
  type CampusShuttleData,
  type CampusSportsData,
  fetchCampusRooms,
  fetchCampusShuttle,
  fetchCampusSports,
} from "../../api/campus_deep";
import { type CampusServiceEnvelope } from "../../types/domain";
import { postNativeHudMessage } from "../../composables/useHudTheme";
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

const controller = new AbortController();
let roomController = new AbortController();
const checking = ref("");
const checkError = ref("");

function openSource(event: MouseEvent): void {
  const link = event.currentTarget as HTMLAnchorElement;
  if (postNativeHudMessage({ action: "openExternal", url: link.href })) event.preventDefault();
}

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

async function loadShuttle(): Promise<void> {
  shuttleLoading.value = true;
  try {
    const res = await fetchCampusShuttle({ signal: controller.signal });
    if (res.ok) {
      shuttleEnvelope.value = res.value;
      shuttleError.value = null;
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
  roomController.abort();
  roomController = new AbortController();
  const { signal } = roomController;
  roomsLoading.value = true;
  roomsError.value = null;
  checking.value = checkError.value = "";
  try {
    const res = await fetchCampusRooms(roomQuery.value, { building, signal });
    if (signal.aborted) return;
    if (res.ok) roomsEnvelope.value = res.value;
    else roomsError.value = res.reason;
  } catch {
    if (!signal.aborted) roomsError.value = "教室数据暂不可用";
  } finally {
    if (!signal.aborted) roomsLoading.value = false;
  }
}

async function checkRoom(name: string): Promise<void> {
  const { signal } = roomController;
  checking.value = name;
  checkError.value = "";
  try {
    const result = await fetchCampusRooms(name, { checkStatus: true, signal });
    if (signal.aborted) return;
    const match = result.ok && result.value.data?.rooms.find((room) => room.name === name);
    const envelope = roomsEnvelope.value;
    const data = envelope?.data;
    if (!match || !envelope || !data || match.isFree === null) {
      checkError.value = name + " 暂时无法核实";
      return;
    }
    roomsEnvelope.value = {
      ...envelope,
      data: { ...data, rooms: data.rooms.map((room) => room.name !== name ? room : {
        ...room, status: match.status, isFree: match.isFree, studyTime: match.studyTime ?? null, observedAt: match.observedAt ?? null,
      }) },
    };
  } catch {
    if (!signal.aborted) checkError.value = name + " 查询失败";
  } finally {
    if (!signal.aborted) checking.value = "";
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

function displayTime(value: string): string {
  if (!value.includes("T")) return value;
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return value;
  return date.toLocaleString("zh-CN", {
    month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Shanghai",
  });
}

const servicesBusy = computed(() => shuttleLoading.value || sportsLoading.value || roomsLoading.value);
const nextBuses = computed(() => (shuttleEnvelope.value?.data?.nextBuses ?? []).map((bus) => ({
  ...bus,
  departureAt: bus.departureTime?.includes("T") ? Date.parse(bus.departureTime) : Infinity,
})));
const now = ref(Date.now());
const upcomingBuses = computed(() => nextBuses.value.filter((bus) => bus.departureAt > now.value));
watch(nextBuses, (buses, _, onCleanup) => {
  now.value = Date.now();
  const timers = buses
    .filter(({ departureAt }) => Number.isFinite(departureAt) && departureAt > now.value)
    .map(({ departureAt }) => setTimeout(() => { now.value = Date.now(); }, departureAt - now.value));
  onCleanup(() => timers.forEach((timer) => clearTimeout(timer)));
});
const routes = computed(() => shuttleEnvelope.value?.data?.shuttleLines ?? []);
const buildings = computed(() => roomsEnvelope.value?.data?.buildings ?? []);
const rooms = computed(() => roomsEnvelope.value?.data?.rooms ?? []);
const venues = computed(() => sportsEnvelope.value?.data?.venues ?? []);

onMounted(() => {
  if (props.autoLoad) {
    void refreshAll();
  }
});

onUnmounted(() => {
  controller.abort();
  roomController.abort();
});
</script>

<template>
  <div class="pt-split travel">
    <section class="pt-panel shuttle" data-testid="life-card-shuttle">
      <div class="pt-head">
        <h2>校车与短驳</h2>
        <button type="button" class="pt-tool ml-auto" aria-label="刷新校车" :disabled="shuttleLoading" @click="loadShuttle()">
          <MagpieIcon name="sync" :class="{ 'animate-spin': shuttleLoading }" :size="14" />
        </button>
        <button type="button" class="pt-action" data-testid="life-refresh-all-btn" :disabled="servicesBusy" @click="refreshAll">刷新全部</button>
      </div>
      <div class="pt-scroll" aria-live="polite">
        <HSkeleton v-if="shuttleLoading && !shuttleEnvelope" :lines="5" />
        <p v-if="shuttleError" role="alert" class="notice">
          {{ shuttleError }}{{ routes.length ? "，以下为上次查询的时刻表" : "" }}
        </p>
        <p v-else-if="upcomingBuses.length < nextBuses.length" class="notice">有班次已发车，请刷新</p>
        <div v-if="!shuttleError && upcomingBuses.length" class="departures">
          <h3>即将发车</h3>
          <div v-for="(bus, i) in upcomingBuses" :key="i" class="bus">
            <time v-if="bus.departureTime" class="text-accent-soft-foreground">{{ displayTime(bus.departureTime) }}</time>
            <div>
              <strong>{{ bus.fromCampus && bus.toCampus ? bus.fromCampus + " → " + bus.toCampus : bus.route }}</strong>
              <p v-if="bus.status" class="pt-muted">{{ bus.status }}</p>
            </div>
            <span v-if="bus.seatsLeft !== null" class="pt-muted ml-auto">剩 {{ bus.seatsLeft }} 座</span>
          </div>
        </div>
        <p v-if="!shuttleError && (shuttleEnvelope?.data?.degradedNotice || shuttleEnvelope?.notice)" class="notice" data-testid="shuttle-degraded-notice">
          {{ shuttleEnvelope.data?.degradedNotice ?? shuttleEnvelope.notice }}
        </p>
        <div v-else-if="!nextBuses.length && !routes.length && !shuttleLoading && !shuttleError" class="pt-muted">
          {{ shuttleEnvelope?.status === "ok" ? "暂无班次" : "班次待核实" }}
        </div>
        <article v-for="(line, i) in routes" :key="i" class="route" data-testid="shuttle-route">
          <strong>{{ line.name }}</strong>
          <div v-if="line.direction && line.name !== line.direction">{{ line.direction }}</div>
          <p v-if="line.boardingPoint" class="pt-muted">上车点 · {{ line.boardingPoint }}</p>
          <div v-if="line.schedule" class="schedule">
            <time v-for="(slot, j) in line.schedule.split(' / ')" :key="j">{{ slot }}</time>
          </div>
          <p v-if="line.note" class="pt-muted">{{ line.note }}</p>
        </article>
      </div>
      <div class="links">
        <a href="https://1.tongji.edu.cn/workbench" rel="noopener noreferrer" target="_blank" @click="openSource">
          校车平台 <MagpieIcon name="open" :size="11" />
        </a>
      </div>
    </section>

    <div class="destinations">
      <section class="pt-panel" data-testid="life-card-rooms">
        <div class="pt-head">
          <h2>教室查询</h2>
          <button type="button" class="pt-tool ml-auto" aria-label="刷新教室"
            :disabled="roomsLoading" @click="loadRooms(roomQuery, activeBuildingFilter ?? undefined)">
            <MagpieIcon name="sync" :class="{ 'animate-spin': roomsLoading }" :size="14" />
          </button>
        </div>
        <form class="flex items-center gap-2" @submit.prevent="loadRooms()">
          <input v-model="roomQuery" data-testid="rooms-search-input" class="pt-input min-w-0 flex-1" aria-label="搜索教室" placeholder="教学楼或教室名" type="search" />
          <button type="submit" data-testid="rooms-search-submit" class="pt-action">搜索</button>
        </form>
        <div class="room-picks">
          <button v-for="b in QUICK_ROOM_BUILDINGS" :key="b" type="button" :aria-pressed="roomQuery === b" @click="loadRooms(b)">{{ b }}</button>
        </div>
        <div class="pt-scroll" aria-live="polite">
          <HSkeleton v-if="roomsLoading" :lines="2" />
          <p v-else-if="roomsError || roomsEnvelope?.status === 'unavailable'" role="alert" class="notice">
            {{ roomsError || "教室查询暂不可用" }}
          </p>
          <template v-else>
            <p v-if="checkError" role="alert" class="notice">{{ checkError }}</p>
            <div v-for="(room, i) in rooms" :key="i" class="room" data-testid="room-result-row">
              <div class="min-w-0">
                <strong>{{ room.name }}</strong>
                <p class="pt-muted">{{ [room.campus === '未知' ? '' : room.campus, room.capacity === null ? '' : room.capacity + ' 座', room.studyTime].filter(Boolean).join(' · ') }}</p>
              </div>
              <button v-if="room.isFree === null" type="button" class="pt-action shrink-0"
                :aria-label="'核实 ' + room.name" :disabled="!!checking" @click="checkRoom(room.name)">
                {{ checking === room.name ? "查询中…" : "查状态" }}
              </button>
              <span v-else class="text-xs" :class="room.isFree ? 'text-success-soft-foreground' : 'text-muted'">
                {{ room.status ?? (room.isFree ? "空闲" : "不可用") }}
              </span>
            </div>
            <p v-if="!rooms.length && roomQuery" class="pt-muted">{{ roomsEnvelope?.status === 'ok' ? "没有匹配教室" : "教室状态待核实" }}</p>
            <div v-if="buildings.length">
              <button v-for="b in buildings" :key="b.id" type="button" class="room w-full" data-testid="room-building-pill" @click="loadRooms(b.name, b.name)">
                {{ b.name }}
                <span class="pt-muted">{{ b.campus }}{{ b.freeCount === null ? "" : " · 空闲 " + b.freeCount }}</span>
              </button>
            </div>
          </template>
        </div>
      </section>

      <section class="pt-panel" data-testid="life-card-sports">
        <div class="pt-head">
          <h2>体育场馆</h2>
          <button type="button" class="pt-tool ml-auto" aria-label="刷新体育场馆" :disabled="sportsLoading" @click="loadSports">
            <MagpieIcon name="sync" :class="{ 'animate-spin': sportsLoading }" :size="14" />
          </button>
        </div>
        <div class="pt-scroll">
          <HSkeleton v-if="sportsLoading && !sportsEnvelope" :lines="3" />
          <p v-else-if="sportsError || sportsEnvelope?.status === 'unavailable'" class="notice" role="alert">
            {{ sportsError || "场馆信息暂不可用" }}
          </p>
          <template v-else-if="sportsEnvelope">
            <div v-if="sportsEnvelope.data?.semesterLabel" class="pt-muted" data-testid="sports-semester-label">{{ sportsEnvelope.data.semesterLabel }}</div>
            <article v-for="(venue, i) in venues" :key="i" data-testid="sports-venue-row" class="venue">
              <div class="flex justify-between gap-2">
                <strong>{{ venue.name }}</strong>
                <span v-if="venue.campus !== '未知'" class="pt-muted shrink-0">{{ venue.campus }}</span>
              </div>
              <time v-if="venue.openHours">{{ venue.openHours }}</time>
              <p class="pt-muted">{{ [venue.sportType, venue.location, venue.status, venue.notice]
                .filter((field) => field && !venue.name.includes(field)).join(" · ") }}</p>
            </article>
            <p v-if="!venues.length" class="pt-muted">暂未查到场馆</p>
          </template>
        </div>
        <div class="links">
          <a href="https://stadium.tongji.edu.cn/" target="_blank" rel="noopener noreferrer" @click="openSource">场馆预约 <MagpieIcon name="open" :size="11" /></a>
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.travel { font-size: 13px; overflow-wrap: anywhere; }
.travel strong { font-weight: 560; }
.travel button:enabled, .travel a { cursor: pointer; }
.travel button:disabled { opacity: .5; }
.travel time { font-variant-numeric: tabular-nums; }
.travel h3 { padding-block: 5px 8px; font-size: 12px; color: var(--muted); }
.room-picks button:hover, .links a:hover, .travel button.room:hover { color: var(--foreground); }
.room, .bus, .links { display: flex; gap: 10px; align-items: center; }
.room { justify-content: space-between; padding-block: 7px; text-align: left; }
.travel button.room { color: var(--muted); }
.room-picks { display: flex; flex-wrap: wrap; gap: 4px 10px; padding-block: 9px; color: var(--muted); font-size: 12px; }
.room-picks button[aria-pressed=true] { color: var(--accent-soft-foreground); }
.bus { padding: 4px 0 10px; }
.bus time { font-size: 20px; letter-spacing: -.3px; font-weight: 590; }
.route { display: grid; gap: 5px; padding: 12px 0 16px; }
.route strong { font-size: 14px; }
.schedule { display: flex; flex-wrap: wrap; gap: 4px 14px; font-size: 13px; line-height: 1.65; font-weight: 510; }
.venue { padding-block: 9px; }
.notice { color: var(--muted); font-size: 12px; margin-bottom: 6px; line-height: 1.65; }
.links { min-height: 38px; padding-bottom: 6px; }
.links a { display: inline-flex; align-items: center; gap: 5px; color: var(--muted); font-size: 12px; }
.destinations { display: grid; grid-template-rows: minmax(0, 1.18fr) minmax(0, 1fr); gap: var(--pt-gap); min-height: 0; min-width: 0; }
@container portal (min-width: 680px) {
  .pt-split.travel { grid-template-columns: minmax(0, 1.22fr) minmax(290px, 1fr); }
}
@container portal (max-width: 679px) {
  .destinations { grid-template-rows: auto auto; }
}
</style>
