<script lang="ts">
import { buildRequestInit, isRecord } from "../api/guards";
import {
  type HudPillShape,
  type HudSnapshotData,
  type HudSurfaceMode,
  createFallbackHudSnapshot,
  isHudAppearance,
  isHudPillShape,
  isHudSurfaceMode,
  parseHudSnapshot,
} from "../components/hud/HudNotchIsland.vue";
import type { HudAppearance } from "../components/hud/HudVitalRing.vue";

export type NativeHudBridgeMessage =
  | {
      readonly action: "resize";
      readonly width: number;
      readonly height: number;
      readonly mode: HudSurfaceMode;
    }
  | {
      readonly action: "hudHoverChanged";
      readonly expanded: boolean;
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

export async function fetchOverlayHudSnapshot(
  signal?: AbortSignal,
): Promise<HudSnapshotData | null> {
  try {
    const response = await fetch(
      "/api/v1/hud/snapshot",
      buildRequestInit({ signal }),
    );
    if (!response.ok) {
      return null;
    }
    const payload: unknown = await response.json();
    const parsed = parseHudSnapshot(payload);
    return parsed.ok ? parsed.value : null;
  } catch {
    return null;
  }
}

function isSafeExternalUrl(url: string): boolean {
  return url.startsWith("https://") || url.startsWith("http://");
}
</script>

<script setup lang="ts">
import { computed, inject, onMounted, onUnmounted, ref } from "vue";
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
    pollIntervalMs: 30_000,
  },
);

const router = inject(routerKey, null);
const auth = useAuthStore();
const palette = useCommandPalette();

const snapshot = ref<HudSnapshotData>(createFallbackHudSnapshot());
const snapshotLoadedFromServer = ref(false);
const surfaceMode = ref<HudSurfaceMode>(resolveInitialMode());
const pillShape = ref<HudPillShape>(resolveInitialPillShape());
const appearance = ref<HudAppearance>(resolveInitialTheme());

let pollTimer: ReturnType<typeof setInterval> | null = null;
let activeFetchController: AbortController | null = null;
let previousHtmlBg = "";
let previousBodyBg = "";
let previousBodyBgImage = "";
let appliedTransparentBody = false;

function resolveInitialMode(): HudSurfaceMode {
  if (props.initialMode !== undefined) {
    return props.initialMode;
  }
  if (typeof window !== "undefined") {
    try {
      const params = new URLSearchParams(window.location.search);
      const fromQuery = params.get("mode");
      if (isHudSurfaceMode(fromQuery)) {
        return fromQuery;
      }
      if (fromQuery === "island") {
        return "notch";
      }
    } catch {
      // Ignore malformed location search.
    }
  }
  return "notch";
}

function resolveInitialPillShape(): HudPillShape {
  if (props.initialPillShape !== undefined) {
    return props.initialPillShape;
  }
  if (typeof window !== "undefined") {
    try {
      const params = new URLSearchParams(window.location.search);
      const pillParam = params.get("pill");
      if (isHudPillShape(pillParam)) {
        return pillParam;
      }
      if (params.get("mode") === "island") {
        return "island";
      }
    } catch {
      // Ignore malformed location search.
    }
  }
  return "notch";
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
  switch (surfaceMode.value) {
    case "notch":
      return "items-start justify-center pt-0";
    case "edge-left":
      return "items-center justify-start";
    case "edge-right":
      return "items-center justify-end";
    default: {
      const _exhaustive: never = surfaceMode.value;
      return _exhaustive;
    }
  }
});

async function refreshSnapshot(): Promise<void> {
  if (activeFetchController !== null) {
    activeFetchController.abort();
  }
  const controller = new AbortController();
  activeFetchController = controller;

  const loaded = await fetchOverlayHudSnapshot(controller.signal);
  if (controller.signal.aborted) {
    return;
  }
  if (loaded !== null) {
    snapshot.value = loaded;
    snapshotLoadedFromServer.value = true;
  }
}

function handleResizeNative(
  width: number,
  height: number,
  mode: HudSurfaceMode,
): void {
  postNativeHudMessage({
    action: "resize",
    width,
    height,
    mode,
  });
}

function handleHoverChange(expanded: boolean): void {
  postNativeHudMessage({
    action: "hudHoverChanged",
    expanded,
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
  surfaceMode.value = nextMode;
}

function handleChangePillShape(nextShape: HudPillShape): void {
  pillShape.value = nextShape;
}

function applyExternalModeValue(rawMode: unknown): void {
  if (isHudSurfaceMode(rawMode)) {
    surfaceMode.value = rawMode;
  } else if (rawMode === "island") {
    surfaceMode.value = "notch";
    pillShape.value = "island";
  }
}

function handleCustomSetMode(event: Event): void {
  if ("detail" in event) {
    const detail: unknown = event.detail;
    if (isRecord(detail)) {
      applyExternalModeValue(detail["mode"]);
      if (isHudPillShape(detail["pillShape"])) {
        pillShape.value = detail["pillShape"];
      }
    } else {
      applyExternalModeValue(detail);
    }
  }
}

function handleCustomSetPillShape(event: Event): void {
  if ("detail" in event) {
    const detail: unknown = event.detail;
    if (isHudPillShape(detail)) {
      pillShape.value = detail;
    } else if (isRecord(detail) && isHudPillShape(detail["pillShape"])) {
      pillShape.value = detail["pillShape"];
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
  void refreshSnapshot();
}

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
    window.addEventListener("tongji-hud:set-mode", handleCustomSetMode);
    window.addEventListener("tongji-hud:mode-change", handleCustomSetMode);
    window.addEventListener("tongji-hud:set-pill-shape", handleCustomSetPillShape);
    window.addEventListener("tongji-hud:set-theme", handleCustomSetTheme);
    window.addEventListener("tongji-hud:refresh", handleCustomRefresh);
  }

  void refreshSnapshot();

  const interval = props.pollIntervalMs ?? 30_000;
  if (interval > 0) {
    pollTimer = setInterval(() => {
      void refreshSnapshot();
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
    window.removeEventListener("tongji-hud:set-mode", handleCustomSetMode);
    window.removeEventListener("tongji-hud:mode-change", handleCustomSetMode);
    window.removeEventListener("tongji-hud:set-pill-shape", handleCustomSetPillShape);
    window.removeEventListener("tongji-hud:set-theme", handleCustomSetTheme);
    window.removeEventListener("tongji-hud:refresh", handleCustomRefresh);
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
    :data-snapshot-live="snapshotLoadedFromServer ? 'true' : 'false'"
    class="hud-overlay-stage bg-transparent min-h-screen w-screen overflow-hidden flex"
    :class="containerAlignmentClass"
  >
    <HudNotchIsland
      :snapshot="snapshot"
      :mode="surfaceMode"
      :pill-shape="pillShape"
      :theme="appearance"
      @resize-native="handleResizeNative"
      @hover-change="handleHoverChange"
      @keyboard-focus="handleKeyboardFocus"
      @open-route="handleOpenRoute"
      @open-auth="handleOpenAuth"
      @open-external="handleOpenExternal"
      @open-quick-ask="handleOpenQuickAsk"
      @change-mode="handleChangeMode"
      @change-pill-shape="handleChangePillShape"
    />
  </div>
</template>

<style scoped>
.hud-overlay-stage {
  background: transparent;
}
</style>
