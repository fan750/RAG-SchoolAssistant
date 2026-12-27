import { enableAutoUnmount, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { CommunityTheme, CommunityWindow } from "../src/api/campusStats";
import CommunityPulse from "../src/components/stats/CommunityPulse.vue";

enableAutoUnmount(afterEach);
afterEach(() => vi.unstubAllGlobals());

function theme(name: string, count: number, previousCount: number | null): CommunityTheme {
  return {
    name, count, previousCount,
    examples: Array.from({ length: count }, (_, index) => ({
      title: name + "讨论 " + (index + 1), category: "课程讨论", url: "https://f.yourtj.de/p/post/" + (100 - index),
    })),
  };
}

const week: CommunityWindow = {
  days: 7, startDate: "2027-01-01", endDate: "2027-01-07", previousStartDate: "2026-12-25",
  total: 97, previousTotal: 106, partial: false,
  themes: [theme("选课", 25, 26), theme("考试", 17, 15), theme("校车", 14, null),
    theme("复习", 7, 1), theme("新年", 4, 0), theme("课表", 3, 3), theme("竞赛", 2, 0)],
};
const month: CommunityWindow = {
  days: 30, startDate: "2026-12-09", endDate: week.endDate, previousStartDate: "2026-11-09",
  total: 302, previousTotal: 215, partial: false,
  themes: [theme("选课", 53, 10), theme("校车", 20, 9)],
};

function render(windows: readonly CommunityWindow[] = [week, month]) {
  const wrapper = mount(CommunityPulse, {
    props: { windows, fetchedAt: "2027-01-07T08:10:00Z", stale: false },
  });
  const hot = () => wrapper.findAll("[data-theme-name]").map(row => row.attributes("data-theme-name"));
  const rising = () => wrapper.findAll("[data-rising-name]").map(row => row.attributes("data-rising-name"));
  const titles = () => wrapper.findAll("a").map(anchor => anchor.attributes("title"));
  const click = (label: string) => wrapper.get('[aria-label="' + label + '"]').trigger("click");
  return { wrapper, hot, rising, titles, click };
}

describe("YourTJ 热议与升温话题", () => {
  it("ranks current counts and increases separately, showing both calendars and actual post totals", () => {
    const { wrapper, hot, rising } = render();
    const summary = wrapper.get(".scope");
    expect(summary.text()).toContain("12/25–12/31 106 帖");
    expect(summary.text()).toContain("01/01–01/07 97 帖");
    expect(summary.attributes("title")).toContain("同一帖子可涉及多个话题");
    expect(hot()).toEqual(["选课", "考试", "校车", "复习", "新年"]);
    expect(rising()).toEqual(["复习", "新年", "考试", "竞赛"]);
    const first = wrapper.get("[data-rising-name]");
    expect(first.text()).toContain("复习讨论 1");
    expect(first.attributes("aria-label")).toBe("复习，上期 1 帖，本期 7 帖，增加 6 帖");
    expect(wrapper.get('[data-rising-name="新年"]').attributes("aria-label")).toContain("上期 0 帖");
    expect(wrapper.text()).not.toMatch(/%|浏览|回复/);
  });

  it("excludes themes whose counts only grew with overall traffic", () => {
    const { rising, hot } = render([{ ...week, total: 200, previousTotal: 100,
      themes: [theme("选课", 30, 11), theme("期末", 27, 13), theme("图书馆", 20, 10),
        theme("选修课", 10, 8), theme("失物招领", 3, 0)],
    }]);
    expect(rising()).toEqual(["选课", "期末", "失物招领"]);
    expect(hot()).toContain("选修课");
  });

  it("switches periods without carrying over a selected topic or page, and respects a lone available period", async () => {
    const { wrapper, hot, rising, click } = render();
    await click("热议话题下一页");
    await wrapper.get('[data-theme-name="竞赛"]').trigger("click");
    await wrapper.get('[data-days="30"]').trigger("click");
    expect(wrapper.find('[data-testid="topic-examples"]').exists()).toBe(false);
    expect(rising()).toEqual(["选课", "校车"]);
    expect(wrapper.get(".scope").text()).toContain("11/09–12/08 215 帖");
    expect(wrapper.get(".scope").text()).toContain("12/09–01/07 302 帖");
    await wrapper.get('[data-days="7"]').trigger("click");
    expect(hot()[0]).toBe("选课");
    await wrapper.setProps({ windows: [month] });
    expect(wrapper.get('[data-days="7"]').attributes("disabled")).toBeDefined();
    expect(wrapper.get('[data-days="30"]').attributes("aria-pressed")).toBe("true");
    expect(rising()).toEqual(["选课", "校车"]);
  });

  it("opens examples from either ranking and returns to the previously visible page", async () => {
    const themes = Array.from({ length: 8 }, (_, i) => theme("课程" + i, 13 - i, 0));
    const { wrapper, hot, rising, titles, click } = render([{ ...week, themes }]);
    await click("升温话题下一页");
    await wrapper.get('[data-rising-name="课程6"]').trigger("click");
    expect(titles()[0]).toBe("课程6讨论 1");
    await click("相关帖子下一页");
    expect(titles()).toEqual(["课程6讨论 6", "课程6讨论 7"]);
    await click("返回升温话题");
    expect(rising()).toEqual(["课程5", "课程6", "课程7"]);
    expect(hot()[0]).toBe("课程0");
    const themeRow = wrapper.get('[data-theme-name="课程2"]');
    await themeRow.trigger("click");
    expect(themeRow.attributes("aria-pressed")).toBe("true");
    expect(titles()[0]).toBe("课程2讨论 1");
    await themeRow.trigger("click");
    expect(rising()[0]).toBe("课程5");
  });

  it("preserves a selected topic across a failed refresh, then drops it when absent from the new ranking", async () => {
    const { wrapper, titles, rising } = render();
    await wrapper.get('[data-theme-name="复习"]').trigger("click");
    await wrapper.setProps({ stale: true });
    expect(wrapper.get("time").text()).toContain("上次同步");
    expect(wrapper.get("time").attributes("title")).toContain("16:10");
    expect(titles()[0]).toBe("复习讨论 1");
    await wrapper.setProps({ stale: false, windows: [{ ...week, themes: [theme("校车", 22, 8)] }] });
    expect(rising()).toEqual(["校车"]);
    expect(titles()).toEqual([]);
  });

  it("keeps partial periods and missing baselines distinct from a confirmed zero", async () => {
    const { wrapper, rising, hot } = render([{ ...week, previousTotal: null }]);
    expect(rising()).toEqual([]);
    expect(wrapper.get('[role="status"]').text()).toContain("上期数据不全");
    expect(hot()[0]).toBe("选课");
    await wrapper.setProps({ windows: [{ ...week, startDate: "2027-01-03", partial: true }] });
    expect(wrapper.get(".scope").text()).toContain("01/03–01/07");
    expect(rising()).toEqual([]);
    expect(wrapper.get('[role="status"]').text()).toContain("本期数据不全");
    await wrapper.setProps({ windows: [{ ...week, previousTotal: 0, themes: [theme("考试", 3, 0)] }] });
    expect(rising()).toEqual(["考试"]);
    await wrapper.setProps({ windows: [{ ...week, themes: [], total: 0 }] });
    expect(wrapper.text()).toContain("暂无热议话题");
    expect(wrapper.text()).toContain("暂无升温话题");
  });

  it("opens the public post through the native bridge with a browser link fallback", async () => {
    const postMessage = vi.fn();
    vi.stubGlobal("webkit", { messageHandlers: { tongjiHud: { postMessage } } });
    const { wrapper } = render();
    await wrapper.get('[data-theme-name="校车"]').trigger("click");
    const anchor = wrapper.get("a");
    expect(anchor.attributes("href")).toBe("https://f.yourtj.de/p/post/100");
    expect(anchor.attributes("target")).toBe("_blank");
    expect(anchor.attributes("rel")).toBe("noopener noreferrer");
    const click = new MouseEvent("click", { cancelable: true });
    anchor.element.dispatchEvent(click);
    expect(click.defaultPrevented).toBe(true);
    expect(postMessage).toHaveBeenCalledWith({ action: "openExternal", url: "https://f.yourtj.de/p/post/100" });
  });
});
