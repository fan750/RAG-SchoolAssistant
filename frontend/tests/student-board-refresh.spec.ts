import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, ref } from "vue";

import { createFallbackStudentBoard, type StudentBoardRefresh } from "../src/api/studentBoard";
import { useStudentBoardRefresh } from "../src/composables/useStudentBoardRefresh";

function mountBoard(load: (source?: StudentBoardRefresh) => Promise<void>, live = false) {
  const board = ref(createFallbackStudentBoard());
  if (live) {
    board.value = {
      ...board.value,
      sources: { jw: { status: "ok", fetchedAt: null, refreshing: false } },
    };
  }
  const wrapper = mount(defineComponent({
    setup() { return useStudentBoardRefresh({ board, load }); },
    template: "<span>{{ now.getMinutes() }}</span>",
  }));
  return { board, wrapper };
}

describe("student board refresh", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2026, 11, 27, 9, 10, 59));
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("reconciles once at registration and reads again only when the backend version changes", async () => {
    const updates = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(Response.json({ version: 3 }))
      .mockResolvedValueOnce(Response.json({ version: 3 }))
      .mockResolvedValueOnce(Response.json({ version: 4 }))
      .mockImplementation(() => new Promise<Response>(() => {}));
    const load = vi.fn(async () => {});
    const { wrapper } = mountBoard(load, true);
    await flushPromises();
    expect(load).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(100);
    expect(load).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(100);
    expect(load).toHaveBeenCalledTimes(3);
    await vi.advanceTimersByTimeAsync(100);
    expect(updates.mock.calls.map(([url]) => String(url))).toEqual(
      [0, 3, 3, 4].map((version) => `/api/v1/hud/updates?since=${version}`),
    );
    const signal = updates.mock.calls.at(-1)?.[1]?.signal;
    wrapper.unmount();
    expect(signal?.aborted).toBe(true);
  });

  it("coalesces repeated reads and queues one changed query behind the active source", async () => {
    let finish!: () => void;
    const load = vi.fn(async (_source?: StudentBoardRefresh) => {})
      .mockImplementationOnce(() => new Promise<void>((resolve) => { finish = resolve; }));
    const { wrapper } = mountBoard(load);
    const first = wrapper.vm.refresh();
    expect(wrapper.vm.refresh("canvas")).toBe(first);
    void wrapper.vm.refresh("canvas");
    void wrapper.vm.invalidate();
    void wrapper.vm.invalidate();
    expect(load).toHaveBeenCalledTimes(1);
    finish();
    await first;
    expect(load.mock.calls).toEqual([[undefined], ["canvas"]]);
    wrapper.unmount();
  });

  it("picks up a newer version arriving mid-read without parallel or repeated reloads", async () => {
    let finish!: () => void;
    const load = vi.fn(async () => {})
      .mockImplementationOnce(() => new Promise<void>((resolve) => { finish = resolve; }));
    const { wrapper } = mountBoard(load);
    void wrapper.vm.invalidate();
    void wrapper.vm.invalidate();
    expect(load).toHaveBeenCalledTimes(1);
    finish();
    await flushPromises();
    expect(load).toHaveBeenCalledTimes(2);
    wrapper.unmount();
  });

  it("pauses hidden windows, wakes once and ticks the minute label without a second read", async () => {
    const load = vi.fn(async () => {});
    const { wrapper } = mountBoard(load);
    await flushPromises();
    await vi.advanceTimersByTimeAsync(1_000);
    expect(wrapper.text()).toBe("11");
    const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true);
    document.dispatchEvent(new Event("visibilitychange"));
    await vi.advanceTimersByTimeAsync(120_000);
    expect(load).toHaveBeenCalledTimes(1);
    hidden.mockReturnValue(false);
    document.dispatchEvent(new Event("visibilitychange"));
    window.dispatchEvent(new Event("focus"));
    await flushPromises();
    expect(load).toHaveBeenCalledTimes(2);
    expect(wrapper.text()).toBe("13");
    wrapper.unmount();
    window.dispatchEvent(new Event("online"));
    await vi.advanceTimersByTimeAsync(45_000);
    expect(load).toHaveBeenCalledTimes(2);
  });

  it("falls back to fast reads until syncing finishes, then returns to idle cadence", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("updates unavailable"));
    const load = vi.fn(async () => {});
    const { board, wrapper } = mountBoard(load, true);
    board.value = { ...board.value, canvasTodos: { ...board.value.canvasTodos, status: "syncing" } };
    await flushPromises();
    board.value = { ...board.value, canvasTodos: { ...board.value.canvasTodos, status: "ok" } };
    await vi.advanceTimersByTimeAsync(2_000);
    expect(load).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(44_999);
    expect(load).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(1);
    expect(load).toHaveBeenCalledTimes(3);
    wrapper.unmount();
  });
});
