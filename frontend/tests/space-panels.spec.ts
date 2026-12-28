import { afterEach, describe, expect, it, vi } from "vitest";
import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils";

import LibraryPanel from "../src/components/portal/LibraryPanel.vue";
import TravelPanel from "../src/components/portal/TravelPanel.vue";
import { useAuthStore } from "../src/composables/useAuthStore";

enableAutoUnmount(afterEach);
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  useAuthStore().resetForTests();
});

function envelope(data: unknown) {
  return Response.json({
    status: "ok", fetched_at: "2026-12-27T00:15:00Z",
    official_portal_url: "https://www.lib.tongji.edu.cn/", data,
  });
}

describe("图书馆与出行分区", () => {
  it("shows actual branch opening hours to visitors without reading loans or inventing a missing time", async () => {
    const query = vi.fn(async (input: RequestInfo | URL) => {
      if (String(input).includes("/library/books")) {
        return envelope({ items: [{ title: "建筑空间设计", url: "https://findtongji.libsp.cn/#/1" }] });
      }
      return envelope({
        library_hours_siping: [{ branch: "四平", hours: ["09:00 – 20:00", "服务台 10:00 – 16:00"] }],
      });
    });
    vi.stubGlobal("fetch", query);
    const wrapper = mount(LibraryPanel);
    await flushPromises();
    expect(query).toHaveBeenCalledTimes(1);
    expect(wrapper.text()).toContain("09:00 – 20:00");
    expect(wrapper.text()).toContain("开放时间待核实");
    expect(wrapper.text()).not.toContain("08:00 - 22:00");
    expect(wrapper.text()).toContain("登录查看余座与借阅");
    expect(wrapper.text()).not.toContain("登录后查看借阅");
    await wrapper.get("input").setValue("建筑空间");
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(wrapper.get(".book a").text()).toContain("建筑空间设计");
    expect(wrapper.text()).not.toContain("返回借阅");
    await wrapper.findAll("button").find(b => b.text() === "清空结果")!.trigger("click");
    expect(wrapper.text()).not.toContain("检索结果");
  });

  it("keeps all seats and catalogue results, with a direct return to current loans", async () => {
    useAuthStore().authStatus.value = {
      appAuthenticated: true, user: null, cliInstalled: true,
      sites: { jw: "authenticated", canvas: "authenticated", card: "authenticated", space: "authenticated" },
      checkedAt: "2026-12-27T00:15:00Z",
    };
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/library/seats")) {
        return envelope({
          seats: Array.from({ length: 8 }, (_, i) => ({ branch: "分馆 " + i, available: i, total: 8 })),
          loans: [{ title: "当前借阅中的书", due_date: "2027-01-07" }],
        });
      }
      if (url.includes("/library/books")) {
        return envelope({ items: Array.from({ length: 10 }, (_, i) => ({
          title: "图书 " + i, url: "https://findtongji.libsp.cn/#/" + i,
        })) });
      }
      return envelope({});
    }));
    const wrapper = mount(LibraryPanel);
    await flushPromises();
    expect(wrapper.findAll("[data-testid=library-area]")).toHaveLength(8);
    expect(wrapper.text()).toContain("2027-01-07 到期");
    await wrapper.get("input").setValue("检索词");
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(wrapper.text()).toContain("图书 9");
    expect(wrapper.text()).not.toContain("当前借阅中的书");
    await wrapper.findAll("button").find((b) => b.text() === "返回借阅")!.trigger("click");
    expect(wrapper.text()).toContain("当前借阅中的书");
  });

  it("keeps departures and venues, verifies rooms and opens the official services directly", async () => {
    vi.setSystemTime(new Date("2026-12-27T00:15:00Z"));
    const postMessage = vi.fn();
    vi.stubGlobal("webkit", { messageHandlers: { tongjiHud: { postMessage } } });
    const query = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/life/shuttle")) {
        return envelope({
          shuttle_lines: [{ line: "11 号线", from: "地铁站", to: "嘉定", stop: "车站", schedule: "常规时刻", departures: ["08:00", "08:30"], notes: "工作日" }],
          next_buses: [{ from: "四平", to: "嘉定", departure: "2026-12-27T03:40:00Z", stop: "广楼站" }],
        });
      }
      if (url.includes("/life/sports")) {
        return envelope({ venues: Array.from({ length: 9 }, (_, i) => ({ name: "球馆 " + i, hours: "08:00-19:00" })) });
      }
      return envelope({ buildings: [], rooms: url.includes("?room=")
        ? [{ name: "安楼 301", status: "不可用" }] : ["安楼 301"] });
    });
    vi.stubGlobal("fetch", query);
    const wrapper = mount(TravelPanel);
    await flushPromises();
    expect(wrapper.text()).toContain("地铁站 → 嘉定");
    expect(wrapper.text()).toContain("工作日");
    expect(wrapper.text()).toContain("常规时刻");
    expect(wrapper.text()).toContain("08:30");
    expect(wrapper.text()).toContain("11:40");
    expect(wrapper.text()).toContain("广楼站");
    expect(wrapper.text()).not.toContain("T03:40");
    expect(wrapper.findAll("[data-testid=sports-venue-row]")).toHaveLength(9);
    const room = wrapper.get("[data-testid=room-result-row]");
    expect(room.text()).toContain("查状态");
    await room.get("button").trigger("click");
    await flushPromises();
    expect(room.text()).toContain("不可用");
    expect(room.text()).not.toContain("空闲");
    expect(query).toHaveBeenCalledTimes(4);
    await wrapper.get("[data-testid=life-card-shuttle] a").trigger("click");
    await wrapper.get("[data-testid=life-card-sports] a").trigger("click");
    expect(postMessage.mock.calls).toEqual([
      [{ action: "openExternal", url: "https://1.tongji.edu.cn/workbench" }],
      [{ action: "openExternal", url: "https://stadium.tongji.edu.cn/" }],
    ]);
    expect(wrapper.text()).not.toMatch(/问班次|问空教室|问开放时间/);
  });
});
