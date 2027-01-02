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

describe("Canvas assignment requirements", () => {
  it("loads requirements on demand and preserves the original text through a board refresh", async () => {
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
    expect(panel.text()).toContain("未交");
    expect(panel.find('[data-testid="ai-checklist"]').exists()).toBe(false);
    const original = panel.get<HTMLDetailsElement>("details").element;
    original.open = true;
    await panel.setProps({ todo: { ...todo, submitted: true } });
    expect(panel.text()).toContain("已交");
    expect(panel.get("details").element).toBe(original);
    expect(original.open).toBe(true);
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it("only offers the checklist after loading the instruction, never calls a model on open", async () => {
    const fetcher = vi.fn(async () => Response.json({ ...detail, model_name: "campus-model" }));
    vi.stubGlobal("fetch", fetcher);
    const panel = mount(ContextInsight, { props: { todo: { ...todo, submissionKnown: false }, expanded: true } });
    await flushPromises();
    expect(panel.get("header").text()).toContain(todo.courseName);
    expect(panel.get("h3").text()).toBe(todo.title);
    expect(panel.get("dl").text()).toContain("提交待确认");
    expect(panel.get("dl").text()).toContain("仅限 PDF，最多五页");
    expect(panel.find("input").exists()).toBe(false);
    expect(panel.get('[data-testid="ai-checklist"]').text()).toBe("AI 提交清单");
    expect(panel.get('[data-testid="ai-checklist"]').attributes("title")).toContain("作业正文");
    expect(panel.text()).not.toContain("campus-model");
    await panel.get("summary").trigger("keydown", { key: "Escape" });
    expect(panel.emitted("close")).toHaveLength(1);
    expect(fetcher).toHaveBeenCalledTimes(1);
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
    expect(panel.find('[data-testid="ai-checklist"]').exists()).toBe(false);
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

  it("expands the original instructions when there are no separate submission details", async () => {
    vi.stubGlobal("fetch", async () => Response.json({ ...detail, facts: [] }));
    const panel = mount(ContextInsight, { props: { todo, expanded: true } });
    await flushPromises();
    expect(panel.get("details").attributes("open")).toBeDefined();
    expect(panel.get("details p").text()).toBe(detail.original);
    expect(panel.get("a").attributes("href")).toBe(url);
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

describe("作业提交清单", () => {
  const enabled = { ...detail, model_name: "configured" };
  const response = { status: "ok", items: [
    { text: "用 PDF 提交，最多五页", quote: "仅限 PDF，最多五页。" },
    { text: "附上抓包截图", quote: "提交抓包截图。" },
  ] };
  const toggle = '[data-testid="ai-checklist"]';

  it("sends only the current instructions, links the source, and keeps checks separate from submission", async () => {
    const fetcher = vi.fn().mockResolvedValueOnce(Response.json(enabled))
      .mockResolvedValueOnce(Response.json(response));
    vi.stubGlobal("fetch", fetcher);
    const panel = mount(ContextInsight, { props: { todo, expanded: true } });
    await flushPromises();
    await panel.get(toggle).trigger("click");
    await flushPromises();
    expect(fetcher.mock.calls[1]?.[0]).toBe("/api/v1/insights/checklist");
    expect(JSON.parse(fetcher.mock.calls[1]?.[1].body)).toEqual({ excerpt: detail.original });
    expect(panel.get("dl").text()).toContain("上传文件");
    expect(panel.get("dl").text()).not.toContain("格式限制");
    await panel.get('input[type="checkbox"]').setValue(true);
    expect(panel.get('[role="status"]').text()).toBe("1/2 已核对");
    expect(panel.get("dl").text()).toContain("未交");
    await panel.get('button[aria-label="核对原句 · 用 PDF 提交，最多五页"]').trigger("click");
    expect(panel.get("blockquote").text()).toBe(response.items[0]!.quote);
    await panel.get(toggle).trigger("click");
    expect(panel.get("dl").text()).toContain("格式限制");
    await panel.get(toggle).trigger("click");
    await panel.setProps({ todo: { ...todo, submitted: true } });
    expect(panel.get('[role="status"]').text()).toBe("1/2 已核对");
    expect(panel.get("dl").text()).toContain("已交");
    expect(fetcher).toHaveBeenCalledTimes(2);
  });

  it("ignores an old response after moving to another assignment", async () => {
    let send!: (response: Response) => void;
    const fetcher = vi.fn().mockResolvedValueOnce(Response.json(enabled))
      .mockReturnValueOnce(new Promise<Response>(resolve => { send = resolve; }))
      .mockResolvedValueOnce(Response.json({ ...enabled, original: "只交一张照片" }));
    vi.stubGlobal("fetch", fetcher);
    const panel = mount(ContextInsight, { props: { todo, expanded: true } });
    await flushPromises();
    await panel.get(toggle).trigger("click");
    expect(panel.get(toggle).attributes("disabled")).toBeDefined();
    await panel.setProps({ todo: { ...todo, id: "87" } });
    expect(fetcher.mock.calls[1]?.[1].signal.aborted).toBe(true);
    send(Response.json(response));
    await flushPromises();
    expect(panel.find('input[type=checkbox]').exists()).toBe(false);
    expect(panel.get("details p").text()).toBe("只交一张照片");
  });

  it.each(["unavailable", "empty"])("keeps source facts and original visible on %s", async status => {
    const fetcher = vi.fn().mockResolvedValueOnce(Response.json(enabled))
      .mockResolvedValueOnce(Response.json({ status, items: [] }));
    vi.stubGlobal("fetch", fetcher);
    const panel = mount(ContextInsight, { props: { todo, expanded: true } });
    await flushPromises();
    await panel.get(toggle).trigger("click");
    await flushPromises();
    expect(panel.get('[role="status"]').text()).toContain(status === "empty" ? "没有明确" : "生成失败");
    expect(panel.get("details p").text()).toBe(detail.original);
    expect(panel.get("dl").text()).toContain("格式限制");
    expect(panel.find("input").exists()).toBe(false);
  });

  it("does not send a partial excerpt if instructions exceed the limit", async () => {
    const fetcher = vi.fn().mockResolvedValueOnce(Response.json({ ...enabled, original: "甲".repeat(12001) }));
    vi.stubGlobal("fetch", fetcher);
    const panel = mount(ContextInsight, { props: { todo, expanded: true } });
    await flushPromises();
    await panel.get(toggle).trigger("click");
    expect(panel.text()).toContain("超过 12000 字");
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
});
