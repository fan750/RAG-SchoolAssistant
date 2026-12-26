import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { StudentCanvasTodoItem } from "../src/api/studentBoard";
import ContextInsight from "../src/components/ContextInsight.vue";
import { useAuthStore } from "../src/composables/useAuthStore";

const url = "https://canvas.tongji.edu.cn/courses/50/assignments/82";
const todo: StudentCanvasTodoItem = {
  id: "82", courseId: "50", title: "实验报告", courseName: "计算机网络",
  dueAt: "2026-12-26T15:59:00Z", dueLabel: "今天 23:59", urgency: "critical",
  url, submitted: false,
};
const detail = {
  status: "ok",
  title: todo.title,
  source_url: url,
  due_at: "2026-12-28T11:30:00Z",
  original: "记录三次握手。仅限 PDF，最多五页。\n提交抓包截图。",
  facts: [
    { label: "格式限制", text: "仅限 PDF，最多五页。" },
    { label: "提交方式", text: "上传文件" },
  ],
};

enableAutoUnmount(afterEach);
afterEach(() => {
  vi.unstubAllGlobals();
  useAuthStore().resetForTests();
});

describe("contextual assignment and notice insights", () => {
  it("fetches the precise assignment when opened and keeps follow-ups local through a board refresh", async () => {
    const fetcher = vi.fn(async () => Response.json(detail));
    vi.stubGlobal("fetch", fetcher);
    const panel = mount(ContextInsight, { props: { todo } });
    expect(fetcher).not.toHaveBeenCalled();
    await panel.get("button").trigger("click");
    await flushPromises();
    expect(fetcher).toHaveBeenCalledWith("/api/v1/insights/canvas/50/82", expect.objectContaining({ method: "GET" }));
    expect(panel.text()).toContain("12月28日 19:30");
    expect(panel.text()).toContain("上传文件");
    expect(panel.get("details").text()).toContain("三次握手");
    expect(panel.get("a").attributes("href")).toBe(url);
    await panel.get("section button").trigger("click");
    const field = panel.get("input");
    await field.setValue("报告最多几页？");
    expect(panel.get('[role="status"]').text()).toContain("仅限 PDF，最多五页");
    await field.setValue("三次握手");
    expect(panel.get('[role="status"]').text()).toBe("记录三次握手。");
    await panel.setProps({ todo: { ...todo, submitted: true } });
    expect(panel.get<HTMLInputElement>("input").element.value).toBe("三次握手");
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it("sends a notice only on demand and shows eligibility without guessing the student's identity", async () => {
    const notice = { title: "补选", text: "限毕业班。需提交申请。", attachments: ["申请表.pdf"] };
    const fetcher = vi.fn(async (_url: string, _options: RequestInit) => Response.json({
      title: notice.title, status: "ok", source_url: null, original: notice.text,
      facts: [{ label: "适用对象", text: "限毕业班。" }],
    }));
    vi.stubGlobal("fetch", fetcher);
    const panel = mount(ContextInsight, {
      props: { notice },
      slots: { default: '<p class="notice-copy">公告内容</p>' },
    });
    expect(panel.get("button").text()).toBe("和我有关吗");
    expect(panel.find(".notice-copy").exists()).toBe(true);
    await panel.get("button").trigger("click");
    await flushPromises();
    expect(fetcher).toHaveBeenCalledWith("/api/v1/insights/notice", expect.objectContaining({
      method: "POST", body: JSON.stringify({ title: notice.title, text: notice.text, url: null }),
    }));
    expect(panel.find(".notice-copy").exists()).toBe(false);
    expect(panel.get("dl").text()).toContain("限毕业班");
    expect(panel.text()).toContain("申请表.pdf");
    expect(panel.find("a").exists()).toBe(false);
  });

  it("leaves an explicit route back to the assignment if its text is unavailable", async () => {
    const fetcher = vi.fn().mockResolvedValueOnce(Response.json({
      ...detail, status: "empty", original: "", notice: "未读到作业正文，请在 Canvas 核对要求和附件",
      facts: [{ label: "提交方式", text: "在线填写" }],
    }));
    vi.stubGlobal("fetch", fetcher);
    const panel = mount(ContextInsight, { props: { todo, expanded: true } });
    await flushPromises();
    expect(panel.text()).toContain("在线填写");
    expect(panel.text()).toContain("未读到作业正文");
    expect(panel.text()).not.toContain("追问原文");
    expect(panel.get("a").attributes("href")).toBe(url);
    await panel.get('[aria-label="关闭详情"]').trigger("click");
    expect(panel.emitted("close")).toHaveLength(1);
  });

  it("does not send an invented assignment request for an incomplete or demo row", async () => {
    const fetcher = vi.fn();
    vi.stubGlobal("fetch", fetcher);
    const row = { ...todo };
    delete row.courseId;
    const panel = mount(ContextInsight, { props: { todo: row, expanded: true } });
    expect(fetcher).not.toHaveBeenCalled();
    expect(panel.text()).toContain("还没读到作业要求");
    expect(panel.text()).toContain("12月26日 23:59");
    expect(panel.get("a").attributes("href")).toBe(url);
  });

  it("distinguishes a signed-out session from a source failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(new Response(null, { status: 401 })));
    const panel = mount(ContextInsight, { props: { todo, expanded: true } });
    await flushPromises();
    expect(panel.text()).toContain("登录同济");
    expect(panel.text()).not.toContain("重试");
    expect(panel.get("a").attributes("href")).toBe(url);
  });

  it("answers a format question from a sentence already used in the submission summary", async () => {
    const source = {
      ...detail,
      original: "请提交 PDF 报告。",
      facts: [{ label: "提交要求", text: "请提交 PDF 报告。" }],
    };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(Response.json(source)));
    const panel = mount(ContextInsight, { props: { todo, expanded: true } });
    await flushPromises();
    await panel.get("section div button[aria-expanded]").trigger("click");
    await panel.get("input").setValue("什么格式？");
    expect(panel.get('[role="status"]').text()).toBe(source.original);
    await panel.get("input").setValue("课程需要先修什么？");
    expect(panel.get('[role="status"]').text()).toBe("原文中未找到对应内容");
  });

  it("aborts stale reads and offers retry when the replacement request fails", async () => {
    const fetcher = vi.fn()
      .mockImplementationOnce(() => new Promise(() => {}))
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce(Response.json({ ...detail, title: "作业二", original: "新要求" }));
    vi.stubGlobal("fetch", fetcher);
    const panel = mount(ContextInsight, { props: { todo, expanded: true } });
    await panel.setProps({ todo: { ...todo, id: "83", title: "作业二" } });
    await flushPromises();
    expect(fetcher.mock.calls[0]?.[1].signal.aborted).toBe(true);
    const retry = panel.findAll("button").find(b => b.text() === "重试");
    expect(retry).toBeDefined();
    await retry?.trigger("click");
    await flushPromises();
    expect(panel.text()).toContain("新要求");
  });
});

it("only sends the matching excerpt to a configured model after an explicit click", async () => {
  const fetcher = vi.fn().mockResolvedValueOnce(Response.json({ ...detail, model_name: "campus-model" }))
    .mockResolvedValueOnce(Response.json({ answer: "五页以内。" }));
  vi.stubGlobal("fetch", fetcher);
  const panel = mount(ContextInsight, { props: { todo, expanded: true } });
  await flushPromises();
  await panel.get("button[aria-expanded]").trigger("click");
  await panel.get("input").setValue("格式");
  expect(fetcher).toHaveBeenCalledTimes(1);
  await panel.get('[data-testid="ask-source-model"]').trigger("click");
  await flushPromises();
  expect(JSON.parse(fetcher.mock.calls[1]?.[1].body)).toEqual({ question: "格式", excerpt: "仅限 PDF，最多五页。" });
  expect(panel.text()).toContain("五页以内。");
});
