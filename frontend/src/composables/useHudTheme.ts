import { readonly, ref } from "vue";

import { isRecord } from "../api/guards";

export const HUD_THEMES = ["dark", "light"] as const;
export type HudTheme = (typeof HUD_THEMES)[number];

export const HUD_SURFACE_MODES = ["notch", "edge-left", "edge-right"] as const;
export type HudSurfaceMode = (typeof HUD_SURFACE_MODES)[number];

export type NativeHudMessage =
  | {
      readonly action: "resize";
      readonly width: number;
      readonly height: number;
      readonly mode: HudSurfaceMode;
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
    };

const THEME_STORAGE_KEY = "tongji-hud:theme";
const SURFACE_MODE_STORAGE_KEY = "tongji-hud:surface-mode";

function isHudTheme(value: unknown): value is HudTheme {
  return value === "dark" || value === "light";
}

function isHudSurfaceMode(value: unknown): value is HudSurfaceMode {
  return value === "notch" || value === "edge-left" || value === "edge-right";
}

function safeReadStorage(key: string): string | null {
  try {
    if (typeof window === "undefined" || !("localStorage" in window)) {
      return null;
    }
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function safeWriteStorage(key: string, value: string): void {
  try {
    if (typeof window === "undefined" || !("localStorage" in window)) {
      return;
    }
    window.localStorage.setItem(key, value);
  } catch {
    // Ignore storage write errors in restricted browsing contexts.
  }
}

function safeRemoveStorage(key: string): void {
  try {
    if (typeof window === "undefined" || !("localStorage" in window)) {
      return;
    }
    window.localStorage.removeItem(key);
  } catch {
    // Ignore storage cleanup errors in restricted contexts.
  }
}

function applyThemeToDocument(next: HudTheme): void {
  if (typeof document !== "undefined" && document.documentElement !== null) {
    document.documentElement.dataset.theme = next;
  }
}

function detectDesktopApp(): boolean {
  if (typeof window === "undefined") {
    return false;
  }
  const host: unknown = window;
  if (!isRecord(host)) {
    return false;
  }
  return host["__TONGJI_HUD_DESKTOP__"] === true;
}

function resolveInitialTheme(): HudTheme {
  const stored = safeReadStorage(THEME_STORAGE_KEY);
  return isHudTheme(stored) ? stored : "dark";
}

function resolveInitialSurfaceMode(): HudSurfaceMode {
  const stored = safeReadStorage(SURFACE_MODE_STORAGE_KEY);
  return isHudSurfaceMode(stored) ? stored : "notch";
}

const theme = ref<HudTheme>(resolveInitialTheme());
const hudSurfaceMode = ref<HudSurfaceMode>(resolveInitialSurfaceMode());
const floatingHudVisible = ref<boolean>(false);
const isDesktopApp = ref<boolean>(detectDesktopApp());

applyThemeToDocument(theme.value);

function setTheme(next: HudTheme): void {
  theme.value = next;
  applyThemeToDocument(next);
  safeWriteStorage(THEME_STORAGE_KEY, next);
}

function toggleTheme(): void {
  setTheme(theme.value === "dark" ? "light" : "dark");
}

function setHudSurfaceMode(next: HudSurfaceMode): void {
  hudSurfaceMode.value = next;
  safeWriteStorage(SURFACE_MODE_STORAGE_KEY, next);
}

function toggleFloatingHud(): void {
  floatingHudVisible.value = !floatingHudVisible.value;
}

function setFloatingHudVisible(visible: boolean): void {
  floatingHudVisible.value = visible;
}

function refreshDesktopAppFlag(): boolean {
  const detected = detectDesktopApp();
  isDesktopApp.value = detected;
  return detected;
}

export function postNativeHudMessage(payload: NativeHudMessage): boolean {
  if (typeof window === "undefined") {
    return false;
  }
  const host: unknown = window;
  if (!isRecord(host)) {
    return false;
  }
  const webkit = host["webkit"];
  if (!isRecord(webkit)) {
    return false;
  }
  const messageHandlers = webkit["messageHandlers"];
  if (!isRecord(messageHandlers)) {
    return false;
  }
  const handler = messageHandlers["tongjiHud"];
  if (!isRecord(handler)) {
    return false;
  }
  const postFn = handler["postMessage"];
  if (typeof postFn !== "function") {
    return false;
  }
  try {
    Reflect.apply(postFn, handler, [payload]);
    return true;
  } catch {
    return false;
  }
}

function resetForTests(): void {
  safeRemoveStorage(THEME_STORAGE_KEY);
  safeRemoveStorage(SURFACE_MODE_STORAGE_KEY);
  theme.value = "dark";
  hudSurfaceMode.value = "notch";
  floatingHudVisible.value = false;
  isDesktopApp.value = detectDesktopApp();
  applyThemeToDocument("dark");
}

export function useHudTheme() {
  refreshDesktopAppFlag();
  return {
    theme: readonly(theme),
    setTheme,
    toggleTheme,
    hudSurfaceMode: readonly(hudSurfaceMode),
    setHudSurfaceMode,
    floatingHudVisible: readonly(floatingHudVisible),
    toggleFloatingHud,
    setFloatingHudVisible,
    isDesktopApp: readonly(isDesktopApp),
    refreshDesktopAppFlag,
    postNativeHudMessage,
    resetForTests,
  };
}
