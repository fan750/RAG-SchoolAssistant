<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import {
  AlertTriangle,
  Bell,
  BellOff,
  BellRing,
  Calendar,
  CheckCircle2,
  Compass,
  ExternalLink,
  MapPin,
  Navigation,
  Pencil,
  RefreshCw,
  X,
} from "lucide-vue-next";

import {
  EVENT_TYPE_CODES,
  type EventItemSummary,
  type EventTypeCode,
  type MyEventSubscriptionItem,
  type UpdatedCampusEventResult,
  type VenueItem,
  type VenueNavigation,
  fetchCampusEvents,
  fetchMyEventSubscriptions,
  fetchVenueNavigation,
  fetchVenues,
  subscribeToEvent,
  unsubscribeFromEvent,
  updateCampusEvent,
} from "../../api/ops_and_events";
import { useAuthStore } from "../../composables/useAuthStore";
import HBadge from "../ui/HBadge.vue";
import HButton from "../ui/HButton.vue";
import HCard from "../ui/HCard.vue";
import HSkeleton from "../ui/HSkeleton.vue";

const props = withDefaults(
  defineProps<{
    authenticated: boolean;
    events?: readonly EventItemSummary[] | undefined;
    autoLoad?: boolean;
    currentUserId?: string | null | undefined;
    canEditAll?: boolean;
  }>(),
  {
    events: undefined,
    autoLoad: true,
    currentUserId: undefined,
    canEditAll: false,
  },
);

const emit = defineEmits<{
  "request-login": [];
  "event-updated": [event: UpdatedCampusEventResult];
}>();

const auth = useAuthStore();
const controller = new AbortController();

const fetchedEvents = ref<readonly EventItemSummary[]>([]);
const updatedOverrides = ref<Record<string, EventItemSummary>>({});
const eventsLoading = ref(false);
const eventsError = ref<string | null>(null);

const subscriptions = ref<readonly MyEventSubscriptionItem[]>([]);
const subscriptionsLoading = ref(false);
const subscriptionsError = ref<string | null>(null);
const togglingEventId = ref<string | null>(null);
const actionBanner = ref<string | null>(null);
const actionError = ref<string | null>(null);

// Venues & D-3 Navigation Drawer
const venues = ref<readonly VenueItem[]>([]);
const venuesLoading = ref(false);
const activeNavigation = ref<VenueNavigation | null>(null);
const activeNavigationVenueId = ref<string | null>(null);
const navigationLoading = ref(false);
const navigationError = ref<string | null>(null);

// Owner Edit State (BR-10)
const editingEventId = ref<string | null>(null);
const editTitle = ref("");
const editEventType = ref<EventTypeCode>("lecture");
const editStartsAt = ref("");
const editValidUntil = ref("");
const editLocationText = ref("");
const editBodyText = ref("");
const editRegistrationUrl = ref("");
const editSubmitting = ref(false);
const editError = ref<string | null>(null);

const EVENT_TYPE_LABELS: Readonly<Record<string, string>> = {
  lecture: "学术讲座",
  competition: "学科竞赛",
  club: "社团活动",
  notice: "校园公告",
};

const effectiveUserId = computed<string | null>(() => {
  if (props.currentUserId !== undefined) {
    return props.currentUserId;
  }
  return auth.currentUser.value?.userId ?? null;
});

const isAdminUser = computed<boolean>(() => {
  if (props.canEditAll) {
    return true;
  }
  const roles = auth.currentUser.value?.roles ?? [];
  return roles.includes("kb_admin") || roles.includes("sys_admin");
});

const displayEvents = computed<readonly EventItemSummary[]>(() => {
  const source = props.events !== undefined ? props.events : fetchedEvents.value;
  return source.map((item) => updatedOverrides.value[item.eventId] ?? item);
});

const subscriptionByEventId = computed<ReadonlyMap<string, MyEventSubscriptionItem>>(() => {
  const map = new Map<string, MyEventSubscriptionItem>();
  for (const sub of subscriptions.value) {
    map.set(sub.eventId, sub);
  }
  return map;
});

const activeSubscriptions = computed<readonly MyEventSubscriptionItem[]>(() =>
  subscriptions.value.filter((sub) => sub.status === "active"),
);

const updatedSubscriptionsCount = computed<number>(
  () =>
    activeSubscriptions.value.filter((sub) =>
      sub.notifications.some((n) => n.triggerReason === "event_updated"),
    ).length,
);

function eventTypeLabel(eventType: string): string {
  return EVENT_TYPE_LABELS[eventType] ?? eventType;
}

function isSubscribed(eventId: string): boolean {
  const sub = subscriptionByEventId.value.get(eventId);
  return sub?.status === "active";
}

function getLatestUpdateNotification(
  eventId: string,
): { readonly reason: string; readonly sentAt: string | null } | null {
  const sub = subscriptionByEventId.value.get(eventId);
  if (sub === undefined || sub.notifications.length === 0) {
    return null;
  }
  const updated = sub.notifications.find((item) => item.triggerReason === "event_updated");
  const target = updated ?? sub.notifications[0];
  if (target === undefined) {
    return null;
  }
  return {
    reason: target.triggerReason,
    sentAt: target.sentAt,
  };
}

function canEditEvent(event: EventItemSummary): boolean {
  if (!props.authenticated) {
    return false;
  }
  if (isAdminUser.value) {
    return true;
  }
  return (
    effectiveUserId.value !== null &&
    event.organizerUserId !== undefined &&
    event.organizerUserId === effectiveUserId.value
  );
}

function resolveVenueIdForEvent(event: EventItemSummary): string | null {
  if (event.venueId !== undefined && event.venueId !== null && event.venueId.length > 0) {
    return event.venueId;
  }
  const matched = venues.value.find(
    (venue) =>
      event.locationText.includes(venue.name) ||
      venue.name.includes(event.locationText) ||
      event.locationText.includes(venue.campus),
  );
  if (matched !== undefined) {
    return matched.venueId;
  }
  return venues.value[0]?.venueId ?? null;
}

function normalizeEventTypeCode(raw: string): EventTypeCode {
  for (const code of EVENT_TYPE_CODES) {
    if (code === raw) {
      return code;
    }
  }
  return "lecture";
}

function toLocalDateTimeInput(isoString: string): string {
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) {
    return isoString.slice(0, 16);
  }
  const pad = (n: number): string => String(n).padStart(2, "0");
  return `${parsed.getFullYear()}-${pad(parsed.getMonth() + 1)}-${pad(parsed.getDate())}T${pad(parsed.getHours())}:${pad(parsed.getMinutes())}`;
}

async function loadPublicEvents(): Promise<void> {
  if (props.events !== undefined) {
    return;
  }
  eventsLoading.value = true;
  eventsError.value = null;
  try {
    const res = await fetchCampusEvents({ signal: controller.signal });
    if (res.ok) {
      fetchedEvents.value = res.value;
    } else {
      eventsError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      eventsError.value = "加载校园活动列表失败。";
    }
  } finally {
    eventsLoading.value = false;
  }
}

async function loadVenues(): Promise<void> {
  venuesLoading.value = true;
  try {
    const res = await fetchVenues({ signal: controller.signal });
    if (res.ok) {
      venues.value = res.value;
    }
  } catch {
    // Public venue catalog is optional when offline.
  } finally {
    venuesLoading.value = false;
  }
}

async function loadMySubscriptions(): Promise<void> {
  if (!props.authenticated) {
    subscriptions.value = [];
    subscriptionsError.value = null;
    return;
  }
  subscriptionsLoading.value = true;
  subscriptionsError.value = null;
  try {
    const res = await fetchMyEventSubscriptions({ signal: controller.signal });
    if (res.ok) {
      subscriptions.value = res.value;
    } else {
      subscriptionsError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      subscriptionsError.value = "加载我的活动订阅列表失败。";
    }
  } finally {
    subscriptionsLoading.value = false;
  }
}

async function handleToggleSubscription(event: EventItemSummary): Promise<void> {
  if (!props.authenticated) {
    emit("request-login");
    return;
  }
  togglingEventId.value = event.eventId;
  actionBanner.value = null;
  actionError.value = null;
  const currentlyActive = isSubscribed(event.eventId);

  try {
    if (currentlyActive) {
      const res = await unsubscribeFromEvent(event.eventId, { signal: controller.signal });
      if (res.ok) {
        subscriptions.value = subscriptions.value.map((sub) =>
          sub.eventId === event.eventId ? { ...sub, status: "cancelled" } : sub,
        );
        actionBanner.value = `已取消订阅「${event.title}」。`;
      } else {
        actionError.value = res.reason;
      }
    } else {
      const res = await subscribeToEvent(event.eventId, { signal: controller.signal });
      if (res.ok) {
        const existing = subscriptionByEventId.value.get(event.eventId);
        if (existing !== undefined) {
          subscriptions.value = subscriptions.value.map((sub) =>
            sub.eventId === event.eventId ? { ...sub, status: "active" } : sub,
          );
        } else {
          subscriptions.value = [
            {
              subscriptionId: res.value.subscriptionId,
              eventId: event.eventId,
              title: event.title,
              startsAt: event.startsAt,
              locationText: event.locationText,
              status: "active",
              notifications: [],
            },
            ...subscriptions.value,
          ];
        }
        actionBanner.value = `已订阅「${event.title}」，活动变更时将收到通知提醒。`;
      } else {
        actionError.value = res.reason;
      }
    }
  } catch {
    if (!controller.signal.aborted) {
      actionError.value = "订阅状态更新失败，请稍后重试。";
    }
  } finally {
    togglingEventId.value = null;
  }
}

async function openVenueNavigation(venueId: string, simulateMapOutage = false): Promise<void> {
  activeNavigationVenueId.value = venueId;
  navigationLoading.value = true;
  navigationError.value = null;
  try {
    const res = await fetchVenueNavigation(venueId, {
      simulateMapOutage,
      signal: controller.signal,
    });
    if (res.ok) {
      activeNavigation.value = res.value;
    } else {
      activeNavigation.value = null;
      navigationError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      activeNavigation.value = null;
      navigationError.value = "获取场馆路线失败，请稍后重试。";
    }
  } finally {
    navigationLoading.value = false;
  }
}

function handleOpenEventNavigation(event: EventItemSummary): void {
  const venueId = resolveVenueIdForEvent(event);
  if (venueId === null) {
    navigationError.value = `活动「${event.title}」暂未关联场馆坐标，请参考文本地点：${event.locationText}`;
    activeNavigation.value = null;
    activeNavigationVenueId.value = null;
    return;
  }
  void openVenueNavigation(venueId, false);
}

function closeNavigationDrawer(): void {
  activeNavigation.value = null;
  activeNavigationVenueId.value = null;
  navigationError.value = null;
}

function startEditEvent(event: EventItemSummary): void {
  editingEventId.value = event.eventId;
  editTitle.value = event.title;
  editEventType.value = normalizeEventTypeCode(event.eventType);
  editStartsAt.value = toLocalDateTimeInput(event.startsAt);
  editValidUntil.value = toLocalDateTimeInput(event.validUntil);
  editLocationText.value = event.locationText;
  editBodyText.value = event.bodyText ?? `${event.title} · 地点：${event.locationText}`;
  editRegistrationUrl.value = event.registrationUrl ?? "";
  editError.value = null;
}

function cancelEditEvent(): void {
  editingEventId.value = null;
  editError.value = null;
}

async function submitEditEvent(event: EventItemSummary): Promise<void> {
  editError.value = null;
  actionBanner.value = null;
  const title = editTitle.value.trim();
  const locationText = editLocationText.value.trim();
  const bodyText = editBodyText.value.trim();
  if (title.length === 0 || locationText.length === 0 || bodyText.length === 0) {
    editError.value = "活动标题、地点和详情说明均不能为空。";
    return;
  }

  const startsDate = new Date(editStartsAt.value);
  const validDate = new Date(editValidUntil.value);
  if (Number.isNaN(startsDate.getTime()) || Number.isNaN(validDate.getTime())) {
    editError.value = "请填写有效的开始时间与有效期截止时间。";
    return;
  }
  if (validDate.getTime() < startsDate.getTime()) {
    editError.value = "有效期截止时间不能早于活动开始时间（AC-05c）。";
    return;
  }

  editSubmitting.value = true;
  try {
    const regUrl = editRegistrationUrl.value.trim();
    const res = await updateCampusEvent(
      event.eventId,
      {
        title,
        event_type: editEventType.value,
        starts_at: startsDate.toISOString(),
        valid_until: validDate.toISOString(),
        location_text: locationText,
        body_text: bodyText,
        venue_id: event.venueId ?? null,
        registration_url: regUrl.length > 0 ? regUrl : null,
        source_url: event.sourceUrl ?? null,
      },
      { signal: controller.signal },
    );
    if (res.ok) {
      updatedOverrides.value = {
        ...updatedOverrides.value,
        [event.eventId]: res.value,
      };
      editingEventId.value = null;
      actionBanner.value = `已更新活动「${res.value.title}」，并向 ${res.value.notifiedSubscribers} 位订阅师生发送变更提醒。`;
      emit("event-updated", res.value);
      if (props.authenticated) {
        void loadMySubscriptions();
      }
    } else {
      editError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      editError.value = "保存活动变更失败，请确认具备活动组织者权限。";
    }
  } finally {
    editSubmitting.value = false;
  }
}

function formatDisplayTime(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) {
    return iso.replace("T", " ").slice(0, 16);
  }
  const pad = (n: number): string => String(n).padStart(2, "0");
  return `${parsed.getFullYear()}-${pad(parsed.getMonth() + 1)}-${pad(parsed.getDate())} ${pad(parsed.getHours())}:${pad(parsed.getMinutes())}`;
}

async function refreshPanel(): Promise<void> {
  const tasks: Promise<void>[] = [loadPublicEvents(), loadVenues()];
  if (props.authenticated) {
    tasks.push(loadMySubscriptions());
  }
  await Promise.all(tasks);
}

watch(
  () => props.authenticated,
  (isAuthed) => {
    if (isAuthed) {
      if (props.autoLoad) {
        void loadMySubscriptions();
      }
    } else {
      subscriptions.value = [];
      subscriptionsError.value = null;
      editingEventId.value = null;
    }
  },
);

onMounted(() => {
  if (props.autoLoad) {
    void refreshPanel();
  }
});

onUnmounted(() => {
  controller.abort();
});
</script>

<template>
  <div class="space-y-4" data-testid="event-discovery-sub-panel">
    <!-- Top Header & Subscription Summary -->
    <HCard tone="tinted">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="flex items-center gap-2.5">
          <span
            class="flex h-8 w-8 items-center justify-center rounded-[8px] bg-[var(--hud-blue,#0a84ff)]/15 text-[var(--hud-blue,#0a84ff)]"
          >
            <BellRing class="h-4 w-4" aria-hidden="true" />
          </span>
          <div>
            <div class="flex flex-wrap items-center gap-2">
              <h2 class="text-[13px] font-semibold text-[var(--hud-ink)]">活动订阅与场馆路线导航</h2>
              <HBadge v-if="authenticated" color="primary" size="sm" dot>
                <span class="hud-tabular">已订阅 {{ activeSubscriptions.length }} 场</span>
              </HBadge>
              <HBadge
                v-if="authenticated && updatedSubscriptionsCount > 0"
                color="warning"
                size="sm"
                dot
              >
                <span class="hud-tabular">{{ updatedSubscriptionsCount }} 条变更提醒</span>
              </HBadge>
            </div>
            <p class="mt-0.5 text-[11px] text-[var(--hud-dim)]">
              订阅感兴趣的同济讲座与校园活动，变更即时提醒；点击场馆路线可查看在线地图或 D-3 文本降级指引。
            </p>
          </div>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <HButton
            v-if="!authenticated"
            variant="solid"
            color="primary"
            size="sm"
            data-testid="login-for-subs-btn"
            @click="emit('request-login')"
          >
            登录后订阅活动提醒
          </HButton>
          <HButton
            variant="bordered"
            color="default"
            size="sm"
            :loading="eventsLoading || subscriptionsLoading || venuesLoading"
            @click="refreshPanel"
          >
            <RefreshCw class="h-3.5 w-3.5" aria-hidden="true" />
            刷新
          </HButton>
        </div>
      </div>

      <!-- Active Subscriptions Strip -->
      <div
        v-if="authenticated && activeSubscriptions.length > 0"
        class="mt-3.5 border-t border-[var(--hud-hairline)] pt-3 space-y-2"
        data-testid="active-subscriptions-strip"
      >
        <p class="text-[11px] font-semibold uppercase tracking-wide text-[var(--hud-muted)]">
          我的活跃订阅
        </p>
        <div class="flex flex-wrap gap-2">
          <div
            v-for="sub in activeSubscriptions"
            :key="sub.subscriptionId"
            class="inline-flex flex-wrap items-center gap-1.5 rounded-[6px] border border-[var(--hud-blue,#0a84ff)]/30 bg-[var(--hud-blue,#0a84ff)]/10 px-2.5 py-1 text-xs text-[var(--hud-ink)]"
          >
            <Bell class="h-3.5 w-3.5 text-[var(--hud-blue,#0a84ff)]" aria-hidden="true" />
            <span class="font-medium">{{ sub.title }}</span>
            <HBadge
              v-if="sub.notifications.some((n) => n.triggerReason === 'event_updated')"
              color="warning"
              size="sm"
              data-testid="change-notification-badge"
            >
              活动已更新
            </HBadge>
          </div>
        </div>
      </div>
    </HCard>

    <!-- Status / Error Banners -->
    <div
      v-if="actionBanner"
      role="status"
      class="rounded-[10px] border border-[var(--hud-ok,#3ddc84)]/30 bg-[var(--hud-ok,#3ddc84)]/12 px-3.5 py-2.5 text-xs font-medium text-[var(--hud-ok,#3ddc84)]"
    >
      {{ actionBanner }}
    </div>

    <div
      v-if="actionError || eventsError || subscriptionsError"
      role="alert"
      class="rounded-[10px] border border-[var(--hud-crit,#ff453a)]/35 bg-[var(--hud-crit,#ff453a)]/12 px-3.5 py-2.5 text-xs text-[var(--hud-crit,#ff453a)]"
    >
      {{ actionError ?? eventsError ?? subscriptionsError }}
    </div>

    <!-- Inline Venue Navigation Drawer / Card (D-3) -->
    <HCard
      v-if="navigationLoading || activeNavigation !== null || navigationError !== null"
      data-testid="venue-navigation-panel"
      tone="default"
    >
      <template #header>
        <div class="flex items-center justify-between gap-2">
          <div class="flex items-center gap-2">
            <Compass class="h-4 w-4 text-[var(--hud-blue,#0a84ff)]" aria-hidden="true" />
            <h3 class="text-[13px] font-semibold text-[var(--hud-ink)]">
              场馆路线导航
              <span v-if="activeNavigation" class="font-normal text-[var(--hud-dim)]">
                · {{ activeNavigation.name }}
              </span>
            </h3>
          </div>
          <HButton
            variant="ghost"
            color="default"
            size="sm"
            aria-label="收起场馆路线"
            @click="closeNavigationDrawer"
          >
            <X class="h-3.5 w-3.5" aria-hidden="true" />
            收起路线
          </HButton>
        </div>
      </template>

      <HSkeleton v-if="navigationLoading" :lines="3" />

      <div
        v-else-if="navigationError !== null"
        role="alert"
        class="rounded-[10px] border border-[var(--hud-warn,#ffd23f)]/30 bg-[var(--hud-warn,#ffd23f)]/10 px-3.5 py-2.5 text-xs text-[var(--hud-warn,#ffd23f)]"
      >
        {{ navigationError }}
      </div>

      <div v-else-if="activeNavigation !== null" class="space-y-3.5">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex flex-wrap items-center gap-2">
            <HBadge color="primary" size="sm">{{ activeNavigation.campus }}</HBadge>
            <HBadge
              :color="activeNavigation.mapStatus === 'ok' ? 'success' : 'warning'"
              size="sm"
              dot
            >
              {{
                activeNavigation.mapStatus === "ok"
                  ? "在线地图可用"
                  : "D-3 降级模式 · 文本指引"
              }}
            </HBadge>
          </div>

          <span
            v-if="activeNavigation.latitude !== null && activeNavigation.longitude !== null"
            class="text-[11px] font-mono text-[var(--hud-muted)] hud-tabular"
          >
            {{ activeNavigation.latitude.toFixed(4) }}, {{ activeNavigation.longitude.toFixed(4) }}
          </span>
        </div>

        <p class="flex items-center gap-1.5 text-xs text-[var(--hud-dim)]">
          <MapPin class="h-3.5 w-3.5 text-[var(--hud-muted)] shrink-0" aria-hidden="true" />
          <span>{{ activeNavigation.address }}</span>
        </p>

        <!-- map_status === "ok" -->
        <div
          v-if="activeNavigation.mapStatus === 'ok'"
          data-testid="venue-map-ok-box"
          class="rounded-[10px] border border-[var(--hud-ok,#3ddc84)]/30 bg-[var(--hud-ok,#3ddc84)]/10 p-3.5 space-y-2.5"
        >
          <div class="flex flex-wrap items-center justify-between gap-2">
            <p class="flex items-center gap-1.5 text-xs font-medium text-[var(--hud-ok,#3ddc84)]">
              <CheckCircle2 class="h-4 w-4 text-[var(--hud-ok,#3ddc84)]" aria-hidden="true" />
              坐标定位已就绪，可直接跳转外部地图导航
            </p>
            <a
              :href="activeNavigation.mapUrl"
              target="_blank"
              rel="noopener noreferrer"
              data-testid="venue-map-link"
              class="inline-flex items-center gap-1 rounded-[6px] bg-[var(--hud-blue,#0a84ff)] px-3 py-1.5 text-xs font-medium text-white transition-all hover:brightness-110"
            >
              打开地图导航
              <ExternalLink class="h-3.5 w-3.5" aria-hidden="true" />
            </a>
          </div>
          <p class="text-xs text-[var(--hud-dim)] leading-relaxed">
            步行文字参考：{{ activeNavigation.fallbackDirections }}
          </p>
          <div v-if="activeNavigationVenueId !== null" class="pt-1">
            <HButton
              variant="ghost"
              color="warning"
              size="sm"
              @click="openVenueNavigation(activeNavigationVenueId, true)"
            >
              预览地图不可用时的 D-3 降级指引
            </HButton>
          </div>
        </div>

        <!-- map_status === "degraded" -->
        <div
          v-else
          role="status"
          data-testid="venue-degraded-banner"
          class="rounded-[10px] border border-[var(--hud-warn,#ffd23f)]/35 bg-[var(--hud-warn,#ffd23f)]/10 p-3.5 space-y-2"
        >
          <div class="flex items-center gap-2 text-xs font-semibold text-[var(--hud-warn,#ffd23f)]">
            <AlertTriangle class="h-4 w-4 text-[var(--hud-warn,#ffd23f)] shrink-0" aria-hidden="true" />
            <span>地图服务暂不可用或缺少坐标，已自动降级为文本路线指引 (D-3)</span>
          </div>
          <p class="text-xs text-[var(--hud-ink)] leading-relaxed">
            {{ activeNavigation.fallbackDirections }}
          </p>
        </div>
      </div>
    </HCard>

    <!-- Event List -->
    <HCard v-if="eventsLoading && displayEvents.length === 0">
      <HSkeleton :lines="3" />
    </HCard>

    <HCard v-else-if="displayEvents.length === 0" tone="subtle">
      <p class="py-8 text-center text-xs text-[var(--hud-dim)]">当前暂无公开校园活动。</p>
    </HCard>

    <div v-else class="grid grid-cols-1 gap-4 md:grid-cols-2">
      <HCard
        v-for="ev in displayEvents"
        :key="ev.eventId"
        :data-testid="`event-card-${ev.eventId}`"
        hoverable
      >
        <div class="space-y-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex flex-wrap items-center gap-1.5">
              <HBadge color="primary" size="sm">{{ eventTypeLabel(ev.eventType) }}</HBadge>
              <HBadge v-if="authenticated && isSubscribed(ev.eventId)" color="success" size="sm" dot>
                已订阅
              </HBadge>
              <HBadge
                v-if="authenticated && getLatestUpdateNotification(ev.eventId) !== null"
                color="warning"
                size="sm"
                dot
                data-testid="event-card-change-badge"
              >
                活动变更通知
              </HBadge>
            </div>

            <a
              v-if="ev.sourceUrl"
              :href="ev.sourceUrl"
              target="_blank"
              rel="noopener noreferrer"
              class="inline-flex items-center gap-1 text-xs text-[var(--hud-dim)] transition-colors hover:text-[var(--hud-blue,#0a84ff)]"
            >
              原公告 <ExternalLink class="h-3 w-3" aria-hidden="true" />
            </a>
          </div>

          <h3 class="text-[13px] font-semibold text-[var(--hud-ink)] leading-snug">{{ ev.title }}</h3>

          <div class="space-y-1.5 text-xs text-[var(--hud-dim)]">
            <p class="flex items-center gap-1.5">
              <Calendar class="h-3.5 w-3.5 text-[var(--hud-muted)] shrink-0" aria-hidden="true" />
              <span class="hud-tabular">开始：{{ formatDisplayTime(ev.startsAt) }}</span>
            </p>
            <p class="flex items-center gap-1.5">
              <MapPin class="h-3.5 w-3.5 text-[var(--hud-muted)] shrink-0" aria-hidden="true" />
              <span>{{ ev.locationText }}</span>
            </p>
          </div>

          <!-- Inline Owner Edit Form (BR-10) -->
          <form
            v-if="editingEventId === ev.eventId"
            data-testid="owner-edit-form"
            class="mt-3 space-y-3 rounded-[10px] border border-[var(--hud-blue,#0a84ff)]/30 bg-[var(--hud-sidebar)] p-3.5"
            @submit.prevent="submitEditEvent(ev)"
          >
            <p class="text-xs font-semibold text-[var(--hud-ink)]">编辑活动信息（更新后将通知订阅师生）</p>

            <div>
              <label :for="`edit-title-${ev.eventId}`" class="block text-[11px] font-medium text-[var(--hud-dim)]">
                活动标题
              </label>
              <input
                :id="`edit-title-${ev.eventId}`"
                v-model="editTitle"
                type="text"
                class="mt-1 w-full rounded-[6px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-2.5 py-1.5 text-xs text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:border-[var(--hud-blue,#0a84ff)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue,#0a84ff)]/25"
              />
            </div>

            <div class="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <div>
                <label :for="`edit-start-${ev.eventId}`" class="block text-[11px] font-medium text-[var(--hud-dim)]">
                  开始时间
                </label>
                <input
                  :id="`edit-start-${ev.eventId}`"
                  v-model="editStartsAt"
                  type="datetime-local"
                  class="mt-1 w-full rounded-[6px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-2.5 py-1.5 text-xs text-[var(--hud-ink)] hud-tabular focus:border-[var(--hud-blue,#0a84ff)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue,#0a84ff)]/25"
                />
              </div>
              <div>
                <label :for="`edit-valid-${ev.eventId}`" class="block text-[11px] font-medium text-[var(--hud-dim)]">
                  有效期截止
                </label>
                <input
                  :id="`edit-valid-${ev.eventId}`"
                  v-model="editValidUntil"
                  type="datetime-local"
                  class="mt-1 w-full rounded-[6px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-2.5 py-1.5 text-xs text-[var(--hud-ink)] hud-tabular focus:border-[var(--hud-blue,#0a84ff)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue,#0a84ff)]/25"
                />
              </div>
            </div>

            <div>
              <label :for="`edit-location-${ev.eventId}`" class="block text-[11px] font-medium text-[var(--hud-dim)]">
                活动地点
              </label>
              <input
                :id="`edit-location-${ev.eventId}`"
                v-model="editLocationText"
                type="text"
                class="mt-1 w-full rounded-[6px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-2.5 py-1.5 text-xs text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:border-[var(--hud-blue,#0a84ff)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue,#0a84ff)]/25"
              />
            </div>

            <div>
              <label :for="`edit-body-${ev.eventId}`" class="block text-[11px] font-medium text-[var(--hud-dim)]">
                变更说明正文
              </label>
              <textarea
                :id="`edit-body-${ev.eventId}`"
                v-model="editBodyText"
                rows="2"
                class="mt-1 w-full rounded-[6px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-2.5 py-1.5 text-xs text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:border-[var(--hud-blue,#0a84ff)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue,#0a84ff)]/25"
              />
            </div>

            <p v-if="editError" role="alert" class="text-xs text-[var(--hud-crit,#ff453a)]">{{ editError }}</p>

            <div class="flex items-center justify-end gap-2">
              <HButton variant="ghost" color="default" size="sm" @click="cancelEditEvent">
                取消
              </HButton>
              <HButton type="submit" variant="solid" color="primary" size="sm" :loading="editSubmitting">
                保存并通知订阅者
              </HButton>
            </div>
          </form>
        </div>

        <template #footer>
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex flex-wrap items-center gap-2">
              <HButton
                variant="bordered"
                color="default"
                size="sm"
                :data-testid="`venue-nav-btn-${ev.eventId}`"
                @click="handleOpenEventNavigation(ev)"
              >
                <Navigation class="h-3.5 w-3.5" aria-hidden="true" />
                查看场馆路线
              </HButton>

              <HButton
                v-if="canEditEvent(ev) && editingEventId !== ev.eventId"
                variant="ghost"
                color="primary"
                size="sm"
                :data-testid="`edit-event-btn-${ev.eventId}`"
                @click="startEditEvent(ev)"
              >
                <Pencil class="h-3.5 w-3.5" aria-hidden="true" />
                编辑活动
              </HButton>
            </div>

            <HButton
              v-if="authenticated"
              :variant="isSubscribed(ev.eventId) ? 'bordered' : 'flat'"
              :color="isSubscribed(ev.eventId) ? 'default' : 'primary'"
              size="sm"
              :data-testid="`toggle-sub-btn-${ev.eventId}`"
              :loading="togglingEventId === ev.eventId"
              @click="handleToggleSubscription(ev)"
            >
              <BellOff v-if="isSubscribed(ev.eventId)" class="h-3.5 w-3.5" aria-hidden="true" />
              <Bell v-else class="h-3.5 w-3.5" aria-hidden="true" />
              {{ isSubscribed(ev.eventId) ? "取消订阅" : "订阅变更提醒" }}
            </HButton>

            <HButton
              v-else
              variant="flat"
              color="primary"
              size="sm"
              :data-testid="`login-sub-btn-${ev.eventId}`"
              @click="emit('request-login')"
            >
              <Bell class="h-3.5 w-3.5" aria-hidden="true" />
              登录后订阅
            </HButton>
          </div>
        </template>
      </HCard>
    </div>

    <!-- Campus Venues Quick Directory -->
    <HCard v-if="venues.length > 0" tone="subtle">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 class="text-xs font-semibold text-[var(--hud-ink)]">同济常用场馆快捷路线</h3>
          <p class="text-[11px] text-[var(--hud-dim)]">直接查看四平路、嘉定等校区场馆定位或文本降级路线。</p>
        </div>
        <HBadge color="default" size="sm">
          <span class="hud-tabular">{{ venues.length }} 处场馆</span>
        </HBadge>
      </div>
      <div class="mt-3 flex flex-wrap gap-2">
        <HButton
          v-for="venue in venues"
          :key="venue.venueId"
          variant="bordered"
          color="default"
          size="sm"
          :data-testid="`venue-chip-${venue.venueId}`"
          @click="openVenueNavigation(venue.venueId, false)"
        >
          <MapPin class="h-3.5 w-3.5 text-[var(--hud-blue,#0a84ff)]" aria-hidden="true" />
          {{ venue.campus }} · {{ venue.name }}
        </HButton>
      </div>
    </HCard>
  </div>
</template>
