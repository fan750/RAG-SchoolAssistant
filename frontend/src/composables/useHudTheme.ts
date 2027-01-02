import { nextTick, readonly, ref } from "vue";
import type { Router } from "vue-router";

import { isRecord } from "../api/guards";
import { safeReadStorage, safeRemoveStorage, safeWriteStorage } from "../utils/storage";

export const HUD_THEMES = ["dark", "light"] as const;
export type HudTheme = (typeof HUD_THEMES)[number];
export type HudAppearance = HudTheme;

export function isHudAppearance(value: unknown): value is HudAppearance {
  return value === "dark" || value === "light";
}

export const HUD_EDGE_MODES = ["edge-right", "edge-left"] as const;
export type HudEdgeMode = (typeof HUD_EDGE_MODES)[number];

export const HUD_SURFACE_MODES = ["edge-right", "edge-left", "notch"] as const;
export type HudSurfaceMode = (typeof HUD_SURFACE_MODES)[number];

export type NativeHudMessage =
  | { readonly action: "resize"; readonly width: number; readonly height: number; readonly mode: HudSurfaceMode }
  | { readonly action: "hudHoverChanged"; readonly expanded: boolean }
  | { readonly action: "setKeyboardFocus"; readonly enabled: boolean }
  | { readonly action: "openRoute"; readonly path: string }
  | { readonly action: "openExternal"; readonly url: string }
  | { readonly action: "saveCalendar"; readonly content: string }
  | { readonly action: "openTongjiAuth" }
  | { readonly action: "openQuickAsk"; readonly question: string; readonly contextLabel: string }
  | { readonly action: "bridgeReady" }
  | { readonly action: "setHudVisible"; readonly visible: boolean }
  | { readonly action: "toggleHud" }
  | { readonly action: "setMode"; readonly mode: HudEdgeMode }
  | { readonly action: "startWindowDrag" }
  | { readonly action: "toggleWindowZoom" }
  | { readonly action: "startOverlayDrag" }
  | { readonly action: "authSucceeded" };

const THEME_STORAGE_KEY = "tongji-hud:theme";
const SURFACE_MODE_STORAGE_KEY = "tongji-hud:surface-mode";

export function normalizeHudSurfaceMode(value: unknown): HudEdgeMode {
  return value === "edge-left" ? "edge-left" : "edge-right";
}

function applyTheme(next: HudTheme): void {
  theme.value = next;
  if (typeof document !== "undefined" && document.documentElement !== null) {
    document.documentElement.dataset.theme = next;
    document.documentElement.classList.toggle("dark", next === "dark");
    document.documentElement.classList.toggle("light", next === "light");
  }
}

export function detectDesktopApp(): boolean {
  const host: unknown = typeof window === "undefined" ? null : window;
  return isRecord(host) && host["__TONGJI_HUD_DESKTOP__"] === true;
}

const usesMacKeys = typeof navigator !== "undefined" && /Mac/.test(navigator.platform);
export const commandShortcutLabel = usesMacKeys ? "⌘K" : "Ctrl+K";
export const sidebarShortcutLabel = usesMacKeys ? "⌃⌘S" : "Ctrl+Shift+S";

export function isMacDesktop(): boolean {
  return usesMacKeys && detectDesktopApp();
}

function resolveInitialTheme(): HudTheme {
  const stored = safeReadStorage(THEME_STORAGE_KEY);
  return isHudAppearance(stored) ? stored : "dark";
}

function resolveInitialSurfaceMode(): HudEdgeMode {
  const stored = safeReadStorage(SURFACE_MODE_STORAGE_KEY);
  if (stored === "edge-left") return "edge-left";
  if (stored === "notch") safeWriteStorage(SURFACE_MODE_STORAGE_KEY, "edge-right");
  return "edge-right";
}

const theme = ref<HudTheme>(resolveInitialTheme());
const hudSurfaceMode = ref<HudEdgeMode>(resolveInitialSurfaceMode());
const floatingHudVisible = ref<boolean>(false);
const isDesktopApp = ref<boolean>(detectDesktopApp());

applyTheme(theme.value);

if (typeof window !== "undefined") {
  window.addEventListener("storage", (event) => {
    if (event.key === THEME_STORAGE_KEY && isHudAppearance(event.newValue)) {
      applyTheme(event.newValue);
    }
  });
}

function setTheme(next: HudTheme): void {
  applyTheme(next);
  safeWriteStorage(THEME_STORAGE_KEY, next);
}

function toggleTheme(): void {
  setTheme(theme.value === "dark" ? "light" : "dark");
}

function setHudSurfaceMode(next: HudSurfaceMode): void {
  const normalized = normalizeHudSurfaceMode(next);
  hudSurfaceMode.value = normalized;
  safeWriteStorage(SURFACE_MODE_STORAGE_KEY, normalized);
}

function refreshSurfaceModeFromStorage(): HudEdgeMode {
  const resolved = resolveInitialSurfaceMode();
  hudSurfaceMode.value = resolved;
  return resolved;
}

function toggleFloatingHud(): void {
  setFloatingHudVisible(!floatingHudVisible.value);
}

function setFloatingHudVisible(visible: boolean): void {
  if (isDesktopApp.value) {
    postNativeHudMessage({ action: "setHudVisible", visible });
    return;
  }
  floatingHudVisible.value = visible;
}

function refreshDesktopAppFlag(): boolean {
  const detected = detectDesktopApp();
  isDesktopApp.value = detected;
  return detected;
}

export function resolveNativeHudPoster(): ((payload: NativeHudMessage) => void) | null {
  const host: unknown = typeof window === "undefined" ? null : window;
  if (!isRecord(host)) return null;
  const tauri = host["__TAURI__"];
  if (isRecord(tauri) && isRecord(tauri["core"])) {
    const core = tauri["core"];
    const invoke = core["invoke"];
    if (typeof invoke === "function") {
      return (payload) => {
        const request: Promise<unknown> = Reflect.apply(invoke, core, ["hud_message", { payload }]);
        void request.catch((error: unknown) => {
          console.error("Desktop bridge failed", payload.action, error);
        });
      };
    }
  }

  const webkit = host["webkit"];
  if (!isRecord(webkit)) return null;
  const messageHandlers = webkit["messageHandlers"];
  if (!isRecord(messageHandlers)) return null;
  const handler = messageHandlers["tongjiHud"];
  if (!isRecord(handler)) return null;
  const postFn = handler["postMessage"];
  if (typeof postFn !== "function") return null;
  return (payload: NativeHudMessage) => {
    Reflect.apply(postFn, handler, [payload]);
  };
}

export function postNativeHudMessage(payload: NativeHudMessage): boolean {
  const poster = resolveNativeHudPoster();
  if (poster === null) return false;
  try {
    poster(payload);
    return true;
  } catch {
    return false;
  }
}

export function installDesktopBridge(router: Router): () => void {
  if (!refreshDesktopAppFlag()) return () => {};

  function applyVisibility(event: Event): void {
    if (event instanceof CustomEvent && typeof event.detail === "boolean") {
      floatingHudVisible.value = event.detail;
    }
  }

  function navigate(event: Event): void {
    if (!(event instanceof CustomEvent) || typeof event.detail !== "string") return;
    const path = event.detail;
    if (!path.startsWith("/") || path.startsWith("//")) return;
    void router.push(path);
  }

  window.addEventListener("tongji-hud:visibility", applyVisibility);
  window.addEventListener("tongji-hud:navigate", navigate);
  let connected = true;
  // The native host can replay a deferred login or hover as soon as it receives bridgeReady.
  void router.isReady().then(async () => {
    await nextTick();
    if (!connected) return;
    if ("__TAURI__" in window && router.currentRoute.value.path !== "/hud") {
      postNativeHudMessage({ action: "setMode", mode: hudSurfaceMode.value });
    }
    postNativeHudMessage({ action: "bridgeReady" });
  });
  return () => {
    connected = false;
    window.removeEventListener("tongji-hud:visibility", applyVisibility);
    window.removeEventListener("tongji-hud:navigate", navigate);
  };
}

function resetForTests(): void {
  safeRemoveStorage(THEME_STORAGE_KEY);
  safeRemoveStorage(SURFACE_MODE_STORAGE_KEY);
  applyTheme("dark");
  hudSurfaceMode.value = "edge-right";
  floatingHudVisible.value = false;
  isDesktopApp.value = detectDesktopApp();
}

export function useHudTheme() {
  refreshDesktopAppFlag();
  return {
    theme: readonly(theme),
    setTheme,
    toggleTheme,
    hudSurfaceMode: readonly(hudSurfaceMode),
    setHudSurfaceMode,
    refreshSurfaceModeFromStorage,
    floatingHudVisible: readonly(floatingHudVisible),
    toggleFloatingHud,
    setFloatingHudVisible,
    isDesktopApp: readonly(isDesktopApp),
    refreshDesktopAppFlag,
    postNativeHudMessage,
    resetForTests,
  };
}
