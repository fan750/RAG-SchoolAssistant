import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { CommunityWindow } from "../src/api/campusStats";
import CommunityPulse from "../src/components/stats/CommunityPulse.vue";

enableAutoUnmount(afterEach);
afterEach(() => vi.unstubAllGlobals());

const url = "https://f.yourtj.de/p/post/";
const shared = { title: "选课时间和校车安排", url: url + "12", category: "校园生活" };
const week: CommunityWindow = {
  days: 7, startDate: "2027-01-01", endDate: "2027-01-07", previousStartDate: "2026-12-25",
  total: 3, previousTotal: 2, partial: false,
  themes: [
    { name: "选课", count: 2, previousCount: 1,
      examples: [shared, { title: "选课冲突怎么解决", url: url + "11", category: "课程讨论" }] },
    { name: "校车", count: 2, previousCount: 0,
      examples: [shared, { title: "校车路线变了吗", url: url + "10", category: "校园生活" }] },
  ],
};
const month: CommunityWindow = {
  ...week, days: 30, startDate: "2026-12-09", previousStartDate: "2026-11-09",
  themes: [{ name: "期末考试", count: 2, previousCount: 1, examples: [
    { title: "求期末真题", category: "课程讨论", url: url + "9" },
    { title: "期末给分怎么样", category: "课程讨论", url: url + "8" },
  ] }],
};

function render(windows = [week, month]) {
  return mount(CommunityPulse, {
    props: { windows, fetchedAt: "2027-01-07T08:10:00Z", stale: false },
  });
}

describe("YourTJ 热议总结", () => {
  it("only sends sampled public titles on request and keeps the original source links", async () => {
    const fetcher = vi.fn(async (_url: string, _init: RequestInit) =>
      Response.json({ summaries: ["选课时间、选课冲突", "校车路线"] }));
    vi.stubGlobal("fetch", fetcher);
    const wrapper = render();
    expect(fetcher).not.toHaveBeenCalled();
    await wrapper.get(".summarize").trigger("click");
    await flushPromises();
    expect(fetcher).toHaveBeenCalledOnce();
    const [path, init] = fetcher.mock.calls[0]!;
    expect(path).toBe("/api/v1/insights/community-digest");
    expect(init.method).toBe("POST");
    expect(init.body).toBe(JSON.stringify({ groups: [
      ["选课时间和校车安排", "选课冲突怎么解决"], ["校车路线变了吗"],
    ] }));
    const digest = wrapper.get('[aria-label="热议总结"]');
    expect(digest.text()).toContain("AI 摘录");
    expect(digest.text()).toContain("选课时间、选课冲突");
    expect(digest.findAll("a").map(a => a.attributes("href"))).toEqual([url + "12", url + "11", url + "10"]);
    await digest.get('[aria-label="返回升温话题"]').trigger("click");
    expect(wrapper.find('[aria-label="升温话题"]').exists()).toBe(true);
  });

  it("keeps local angles and sources when the model or network is unavailable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce(Response.json({ summaries: [] })));
    const wrapper = render();
    await wrapper.get(".summarize").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("本地归纳");
    expect(wrapper.text()).toContain("时间安排、操作方法");
    expect(wrapper.get("a").attributes("href")).toBe(shared.url);
    await wrapper.get('[data-days="30"]').trigger("click");
    await wrapper.get(".summarize").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("12/09–01/07");
    expect(wrapper.text()).toContain("复习资料、考核评分");
    expect(wrapper.get("a").attributes("href")).toBe(url + "9");
  });

  it("drops results when the selected period changes and never summarizes an empty period", async () => {
    let finish!: (response: Response) => void;
    vi.stubGlobal("fetch", () => new Promise<Response>(resolve => { finish = resolve; }));
    const wrapper = render();
    await wrapper.get(".summarize").trigger("click");
    expect(wrapper.get("a").attributes("href")).toBe(shared.url);
    await wrapper.get('[data-days="30"]').trigger("click");
    finish(Response.json({ summaries: ["选课时间", "校车路线"] }));
    await flushPromises();
    expect(wrapper.find('[aria-label="热议总结"]').exists()).toBe(false);
    await wrapper.setProps({ windows: [{ ...month, themes: [] }] });
    expect(wrapper.find(".summarize").exists()).toBe(false);
  });
});
