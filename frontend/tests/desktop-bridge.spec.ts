import { flushPromises } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import {
  installDesktopBridge,
  postNativeHudMessage,
  useHudTheme,
  type NativeHudMessage,
} from "../src/composables/useHudTheme";

function workbenchRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/settings", component: {} },
      { path: "/workbench", component: {} },
      { path: "/hud", component: {} },
    ],
  });
}

describe("Tongji HUD desktop handoff", () => {
  let disconnect: () => void;
  afterEach(() => {
    disconnect();
    Reflect.deleteProperty(window, "__TAURI__");
    Reflect.deleteProperty(window, "__TONGJI_HUD_DESKTOP__");
    Reflect.deleteProperty(window, "webkit");
    useHudTheme().resetForTests();
  });

  it("opens the exact course in the mounted workbench and reflects the Tauri tray state", async () => {
    const router = workbenchRouter();
    const invoke = vi.fn(async () => {});
    Reflect.set(window, "__TONGJI_HUD_DESKTOP__", true);
    Reflect.set(window, "__TAURI__", { core: { invoke } });
    disconnect = installDesktopBridge(router);
    expect(invoke).not.toHaveBeenCalled();
    await router.push("/settings");
    await flushPromises();
    expect(invoke).toHaveBeenCalledWith("hud_message", { payload: { action: "bridgeReady" } });

    const hud = useHudTheme();
    window.dispatchEvent(new CustomEvent("tongji-hud:visibility", { detail: true }));
    expect(hud.floatingHudVisible.value).toBe(true);
    hud.toggleFloatingHud();
    expect(invoke).toHaveBeenCalledWith("hud_message", {
      payload: { action: "setHudVisible", visible: false },
    });
    expect(hud.floatingHudVisible.value).toBe(true);
    window.dispatchEvent(new CustomEvent("tongji-hud:visibility", { detail: false }));
    expect(hud.floatingHudVisible.value).toBe(false);

    const destination = "/workbench?week=next&course=123";
    window.dispatchEvent(new CustomEvent("tongji-hud:navigate", { detail: destination }));
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe(destination);
    disconnect();
    window.dispatchEvent(new CustomEvent("tongji-hud:navigate", { detail: "/settings" }));
    window.dispatchEvent(new CustomEvent("tongji-hud:visibility", { detail: true }));
    await flushPromises();
    expect(hud.floatingHudVisible.value).toBe(false);
    expect(router.currentRoute.value.fullPath).toBe(destination);
  });

  it("uses the Swift payload shape for the overlay readiness, login, drag and course actions", async () => {
    const messages: NativeHudMessage[] = [];
    Reflect.set(window, "__TONGJI_HUD_DESKTOP__", true);
    Reflect.set(window, "webkit", {
      messageHandlers: { tongjiHud: { postMessage: (p: NativeHudMessage) => messages.push(p) } },
    });
    const router = workbenchRouter();
    await router.push("/hud");
    disconnect = installDesktopBridge(router);
    await flushPromises();
    postNativeHudMessage({ action: "authSucceeded" });
    postNativeHudMessage({ action: "startOverlayDrag" });
    postNativeHudMessage({ action: "openRoute", path: "/workbench?course=12" });
    expect(messages).toEqual([
      { action: "bridgeReady" },
      { action: "authSucceeded" },
      { action: "startOverlayDrag" },
      { action: "openRoute", path: "/workbench?course=12" },
    ]);
  });

  it("leaves browser preview independent of native events", async () => {
    const router = workbenchRouter();
    await router.push("/settings");
    disconnect = installDesktopBridge(router);
    const hud = useHudTheme();
    hud.toggleFloatingHud();
    window.dispatchEvent(new CustomEvent("tongji-hud:visibility", { detail: false }));
    window.dispatchEvent(new CustomEvent("tongji-hud:navigate", { detail: "/workbench" }));
    await flushPromises();
    expect(hud.floatingHudVisible.value).toBe(true);
    expect(router.currentRoute.value.fullPath).toBe("/settings");
  });
});
