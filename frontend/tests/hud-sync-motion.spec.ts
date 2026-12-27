import { mount } from "@vue/test-utils";
import { afterEach, expect, it, vi } from "vitest";
import { nextTick } from "vue";

import HudGlowLayer from "../src/components/hud/HudGlowLayer.vue";
import * as gpu from "../src/components/hud/glow/glow-gpu";
import { useHudTheme } from "../src/composables/useHudTheme";
import HudOverlayView from "../src/views/HudOverlayView.vue";

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  useHudTheme().resetForTests();
});

it("opens with the workbench theme and follows changes from another window", async () => {
  vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("Offline"));
  useHudTheme().setTheme("light");
  const wrapper = mount(HudOverlayView, { props: { pollIntervalMs: 0 } });
  const island = wrapper.get('[data-testid="hud-edge-root"]');
  expect(island.attributes("data-theme")).toBe("light");

  const key = "tongji-hud:theme";
  window.dispatchEvent(new StorageEvent("storage", { key, newValue: "dark" }));
  await nextTick();
  expect(island.attributes("data-theme")).toBe("dark");
  expect(document.documentElement.dataset.theme).toBe("dark");

  window.dispatchEvent(new StorageEvent("storage", { key, newValue: "invalid" }));
  await nextTick();
  expect(island.attributes("data-theme")).toBe("dark");
  wrapper.unmount();
});

it("keeps the scan in place when changing speed in both directions", async () => {
  vi.useFakeTimers({ toFake: ["performance", "setInterval", "clearInterval"] });
  const update = vi.fn<gpu.GpuPaint["update"]>();
  vi.spyOn(gpu, "startGpuPaint").mockReturnValue({ update, dispose: vi.fn() });
  const wrapper = mount(HudGlowLayer, {
    props: {
      edgeSide: "edge-right",
      variant: "strip",
      stops: ["#62c5fb"],
      active: false,
      pulseKey: 0,
      glowEffect: "scan",
    },
  });
  await nextTick();
  vi.advanceTimersByTime(2000);
  expect(update.mock.lastCall?.[0].clock).toBeCloseTo(2);

  await wrapper.setProps({ active: true });
  await nextTick();
  expect(update.mock.lastCall?.[0].cycle).toBe(3);
  expect(update.mock.lastCall?.[0].clock).toBeCloseTo(6 / 7);

  vi.advanceTimersByTime(300);
  await wrapper.setProps({ active: false });
  await nextTick();
  expect(update.mock.lastCall?.[0].cycle).toBe(7);
  expect(update.mock.lastCall?.[0].clock).toBeCloseTo(2.7);
  wrapper.unmount();
});
