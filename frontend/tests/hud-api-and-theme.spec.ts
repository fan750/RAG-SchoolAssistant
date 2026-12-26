import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { postNativeHudMessage, useHudTheme } from "../src/composables/useHudTheme";

describe("useHudTheme & Native WebKit Bridge", () => {
  beforeEach(() => {
    Reflect.deleteProperty(window, "__TONGJI_HUD_DESKTOP__");
    Reflect.deleteProperty(window, "webkit");
    useHudTheme().resetForTests();
  });

  afterEach(() => {
    Reflect.deleteProperty(window, "__TONGJI_HUD_DESKTOP__");
    Reflect.deleteProperty(window, "webkit");
    vi.restoreAllMocks();
  });

  it("defaults to dark theme and edge-right surface mode, migrates legacy notch storage, and persists edge side", () => {
    const hud = useHudTheme();
    expect(hud.theme.value).toBe("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(hud.hudSurfaceMode.value).toBe("edge-right");
    expect(hud.floatingHudVisible.value).toBe(false);

    hud.toggleTheme();
    expect(hud.theme.value).toBe("light");
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(window.localStorage.getItem("tongji-hud:theme")).toBe("light");

    hud.setTheme("dark");
    expect(hud.theme.value).toBe("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");

    hud.setHudSurfaceMode("edge-left");
    expect(hud.hudSurfaceMode.value).toBe("edge-left");
    expect(window.localStorage.getItem("tongji-hud:surface-mode")).toBe("edge-left");

    // Legacy notch mode migrates cleanly to edge-right
    hud.setHudSurfaceMode("notch");
    expect(hud.hudSurfaceMode.value).toBe("edge-right");
    expect(window.localStorage.getItem("tongji-hud:surface-mode")).toBe("edge-right");

    window.localStorage.setItem("tongji-hud:surface-mode", "notch");
    expect(hud.refreshSurfaceModeFromStorage()).toBe("edge-right");
    expect(hud.hudSurfaceMode.value).toBe("edge-right");
    expect(window.localStorage.getItem("tongji-hud:surface-mode")).toBe("edge-right");

    hud.toggleFloatingHud();
    expect(hud.floatingHudVisible.value).toBe(true);
    hud.toggleFloatingHud();
    expect(hud.floatingHudVisible.value).toBe(false);
  });

  it("detects desktop app flag and forwards native bridge messages including window drag and edge controls safely", () => {
    const hud = useHudTheme();
    expect(hud.isDesktopApp.value).toBe(false);
    expect(
      postNativeHudMessage({ action: "resize", width: 528, height: 464, mode: "edge-right" }),
    ).toBe(false);

    Reflect.set(window, "__TONGJI_HUD_DESKTOP__", true);
    expect(hud.refreshDesktopAppFlag()).toBe(true);
    expect(hud.isDesktopApp.value).toBe(true);

    const postMessageSpy = vi.fn();
    Reflect.set(window, "webkit", {
      messageHandlers: {
        tongjiHud: {
          postMessage: postMessageSpy,
        },
      },
    });

    expect(postNativeHudMessage({ action: "openRoute", path: "/settings" })).toBe(true);
    expect(postMessageSpy).toHaveBeenCalledWith({ action: "openRoute", path: "/settings" });

    expect(postNativeHudMessage({ action: "startWindowDrag" })).toBe(true);
    expect(postMessageSpy).toHaveBeenCalledWith({ action: "startWindowDrag" });

    expect(postNativeHudMessage({ action: "toggleWindowZoom" })).toBe(true);
    expect(postMessageSpy).toHaveBeenCalledWith({ action: "toggleWindowZoom" });

    expect(postNativeHudMessage({ action: "startOverlayDrag" })).toBe(true);
    expect(postMessageSpy).toHaveBeenCalledWith({ action: "startOverlayDrag" });

    expect(postNativeHudMessage({ action: "toggleHud" })).toBe(true);
    expect(postMessageSpy).toHaveBeenCalledWith({ action: "toggleHud" });

    expect(postNativeHudMessage({ action: "setMode", mode: "edge-left" })).toBe(true);
    expect(postMessageSpy).toHaveBeenCalledWith({ action: "setMode", mode: "edge-left" });

    const throwingSpy = vi.fn(() => {
      throw new Error("bridge disconnected");
    });
    Reflect.set(window, "webkit", {
      messageHandlers: {
        tongjiHud: {
          postMessage: throwingSpy,
        },
      },
    });
    expect(postNativeHudMessage({ action: "openTongjiAuth" })).toBe(false);
  });
});
