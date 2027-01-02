import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";

import CoursePanel from "../src/components/portal/CoursePanel.vue";
import { buildRouter } from "../src/router";

const source = {
  status: "ok",
  fetched_at: "2026-12-27T03:00:00Z",
  official_portal_url: "https://f.yourtj.de/courses",
  data: {
    query: "数据结构",
    courses: [
      { id: 123, code: "CST2304", title: "数据结构", department: "计算机学院",
        instructors: ["张老师"], rating_avg: 4.9, review_count: 12, credit: 3,
        url: "https://f.yourtj.de/courses/123", recent_terms: ["2026-2027-1", "其他"],
        campus: ["四平路校区", "嘉定校区"], course_nature: ["专业必修"] },
      { id: 124, code: "CST2304", title: "数据结构", teacher: "陈老师", rating_avg: 4.7,
        review_count: 32, url: "https://f.yourtj.de/courses/124" },
    ],
    pk_sections: [
      { code: "CST2304", title: "数据结构", campus: ["四平路校区", "嘉定校区"] },
      { code: "CST2305", title: "数据结构实验", teachers: ["王老师"], campus: ["嘉定"],
        arrangements: ["周一 1-3 节"], credit: 1, location: "博楼" },
    ],
  },
};

enableAutoUnmount(afterEach);
afterEach(() => {
  vi.unstubAllGlobals();
});

function mountCoursePanel(router = buildRouter(true)) {
  return mount(CoursePanel, { global: { plugins: [router] } });
}

describe("选课", () => {
  it("loads the displayed topic, keeps ratings and semesters, and opens the selected review in place", async () => {
    const fetcher = vi.fn(async () => Response.json(source));
    vi.stubGlobal("fetch", fetcher);
    const router = buildRouter(true);
    await router.push("/portal?tab=courses");
    const wrapper = mountCoursePanel(router);
    await flushPromises();
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(fetcher).toHaveBeenCalledWith("/api/v1/campus-services/courses/explore?q=" + encodeURIComponent("数据结构"), expect.anything());
    expect(wrapper.get('[data-testid="course-result-card"]').text()).toContain("CST2304");
    const panel = wrapper.get(".course-detail");
    for (const text of ["4.9 分", "张老师", "3 学分", "四平、嘉定", "2026-2027-1", "专业必修"]) {
      expect(panel.text()).toContain(text);
    }
    expect(panel.get("a").attributes("href")).toBe("https://f.yourtj.de/courses/123");
    await wrapper.findAll('[data-testid="course-result-card"]')[1]!.trigger("click");
    expect(panel.get("a").attributes("href")).toBe("https://f.yourtj.de/courses/124");
    expect(panel.text()).toContain("4.7 分");
    expect(panel.text()).not.toContain("问选课建议");
    await panel.get('a[href="/workbench"]').trigger("click");
    await vi.waitFor(() => expect(router.currentRoute.value.path).toBe("/workbench"));
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it("allows campus filtering without inventing times for catalog-only rows", async () => {
    vi.stubGlobal("fetch", async () => Response.json(source));
    const wrapper = mountCoursePanel();
    await flushPromises();
    const pk = wrapper.get('[data-testid="pk-sections-panel"]');
    expect(pk.findAll("article")).toHaveLength(2);
    expect(pk.findAll("button").map(b => b.text())).toEqual(["查看教学班"]);
    expect(pk.text()).toContain("周一 1-3 节");
    await pk.get("select").setValue("四平");
    expect(pk.findAll("article")).toHaveLength(1);
    expect(pk.text()).not.toContain("周一 1-3 节");
    await pk.get("select").setValue("嘉定");
    expect(pk.findAll("article")).toHaveLength(2);
  });

  it("loads the full code, keeps class filters separate and restores the filtered catalog position", async () => {
    const fetcher = vi.fn().mockResolvedValueOnce(Response.json(source)).mockResolvedValueOnce(Response.json({
      ...source,
      data: { query: "CST2304", courses: [], pk_sections: [
        { course_name: "CST2304", class_code: "CST230402", term: "2026-2027-1", teachers: ["王老师"],
          arrangements: ["周三 1-3 节", "周五 6-7 节"], campus: "嘉定校区" },
      ] },
    }));
    vi.stubGlobal("fetch", fetcher);
    const wrapper = mountCoursePanel();
    await flushPromises();
    expect(fetcher).toHaveBeenCalledTimes(1);
    const pk = wrapper.get('[data-testid="pk-sections-panel"]');
    await pk.get("select").setValue("四平");
    pk.get(".pt-scroll").element.scrollTop = 137;
    await wrapper.get('[data-testid="course-show-sections"]').trigger("click");
    await flushPromises();
    expect(fetcher).toHaveBeenLastCalledWith("/api/v1/campus-services/courses/explore?q=CST2304&sections=true", expect.anything());
    expect(pk.get("select").element.value).toBe("");
    await pk.get("select").setValue("嘉定");
    expect(pk.text()).toContain("周三 1-3 节 · 周五 6-7 节");
    expect(pk.text()).toContain("王老师");
    expect(pk.text()).toContain("CST230402");
    await pk.get('[aria-label="返回排课目录"]').trigger("click");
    expect(pk.get("select").element.value).toBe("四平");
    expect(pk.findAll("article")).toHaveLength(1);
    expect(pk.get(".pt-scroll").element.scrollTop).toBe(137);
    expect(wrapper.findAll('[data-testid="course-result-card"]')).toHaveLength(2);
    expect(fetcher).toHaveBeenCalledTimes(2);
  });

  it("recovers from a failed first load and supports manual search", async () => {
    const fetcher = vi.fn().mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce(Response.json(source))
      .mockResolvedValueOnce(Response.json({ ...source, data: { query: "高数", courses: [], pk_sections: [] } }));
    vi.stubGlobal("fetch", fetcher);
    const wrapper = mountCoursePanel();
    await flushPromises();
    await wrapper.get('[role="alert"] button').trigger("click");
    await flushPromises();
    expect(wrapper.findAll('[data-testid="course-result-card"]')).toHaveLength(2);
    await wrapper.get("input").setValue("高数");
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(wrapper.text()).toContain("未找到匹配的评课");
    expect(wrapper.find(".course-detail").exists()).toBe(false);
  });
});

describe("智能选课", () => {
  it("matches the same teacher, time and campus, checks public reviews and preserves the original catalog", async () => {
    const catalog = [
      { id: 1, code: "GEN100", title: "通识一", teacher: "甲", rating_avg: 4.9 },
      { id: 2, code: "GEN100", title: "通识一", teacher: "乙", rating_avg: 4.8 },
      { id: 3, code: "GEN200", title: "通识二", teacher: "丙", rating_avg: 4.7 },
      { id: 4, code: "GEN300", title: "通识三", teacher: "丁", rating_avg: 4.5 },
    ];
    const sections = [
      { course_name: "GEN100", teachers: ["甲 (123)"], campus: "嘉定", arrangements: ["周三 1-2 节", "周五 5-6 节"] },
      { course_name: "GEN100", teachers: ["甲 (123)"], campus: "四平", arrangements: ["周三 5-6 节"] },
      { course_name: "GEN100", teachers: ["乙 (456)"], campus: "嘉定", arrangements: ["周三 第5-6节"] },
      { course_name: "GEN200", teachers: ["丙"], campus: "嘉定", arrangements: ["周三 7-8 节"] },
    ];
    const calls: string[] = [];
    vi.stubGlobal("fetch", async (path: string) => {
      calls.push(decodeURIComponent(path));
      const url = new URL(path, "https://example.org");
      const query = url.searchParams.get("q");
      if (query === "数据结构") return Response.json(source);
      if (query === "通识") return Response.json({ ...source, data: {
        query, courses: catalog, pk_sections: [{ code: "GEN100", title: "通识一" }],
      } });
      if (query === "GEN300" || path.endsWith("/4/reviews")) throw new Error("offline");
      if (url.searchParams.get("sections")) return Response.json({ ...source, data: {
        query, courses: [], pk_sections: sections.filter(row => row.course_name === query),
      } });
      const reviews = path.endsWith("/3/reviews") ? ["期末有笔试"] : ["期末没有笔试。"];
      return Response.json({ ...source, data: { reviews } });
    });
    const wrapper = mountCoursePanel();
    await flushPromises();
    await wrapper.get("input").setValue("周三下午 嘉定 高分 通识 不要笔试");
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    const rows = wrapper.findAll('[data-testid="course-result-card"]');
    expect(rows.map(row => row.get("strong").text())).toEqual(["通识一", "通识三"]);
    expect(rows[0]?.text()).toContain("乙");
    expect(rows[0]?.text()).toContain("周三 第5-6节");
    expect(rows[1]?.text()).toContain("待确认");
    expect(wrapper.get(".course-detail").text()).toContain("期末没有笔试");
    expect(wrapper.get('[data-testid="pk-sections-panel"]').text()).toContain("通识一");
    expect(calls.filter(path => path.endsWith("q=GEN100&sections=true"))).toHaveLength(1);
    expect(calls.some(path => path.includes("不要笔试"))).toBe(false);
  });

  it("ranks the searched topic by community score and returns to plain keyword search", async () => {
    const fetcher = vi.fn(async () => Response.json({
      ...source, data: { ...source.data, courses: [...source.data.courses].reverse() },
    }));
    vi.stubGlobal("fetch", fetcher);
    const wrapper = mountCoursePanel();
    await flushPromises();
    await wrapper.get("input").setValue("推荐评分高的数据结构");
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(wrapper.get(".course-detail").text()).toContain("4.9 分");
    expect(fetcher).toHaveBeenLastCalledWith("/api/v1/campus-services/courses/explore?q=" + encodeURIComponent("数据结构"), expect.anything());
    await wrapper.get("input").setValue("高分子材料");
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(fetcher).toHaveBeenLastCalledWith("/api/v1/campus-services/courses/explore?q=" + encodeURIComponent("高分子材料"), expect.anything());
    expect(wrapper.get(".course-detail").text()).toContain("4.7 分");
  });
});
