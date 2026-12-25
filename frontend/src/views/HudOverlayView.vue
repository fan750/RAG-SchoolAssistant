<script lang="ts">
import { isRecord } from "../api/guards";
import {
  type EdgeDockSide,
  type StudentBoardData,
  createFallbackStudentBoard,
  fetchStudentBoard,
  useStudentPrefs,
} from "../api/studentBoard";
import {
  type HudPillShape,
  type HudSurfaceMode,
  STALE_BOARD_THRESHOLD_MS,
  isHudAppearance,
  resolveEdgeDockSide,
} from "../components/hud/HudNotchIsland.vue";
import type { HudAppearance } from "../components/hud/HudVitalRing.vue";

export const DEFAULT_STUDENT_BOARD_POLL_MS = 45_000;

export type NativeHudBridgeMessage =
  | {
      readonly action: "hudHoverChanged";
      readonly expanded: boolean;
    }
  | {
      readonly action: "startOverlayDrag";
    }
  | {
      readonly action: "setKeyboardFocus";
      readonly enabled: boolean;
    }
  | {
      readonly action: "openRoute";
      readonly path: string;
    }
  | {
      readonly action: "openExternal";
      readonly url: string;
    }
  | {
      readonly action: "openTongjiAuth";
    }
  | {
      readonly action: "openQuickAsk";
      readonly question: string;
      readonly contextLabel: string;
    }
  | {
      readonly action: "setMode";
      readonly mode: EdgeDockSide;
    }
  | {
      readonly action: "resize";
      readonly width: number;
      readonly height: number;
      readonly mode: HudSurfaceMode;
    };

export function resolveNativeHudPoster():
  | ((message: NativeHudBridgeMessage) => void)
  | null {
  const win: unknown = typeof window === "undefined" ? null : window;
  if (!isRecord(win)) {
    return null;
  }
  const webkit = win["webkit"];
  if (!isRecord(webkit)) {
    return null;
  }
  const handlers = webkit["messageHandlers"];
  if (!isRecord(handlers)) {
    return null;
  }
  const tongjiHud = handlers["tongjiHud"];
  if (!isRecord(tongjiHud)) {
    return null;
  }
  const postMessage = tongjiHud["postMessage"];
  if (typeof postMessage !== "function") {
    return null;
  }
  return (message: NativeHudBridgeMessage) => {
    Reflect.apply(postMessage, tongjiHud, [message]);
  };
}

export function postNativeHudMessage(message: NativeHudBridgeMessage): boolean {
  const poster = resolveNativeHudPoster();
  if (poster === null) {
    return false;
  }
  try {
    poster(message);
    return true;
  } catch {
    return false;
  }
}

function isSafeExternalUrl(url: string): boolean {
  return url.startsWith("https://") || url.startsWith("http://");
}

function readNativeHoverExpanded(event: Event): boolean | null {
  if (!("detail" in event)) {
    return null;
  }
  const detail: unknown = event.detail;
  if (typeof detail === "boolean") {
    return detail;
  }
  if (isRecord(detail) && typeof detail["expanded"] === "boolean") {
    return detail["expanded"];
  }
  return null;
}
</script>

<script setup lang="ts">
import { computed, inject, onMounted, onUnmounted, ref, watch } from "vue";
import { routerKey } from "vue-router";

import HudNotchIsland from "../components/hud/HudNotchIsland.vue";
import { useAuthStore } from "../composables/useAuthStore";
import { useCommandPalette } from "../composables/useCommandPalette";

const props = withDefaults(
  defineProps<{
    readonly initialMode?: HudSurfaceMode | undefined;
    readonly initialPillShape?: HudPillShape | undefined;
    readonly initialTheme?: HudAppearance | undefined;
    readonly pollIntervalMs?: number | undefined;
  }>(),
  {
    initialMode: undefined,
    initialPillShape: undefined,
    initialTheme: undefined,
    pollIntervalMs: DEFAULT_STUDENT_BOARD_POLL_MS,
  },
);

const router = inject(routerKey, null);
const auth = useAuthStore();
const palette = useCommandPalette();
const studentPrefs = useStudentPrefs();

const studentBoard = ref<StudentBoardData>(createFallbackStudentBoard());
const boardLoadedFromServer = ref<boolean>(false);
const edgeSide = ref<EdgeDockSide>(resolveInitialEdgeSide());
const appearance = ref<HudAppearance>(resolveInitialTheme());

let pollTimer: ReturnType<typeof setInterval> | null = null;
let activeFetchController: AbortController | null = null;
let lastBoardFetchAt = 0;
let previousHtmlBg = "";
let previousBodyBg = "";
let previousBodyBgImage = "";
let appliedTransparentBody = false;

function resolveInitialEdgeSide(): EdgeDockSide {
  const preferred = studentPrefs.prefs.value.edgeSide;
  if (props.initialMode !== undefined) {
    return resolveEdgeDockSide(props.initialMode, preferred);
  }
  if (typeof window !== "undefined") {
    try {
      const params = new URLSearchParams(window.location.search);
      const fromQuery = params.get("mode");
      if (fromQuery === "edge-left" || fromQuery === "edge-right") {
        return fromQuery;
      }
    } catch {
      // Ignore malformed location search.
    }
  }
  return preferred;
}

function resolveInitialTheme(): HudAppearance {
  if (props.initialTheme !== undefined) {
    return props.initialTheme;
  }
  if (typeof window !== "undefined") {
    try {
      const params = new URLSearchParams(window.location.search);
      const fromQuery = params.get("theme");
      if (isHudAppearance(fromQuery)) {
        return fromQuery;
      }
    } catch {
      // Ignore malformed location search.
    }
  }
  return "dark";
}

const containerAlignmentClass = computed<string>(() => {
  switch (edgeSide.value) {
    case "edge-left":
      return "justify-start";
    case "edge-right":
      return "justify-end";
    default: {
      const _exhaustive: never = edgeSide.value;
      return _exhaustive;
    }
  }
});

async function refreshStudentBoard(): Promise<void> {
  if (activeFetchController !== null) {
    activeFetchController.abort();
  }
  const controller = new AbortController();
  activeFetchController = controller;
  lastBoardFetchAt = Date.now();

  const p = studentPrefs.prefs.value;
  const result = await fetchStudentBoard(
    {
      demo: p.demoMode,
      dormCampus: p.dormCampus,
      dormBuilding: p.dormBuilding,
      dormFloor: p.dormFloor,
      dormRoom: p.dormRoom,
    },
    { signal: controller.signal },
  );
  if (controller.signal.aborted) {
    return;
  }
  if (result.ok) {
    studentBoard.value = result.value;
    boardLoadedFromServer.value = true;
    lastBoardFetchAt = Date.now();
  }
}

function refreshStudentBoardIfStale(): void {
  if (
    !boardLoadedFromServer.value ||
    Date.now() - lastBoardFetchAt >= STALE_BOARD_THRESHOLD_MS
  ) {
    void refreshStudentBoard();
  }
}

function handleHoverChange(expanded: boolean): void {
  postNativeHudMessage({
    action: "hudHoverChanged",
    expanded,
  });
}

function handleStartOverlayDrag(): void {
  postNativeHudMessage({
    action: "startOverlayDrag",
  });
}

function handleKeyboardFocus(enabled: boolean): void {
  postNativeHudMessage({
    action: "setKeyboardFocus",
    enabled,
  });
}

function handleOpenRoute(path: string): void {
  const safePath = path.startsWith("/") ? path : "/workbench";
  const forwarded = postNativeHudMessage({
    action: "openRoute",
    path: safePath,
  });
  if (!forwarded && router !== null) {
    void router.push(safePath).catch(() => {
      // Ignore redundant or aborted navigation.
    });
  }
}

function handleOpenAuth(): void {
  const forwarded = postNativeHudMessage({
    action: "openTongjiAuth",
  });
  if (!forwarded) {
    auth.openAuthModal();
  }
}

function handleOpenExternal(url: string): void {
  if (!isSafeExternalUrl(url)) {
    return;
  }
  const forwarded = postNativeHudMessage({
    action: "openExternal",
    url,
  });
  if (!forwarded && typeof window !== "undefined") {
    window.open(url, "_blank", "noopener,noreferrer");
  }
}

function handleOpenQuickAsk(question: string, contextLabel: string): void {
  if (question.trim().length > 0) {
    palette.recordQuery(question);
  }
  if (resolveNativeHudPoster() !== null) {
    try {
      window.sessionStorage.setItem(
        "tongji_hud_pending_ask",
        JSON.stringify({ question, contextLabel }),
      );
    } catch {
      // Ignore restricted storage in sandboxed WebViews.
    }
    postNativeHudMessage({ action: "setKeyboardFocus", enabled: false });
    postNativeHudMessage({ action: "openQuickAsk", question, contextLabel });
    return;
  }
  palette.openQuickAsk(question, contextLabel);
}

function handleChangeMode(nextMode: HudSurfaceMode): void {
  const resolved = resolveEdgeDockSide(nextMode, edgeSide.value);
  edgeSide.value = resolved;
  studentPrefs.setEdgeSide(resolved);
  postNativeHudMessage({ action: "setMode", mode: resolved });
}

function applyExternalModeValue(rawMode: unknown): void {
  if (rawMode === "edge-left" || rawMode === "edge-right") {
    edgeSide.value = rawMode;
    studentPrefs.setEdgeSide(rawMode);
  } else if (rawMode === "notch") {
    edgeSide.value = "edge-right";
    studentPrefs.setEdgeSide("edge-right");
  }
}

function handleCustomModeChange(event: Event): void {
  if ("detail" in event) {
    const detail: unknown = event.detail;
    if (isRecord(detail)) {
      applyExternalModeValue(detail["mode"]);
    } else {
      applyExternalModeValue(detail);
    }
  }
}

function handleCustomSetTheme(event: Event): void {
  if ("detail" in event) {
    const detail: unknown = event.detail;
    if (isHudAppearance(detail)) {
      appearance.value = detail;
    } else if (isRecord(detail) && isHudAppearance(detail["theme"])) {
      appearance.value = detail["theme"];
    }
  }
}

function handleCustomRefresh(): void {
  void refreshStudentBoard();
}

function handleNativeHover(event: Event): void {
  if (readNativeHoverExpanded(event) === true) {
    refreshStudentBoardIfStale();
  }
}

watch(
  () => studentPrefs.prefs.value.edgeSide,
  (nextSide) => {
    if (nextSide !== edgeSide.value) {
      edgeSide.value = nextSide;
    }
  },
);

watch(
  [
    () => studentPrefs.prefs.value.demoMode,
    () => studentPrefs.prefs.value.dormCampus,
    () => studentPrefs.prefs.value.dormBuilding,
    () => studentPrefs.prefs.value.dormFloor,
    () => studentPrefs.prefs.value.dormRoom,
  ],
  () => {
    void refreshStudentBoard();
  },
);

onMounted(() => {
  if (typeof document !== "undefined") {
    previousHtmlBg = document.documentElement.style.background;
    previousBodyBg = document.body.style.background;
    previousBodyBgImage = document.body.style.backgroundImage;
    document.documentElement.style.background = "transparent";
    document.body.style.background = "transparent";
    document.body.style.backgroundImage = "none";
    appliedTransparentBody = true;
  }

  if (typeof window !== "undefined") {
    window.addEventListener("tongji-hud:set-mode", handleCustomModeChange);
    window.addEventListener("tongji-hud:mode-change", handleCustomModeChange);
    window.addEventListener("tongji-hud:set-theme", handleCustomSetTheme);
    window.addEventListener("tongji-hud:refresh", handleCustomRefresh);
    window.addEventListener("tongji-hud:auth-succeeded", handleCustomRefresh);
    window.addEventListener("tongji-hud:native-hover", handleNativeHover);
  }

  void refreshStudentBoard();

  const interval = props.pollIntervalMs ?? DEFAULT_STUDENT_BOARD_POLL_MS;
  if (interval > 0) {
    pollTimer = setInterval(() => {
      void refreshStudentBoard();
    }, interval);
  }
});

onUnmounted(() => {
  if (pollTimer !== null) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
  if (activeFetchController !== null) {
    activeFetchController.abort();
    activeFetchController = null;
  }
  if (typeof window !== "undefined") {
    window.removeEventListener("tongji-hud:set-mode", handleCustomModeChange);
    window.removeEventListener("tongji-hud:mode-change", handleCustomModeChange);
    window.removeEventListener("tongji-hud:set-theme", handleCustomSetTheme);
    window.removeEventListener("tongji-hud:refresh", handleCustomRefresh);
    window.removeEventListener("tongji-hud:auth-succeeded", handleCustomRefresh);
    window.removeEventListener("tongji-hud:native-hover", handleNativeHover);
  }
  if (appliedTransparentBody && typeof document !== "undefined") {
    document.documentElement.style.background = previousHtmlBg;
    document.body.style.background = previousBodyBg;
    document.body.style.backgroundImage = previousBodyBgImage;
    appliedTransparentBody = false;
  }
});
</script>

<template>
  <div
    data-testid="hud-overlay-view"
    :data-board-live="boardLoadedFromServer ? 'true' : 'false'"
    :data-snapshot-live="boardLoadedFromServer ? 'true' : 'false'"
    :data-edge-side="edgeSide"
    class="hud-overlay-stage h-screen w-screen overflow-hidden bg-transparent flex items-center"
    :class="containerAlignmentClass"
  >
    <HudNotchIsland
      :student-board="studentBoard"
      :mode="edgeSide"
      :theme="appearance"
      :delegate-native-bridge="true"
      @hover-change="handleHoverChange"
      @start-drag="handleStartOverlayDrag"
      @keyboard-focus="handleKeyboardFocus"
      @open-route="handleOpenRoute"
      @open-auth="handleOpenAuth"
      @open-external="handleOpenExternal"
      @open-quick-ask="handleOpenQuickAsk"
      @change-mode="handleChangeMode"
    />
  </div>
</template>

<style scoped>
.hud-overlay-stage {
  background: transparent;
}
</style>
