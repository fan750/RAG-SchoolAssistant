import { enableAutoUnmount, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { CommunityTopic } from "../src/api/campusStats";
import CommunityPulse from "../src/components/stats/CommunityPulse.vue";

enableAutoUnmount(afterEach);
afterEach(() => vi.unstubAllGlobals());

function topic(id: number, category: string, replyCount: number, viewCount: number | null = null): CommunityTopic {
  return {
    id: String(id), title: "新帖" + id, category, replyCount, viewCount,
    likeCount: null, url: "https://f.yourtj.de/p/post/" + id,
  };
}

const topics = [
  topic(7, "校园", 0, 0), topic(6, "学习", 2, 18), topic(5, "学习", 0),
  topic(4, "学习", 7, 6), topic(3, "校园", 7, 300), topic(2, "求职", 1), topic(1, "校园", 0, 8),
];

function render(items: readonly CommunityTopic[] = topics) {
  const wrapper = mount(CommunityPulse, {
    props: { topics: items, fetchedAt: "2026-12-27T08:10:00Z", partial: false },
  });
  const titles = () => wrapper.findAll("a").map(anchor => anchor.attributes("title"));
  const selectMode = (label: string) =>
    wrapper.findAll('[role="group"] button').find(button => button.text() === label)!.trigger("click");
  return { wrapper, titles, selectMode };
}

describe("YourTJ 新帖", () => {
  it("counts only this sample and links each category to its ranked posts", async () => {
    const { wrapper, titles } = render();
    expect(wrapper.text()).toContain("最近 7 条");
    expect(wrapper.findAll("button[title]").map(button => button.text())).toEqual(["校园3", "学习3", "求职1"]);
    expect(titles()).toEqual(["新帖4", "新帖3", "新帖6", "新帖2", "新帖7"]);
    await wrapper.get('[aria-label="社区新帖下一页"]').trigger("click");
    expect(titles()).toEqual(["新帖5", "新帖1"]);
    const learning = wrapper.get('button[title="学习"]');
    await learning.trigger("click");
    expect(learning.attributes("aria-pressed")).toBe("true");
    expect(titles()).toEqual(["新帖4", "新帖6", "新帖5"]);
    await wrapper.get('[aria-label="查看全部板块"]').trigger("click");
    expect(learning.attributes("aria-pressed")).toBe("false");
    expect(titles()[1]).toBe("新帖3");
    expect(wrapper.get('[aria-label="社区新帖翻页"]').text()).toContain("1 / 2");
  });

  it("preserves feed order among unanswered posts, including a meaningful empty state", async () => {
    const { wrapper, titles, selectMode } = render();
    await wrapper.get('[aria-label="社区新帖下一页"]').trigger("click");
    await selectMode("待回应");
    expect(titles()).toEqual(["新帖7", "新帖5", "新帖1"]);
    expect(wrapper.get('a[title="新帖1"]').text()).toContain("8 浏览");
    expect(wrapper.get('a[title="新帖5"]').text()).toContain("0 回复");
    await wrapper.get('button[title="求职"]').trigger("click");
    expect(wrapper.get('[role="status"]').text()).toContain("都已有回复");
    await wrapper.get('button[title="求职"]').trigger("click");
    expect(titles()).toEqual(["新帖7", "新帖5", "新帖1"]);
  });

  it("ranks observed views including zero, without turning missing values into counts", async () => {
    const { wrapper, titles, selectMode } = render([{ ...topics[0]!, likeCount: 0 }, ...topics.slice(1)]);
    expect(wrapper.get('a[title="新帖7"]').text()).toContain("0 赞");
    expect(wrapper.get('a[title="新帖2"]').text()).toContain("— 赞");
    expect(wrapper.get('a[title="新帖2"]').text()).toContain("— 浏览");
    await selectMode("浏览最多");
    expect(titles()).toEqual(["新帖3", "新帖6", "新帖1", "新帖4", "新帖7"]);
    expect(wrapper.get('a[title="新帖7"]').text()).toContain("0 浏览");
    await wrapper.get('button[title="求职"]').trigger("click");
    expect(wrapper.get('[role="status"]').text()).toBe("暂无浏览数据");
    await wrapper.setProps({ topics: [topic(8, "生活", 2)], fetchedAt: null, partial: true });
    expect(wrapper.text()).toContain("部分同步");
    expect(wrapper.text()).not.toContain("浏览最多");
    expect(wrapper.find("time").exists()).toBe(false);
    expect(titles()).toEqual(["新帖8"]);
  });

  it("pages all boards independently and allows clearing an off-page selection", async () => {
    const { wrapper, titles } = render(Array.from({ length: 8 }, (_, i) => topic(i, "分类" + i, i)));
    await wrapper.get('[aria-label="社区板块下一页"]').trigger("click");
    await wrapper.get('button[title="分类6"]').trigger("click");
    expect(titles()).toEqual(["新帖6"]);
    await wrapper.get('[aria-label="社区板块上一页"]').trigger("click");
    expect(titles()).toEqual(["新帖6"]);
    await wrapper.get('[aria-label="查看全部板块"]').trigger("click");
    expect(titles()[0]).toBe("新帖7");
  });

  it("opens the public post through the native bridge with a plain browser link fallback", async () => {
    const postMessage = vi.fn();
    vi.stubGlobal("webkit", { messageHandlers: { tongjiHud: { postMessage } } });
    const { wrapper } = render();
    const anchor = wrapper.get("a");
    expect(anchor.attributes("href")).toBe(topics[3]!.url);
    expect(anchor.attributes("target")).toBe("_blank");
    expect(anchor.attributes("rel")).toBe("noopener noreferrer");
    expect(anchor.find("time").exists()).toBe(false);
    const click = new MouseEvent("click", { cancelable: true });
    anchor.element.dispatchEvent(click);
    expect(click.defaultPrevented).toBe(true);
    expect(postMessage).toHaveBeenCalledWith({ action: "openExternal", url: topics[3]!.url });
  });
});
