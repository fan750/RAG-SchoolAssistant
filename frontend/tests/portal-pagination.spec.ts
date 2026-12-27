import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useAuthStore } from "../src/composables/useAuthStore";
import { buildRouter } from "../src/router";
import PortalView from "../src/views/PortalView.vue";

enableAutoUnmount(afterEach);
afterEach(() => {
  useAuthStore().resetForTests();
  vi.unstubAllGlobals();
});

const jwPath = "/api/v1/campus-services/jw/notices";
const publicPath = "/api/v1/public/entries";
const deptPath = "/api/v1/campus-services/notices";
const notices = Array.from({ length: 34 }, (_, i) => ({
  id: String(i + 1), title: (i < 23 ? "选课" : "考试") + (i + 1),
}));

function entries(ids: number[], total: number) {
  return Response.json(ids.map(id => ({
    entry_id: "00000000-0000-4000-8000-" + String(id).padStart(12, "0"),
    title: "活动" + id, scene: id % 2 ? "lecture" : "notice", display_status: "published",
    pending_fields: [], source_url: "https://example.edu/events/" + id,
  })), { headers: { "X-Total-Count": String(total) } });
}

function department(ids: number[], hasNext: boolean) {
  const items = ids.map(id => ({ title: "部门通知" + id, url: "https://example.edu/notices/" + id }));
  return Response.json({ status: "ok", data: { items, has_next: hasNext } });
}

async function openPortal(responses: Record<string, () => Response> = {}) {
  const router = buildRouter(true);
  await router.push("/portal");
  useAuthStore().authStatus.value = {
    appAuthenticated: true, user: null, cliInstalled: true,
    sites: { jw: "authenticated", canvas: "authenticated", card: "authenticated", space: "unknown" },
    checkedAt: "2026-12-25T00:00:00Z",
  };
  const requests: string[] = [];
  vi.stubGlobal("fetch", async (url: string) => {
    const path = decodeURIComponent(url);
    requests.push(path);
    if (responses[path]) return responses[path]();
    if (path === jwPath) return Response.json({ status: "ok", data: { items: notices } });
    if (path.startsWith(publicPath)) return entries([], 0);
    if (path.includes("/hud/student-board")) return Response.json({});
    return Response.json({ status: "ok", data: { items: [] } });
  });
  const wrapper = mount(PortalView, { attachTo: document.body, global: { plugins: [router] } });
  await flushPromises();
  return { wrapper, requests };
}

describe("百宝箱通知翻页", () => {
  it("reaches all 34 notices exactly once and stops on the partial last page", async () => {
    const { wrapper, requests } = await openPortal();
    const card = wrapper.get('[data-testid="jw-notices-card"]');
    const next = card.get('[aria-label="教务公告下一页"]');
    expect(card.text()).toContain("34 条");
    expect(card.get('[aria-label="教务公告上一页"]').attributes("disabled")).toBeDefined();
    const titles: string[] = [];
    for (let page = 1; page <= 7; page++) {
      expect(card.text()).toContain(page + " / 7");
      titles.push(...card.findAll('[data-testid="jw-notice-row"]').map(row => row.text()));
      if (page < 7) await next.trigger("click");
    }
    expect(titles).toEqual(notices.map(item => item.title));
    expect(next.attributes("disabled")).toBeDefined();
    expect(requests.filter(path => path.startsWith(jwPath))).toEqual([jwPath]);
  });

  it("resets a search to page one and retains the filtered page after reading and switching tabs", async () => {
    const { wrapper, requests } = await openPortal({
      [jwPath + "/29"]: () => Response.json({ status: "ok", data: {
        item: { id: "29", title: "考试29", body: "请携带学生证" },
      } }),
    });
    await wrapper.get('[aria-label="教务公告跳转页码"]').setValue("7");
    expect(wrapper.get('[data-testid="jw-notice-row"]').text()).toBe("考试31");
    await wrapper.get('[aria-label="搜索1系统教务公告"]').setValue("考试");
    expect(wrapper.get('[aria-label="教务公告翻页"]').text()).toContain("1 / 3");
    expect(wrapper.get('[data-testid="jw-notice-row"]').text()).toBe("考试24");
    await wrapper.get('[aria-label="教务公告下一页"]').trigger("click");
    await wrapper.get('[data-testid="jw-notice-row"] button').trigger("click");
    await flushPromises();
    const reader = wrapper.get('[data-testid="jw-notice-detail"]');
    expect(reader.text()).toContain("请携带学生证");
    await reader.get("header button").trigger("click");
    expect(wrapper.find('[data-testid="jw-notice-detail"]').exists()).toBe(false);
    expect(wrapper.get('[data-testid="jw-notice-row"]').text()).toBe("考试29");
    await wrapper.get("#tab-guides").trigger("click");
    await flushPromises();
    expect(wrapper.find('[data-testid="portal-services"]').exists()).toBe(true);
    await wrapper.get("#tab-notices").trigger("click");
    await flushPromises();
    expect(wrapper.get('[aria-label="教务公告翻页"]').text()).toContain("2 / 3");
    expect(wrapper.get('[data-testid="jw-notice-row"]').text()).toBe("考试29");
    expect(requests.filter(path => path.startsWith(jwPath))).toEqual([jwPath, jwPath + "/29"]);
  });

  it("returns focus to the same notice when resizing moves its row to another page", async () => {
    let resizeSchool!: (height: number) => void;
    vi.stubGlobal("ResizeObserver", class {
      constructor(private notify: (entries: { contentRect: { height: number } }[]) => void) {}
      observe(el: Element) {
        if (el.closest('[data-testid="jw-notices-card"]')) {
          resizeSchool = height => this.notify([{ contentRect: { height } }]);
        }
      }
      disconnect() {}
    });
    const { wrapper } = await openPortal({
      [jwPath + "/5"]: () => Response.json({ status: "ok", data: { item: notices[4] } }),
    });
    const selector = '[data-testid="jw-notice-row"] button[data-id="5"]';
    await wrapper.get(selector).trigger("click");
    await flushPromises();
    const close = wrapper.get('[data-testid="jw-notice-detail"] header button');
    expect(document.activeElement).toBe(close.element);
    resizeSchool(120);
    await flushPromises();
    expect(wrapper.find(selector).exists()).toBe(false);
    await close.trigger("keydown", { key: "Escape" });
    await flushPromises();
    expect(document.activeElement).toBe(wrapper.get(selector).element);
  });

  it("requests each public page from the server and resets paging when filtering lectures", async () => {
    const { wrapper, requests } = await openPortal({
      [publicPath + "?page=1&page_size=4"]: () => entries([1, 2, 3, 4], 9),
      [publicPath + "?page=2&page_size=4"]: () => entries([5, 6, 7, 8], 9),
      [publicPath + "?page=1&page_size=4&scene=lecture"]: () => entries([1, 3, 5, 7], 5),
      [publicPath + "?page=2&page_size=4&scene=lecture"]: () => entries([9], 5),
    });
    const card = wrapper.get('[data-testid="verified-announcements-card"]');
    const titles = () => card.findAll('[data-testid="lecture-row"] a').map(row => row.attributes("title"));
    const next = card.get('[aria-label="讲座与公告下一页"]');
    expect(card.text()).toContain("1 / 3");
    await next.trigger("click");
    await flushPromises();
    expect(titles()).toEqual(["活动5", "活动6", "活动7", "活动8"]);
    await card.get('[aria-label="按类型筛选校内公告"]').setValue("lecture");
    await flushPromises();
    expect(card.text()).toContain("1 / 2");
    expect(titles()).toEqual(["活动1", "活动3", "活动5", "活动7"]);
    await next.trigger("click");
    await flushPromises();
    expect(titles()).toEqual(["活动9"]);
    expect(next.attributes("disabled")).toBeDefined();
    expect(requests.filter(path => path.startsWith(publicPath))).toHaveLength(4);
  });

  it("keeps a pending lecture linked to its source without presenting an outdated time", async () => {
    const { wrapper } = await openPortal({
      [publicPath + "?page=1&page_size=4"]: () => Response.json([{
        entry_id: "00000000-0000-4000-8000-000000000001",
        title: "学术讲座", scene: "lecture", display_status: "pending_change",
        pending_fields: ["time"], confirmed_time: "周一 12:00", source_url: "https://example.edu/events/1",
      }]),
    });
    const row = wrapper.get('[data-testid="lecture-row"]');
    expect(row.text()).toContain("部分信息待核实");
    expect(row.text()).not.toContain("周一 12:00");
    expect(row.get("a").attributes("href")).toBe("https://example.edu/events/1");
  });

  it("keeps the original community ranks and destinations when paging", async () => {
    const items = Array.from({ length: 7 }, (_, i) => ({
      title: "热帖" + (i + 1), url: "https://f.yourtj.de/d/" + (i + 1),
    }));
    const { wrapper } = await openPortal({
      "/api/v1/hud/student-board": () => Response.json({ yourtj_hot: { status: "ok", items } }),
    });
    const card = wrapper.get('[data-testid="portal-community"]');
    const next = card.get('[aria-label="YourTJ 热门下一页"]');
    await next.trigger("click");
    expect(card.findAll("li a").map(a => a.attributes("href"))).toEqual(items.slice(5).map(post => post.url));
    expect(card.get("li").text()).toContain("06热帖6");
    expect(next.attributes("disabled")).toBeDefined();
    await card.get('[aria-label="YourTJ 热门上一页"]').trigger("click");
    expect(card.get("li").text()).toContain("01热帖1");
  });

  it("loads the next department batch once, removes overlap and pages back locally", async () => {
    const first = deptPath + "/latest?source=all";
    const { wrapper, requests } = await openPortal({
      [first]: () => department([1, 2, 3, 4], true),
      [first + "&page=2"]: () => department([4, 5, 6], false),
    });
    const card = wrapper.get('[data-testid="dept-notices-card"]');
    const next = card.get('[aria-label="部门通知下一页"]');
    await next.trigger("click");
    await flushPromises();
    expect(card.findAll('[data-testid="department-notice-row"]').map(row => row.text())).toEqual(["部门通知5", "部门通知6"]);
    expect(next.attributes("disabled")).toBeDefined();
    await card.get('[aria-label="部门通知上一页"]').trigger("click");
    expect(card.get('[data-testid="department-notice-row"]').text()).toBe("部门通知1");
    await next.trigger("click");
    await flushPromises();
    expect(card.get('[data-testid="department-notice-row"]').text()).toBe("部门通知5");
    expect(requests.filter(path => path.startsWith(deptPath))).toEqual([first, first + "&page=2"]);
  });

  it("fills a short department page before the next click without skipping items", async () => {
    const first = deptPath + "/latest?source=all";
    const { wrapper } = await openPortal({
      [first]: () => department([1, 2, 3, 4, 5, 6], true),
      [first + "&page=2"]: () => department([7, 8, 9, 10], false),
    });
    const panel = wrapper.get('[data-testid="dept-notices-card"]');
    const next = panel.get('[aria-label="部门通知下一页"]');
    const titles = () => panel.findAll('[data-testid="department-notice-row"]').map(el => el.text());
    await next.trigger("click");
    await flushPromises();
    expect(titles()).toEqual(["部门通知5", "部门通知6", "部门通知7", "部门通知8"]);
    await next.trigger("click");
    await flushPromises();
    expect(titles()).toEqual(["部门通知9", "部门通知10"]);
  });

  it("fills an initially short batch before advancing to the second department page", async () => {
    const first = deptPath + "/latest?source=all";
    const { wrapper, requests } = await openPortal({
      [first]: () => department([1, 2], true),
      [first + "&page=2"]: () => department([2, 3, 4, 5], false),
    });
    const panel = wrapper.get('[data-testid="dept-notices-card"]');
    expect(panel.findAll('[data-testid="department-notice-row"]')).toHaveLength(4);
    await panel.get('[aria-label="部门通知下一页"]').trigger("click");
    expect(panel.get('[data-testid="department-notice-row"]').text()).toBe("部门通知5");
    expect(requests.filter(path => path.startsWith(deptPath))).toEqual([first, first + "&page=2"]);
  });

  it("keeps the submitted search and department when loading more results", async () => {
    const search = deptPath + "?keyword=奖学金";
    const { wrapper, requests } = await openPortal({
      [search + "&source=graduate"]: () => department([11, 12, 13, 14], true),
      [search + "&page=2&source=graduate"]: () => department([15], false),
    });
    const card = wrapper.get('[data-testid="dept-notices-card"]');
    await card.get('[aria-label="通知来源"]').setValue("graduate");
    const input = card.get('[aria-label="检索校内部门通知"]');
    await input.setValue("奖学金");
    await card.get("form").trigger("submit");
    await flushPromises();
    expect(card.get('[data-testid="department-notice-row"]').text()).toBe("部门通知11");
    await input.setValue("新关键词尚未提交");
    await card.get('[aria-label="部门通知下一页"]').trigger("click");
    await flushPromises();
    expect(card.get('[data-testid="department-notice-row"]').text()).toBe("部门通知15");
    expect(requests).toContain(deptPath + "/latest?source=graduate");
  });
});
