import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";

import { parseAcademicsData } from "../src/api/campus";
import AcademicPanel from "../src/components/portal/AcademicPanel.vue";
import { useAuthStore } from "../src/composables/useAuthStore";

enableAutoUnmount(afterEach);
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  useAuthStore().resetForTests();
});

const exams = [
  { 课程名称: "计网", 考试时间: "2027-01-11 14:00-16:00", 考试地点: "广楼 101", 座位号: 18 },
  { 课程名称: "编译原理", 考试时间: "2027-01-11 9:00-11:00", 考场: "博楼 201" },
  { 课程名称: "工程实践", 考试时间: "随堂考试" },
  { 课程名称: "数值分析", 考试时间: "2026年12月29日（周二） 15:00" },
];
const program = { id: "plan-1", 名称: "软件工程", 年级: "2025" };

function service(data: unknown) {
  return Response.json({ status: "ok", fetched_at: "2026-12-01T08:00:00Z",
    official_portal_url: "https://1.tongji.edu.cn/workbench", data });
}

async function openPanel(
  examResponse = () => service({ items: exams }),
  credits: unknown = { gpa: "4.62", items: [{ 课程类别: "实践", 培养方案要求学分: "10", 已完成学分: "6" }] },
) {
  useAuthStore().authStatus.value = {
    appAuthenticated: true, user: null, cliInstalled: true,
    sites: { jw: "authenticated", card: "unknown", space: "unknown", canvas: "unknown" },
    checkedAt: "2026-12-01T08:00:00Z",
  };
  const reads = vi.fn(async (input: RequestInfo | URL) => {
    const path = String(input);
    if (path.endsWith("/jw/exams")) return examResponse();
    if (path.endsWith("/jw/schemes")) return service({ items: [program] });
    if (path.endsWith("/jw/schemes/plan-1")) {
      return service({ item: { ...program, 章节: [
        { 标题: "专业要求", 正文: "学分要求说明" },
        { 标题: "课程列表", 表格: [{ 列: ["名称"], 行: Array.from({ length: 61 }, (_, n) => ({ 名称: `项目 ${n + 1}` })) }] },
      ] } });
    }
    if (path.endsWith("/academics")) {
      return service({
        grades: Array.from({ length: 31 }, (_, n) => ({
          课程名称: `课程 ${n + 1}`, 学期: "2026 秋", 成绩: "优秀", 绩点: 4.7, 学分: 3,
        })),
        credits,
      });
    }
    throw new Error(path);
  });
  vi.stubGlobal("fetch", reads);
  const panel = mount(AcademicPanel);
  await flushPromises();
  return { panel, reads };
}

describe("考试与学业", () => {
  it("leaves all private resources untouched before sign-in", () => {
    const reads = vi.fn();
    vi.stubGlobal("fetch", reads);
    const panel = mount(AcademicPanel);
    expect(panel.get('[data-testid="curriculum-auth-gate"]').text()).toContain("连接同济统一认证");
    expect(reads).not.toHaveBeenCalled();
  });

  it("preserves mixed exam formats, orders same-day exams, and filters months and dates locally", async () => {
    vi.setSystemTime(new Date("2026-12-26T16:30:00Z"));
    const { panel, reads } = await openPanel();
    const rows = () => panel.findAll('[data-testid="exam-row"]').map(row => row.text());
    expect(rows()).toHaveLength(4);
    expect(rows()[0]).toContain("数值分析");
    expect(rows()[0]).toContain("周二");
    expect(rows()[3]).toContain("随堂考试");
    expect(panel.get('[aria-current="date"]').text()).toBe("27");
    await panel.get('[aria-label="下个考试月"]').trigger("click");
    expect(panel.find('[aria-current="date"]').exists()).toBe(false);
    expect(rows()).toHaveLength(2);
    expect(rows()[0]).toContain("编译原理");
    expect(rows()[1]).toContain("广楼 101");
    expect(rows()[1]).toContain("座位 18");
    await panel.get('[aria-label="查看 2027-01-11 考试"]').trigger("click");
    expect(rows()[0]).toContain("周一");
    await panel.findAll("button").find(btn => btn.text() === "全部考试")!.trigger("click");
    expect(rows()).toHaveLength(4);
    expect(reads).toHaveBeenCalledTimes(3);
  });

  it("keeps real score values out of the masked DOM, retains long transcripts, and reads credits", async () => {
    const { panel } = await openPanel(() => service({ items: [] }));
    expect(panel.find(".no-exams").exists()).toBe(true);
    expect(panel.text()).toContain("暂无考试安排");
    expect(panel.text()).toContain("课程 31");
    expect(panel.text()).not.toContain("4.62");
    expect(panel.text()).not.toContain("优秀");
    await panel.get('[data-testid="toggle-grade-privacy"]').trigger("click");
    expect(panel.get('[data-testid="gpa-value"]').text()).toBe("4.62");
    expect(panel.get('[data-testid="grade-score-cell"]').text()).toBe("优秀");
    await panel.findAll("button").find(btn => btn.text() === "学分进度")!.trigger("click");
    expect(panel.text()).toContain("6 / 10");
    const credit = parseAcademicsData({ grades: [], credits: [{ 课程类别: "通识", 已完成学分: "12", 培养方案要求学分: "16" }] });
    expect(credit?.creditMetrics).toEqual([{ label: "通识", value: "12 / 16" }]);
  });

  it("distinguishes missing credits from zero without inferring totals from individual records", async () => {
    const { panel } = await openPanel(undefined, [
      { 课程类别: "学位课 / 基础课", 培养方案要求学分: "4", 个人计划学分: "4", 已完成学分: "0" },
      { 课程类别: "学位课 / 专业课", 培养方案要求学分: "6", 个人计划学分: "8", 已完成学分: null },
    ]);
    const card = panel.get('[data-testid="academics-card"]');
    expect(card.text()).not.toContain("平均绩点");
    expect(card.text()).not.toContain("已获学分");
    await card.findAll("button").find(btn => btn.text() === "学分进度")!.trigger("click");
    expect(card.text()).toContain("0 / 4");
    expect(card.text()).toContain("— / 6");
  });

  it("opens all scheme rows without replacing the grade view and returns to the previous exam selection", async () => {
    vi.setSystemTime(new Date("2026-12-29T03:00:00Z"));
    const { panel, reads } = await openPanel();
    await panel.get('[aria-label="查看 2026-12-29 考试"]').trigger("click");
    expect(panel.get('button[aria-current="date"]').attributes("aria-pressed")).toBe("true");
    await panel.get('[data-testid="jw-scheme-btn"]').trigger("click");
    await flushPromises();
    expect(panel.get('[data-testid="jw-scheme-detail"]').text()).toContain("学分要求说明");
    expect(panel.text()).not.toContain("问助手");
    await panel.get("select").setValue("1");
    expect(panel.text()).toContain("项目 61");
    expect(panel.get('[data-testid="gpa-value"]').classes()).toContain("privacy-blur");
    await panel.get('[data-testid="jw-scheme-detail"] button').trigger("click");
    expect(panel.find('[data-testid="jw-scheme-detail"]').exists()).toBe(false);
    expect(panel.get('[data-testid="exam-row"]').text()).toContain("数值分析");
    expect(panel.findAll('[data-testid="exam-row"]')).toHaveLength(1);
    expect(reads).toHaveBeenCalledTimes(4);
  });

  it("distinguishes a failed query from no exams and only retries the clicked section", async () => {
    const { panel, reads } = await openPanel(() => Response.json({ status: "unavailable", notice: "考试服务暂不可用", data: null }));
    expect(panel.text()).toContain("考试服务暂不可用");
    expect(panel.text()).not.toContain("暂无考试安排");
    reads.mockClear();
    await panel.get('[aria-label="刷新考试安排"]').trigger("click");
    await flushPromises();
    expect(reads).toHaveBeenCalledTimes(1);
    expect(reads.mock.calls[0]?.[0]).toBe("/api/v1/campus-services/jw/exams");
  });
});
