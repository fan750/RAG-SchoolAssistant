import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import ContextInsight from "../src/components/ContextInsight.vue";
import type { StudentCanvasTodoItem } from "../src/api/studentBoard";

enableAutoUnmount(afterEach);
afterEach(() => { vi.unstubAllGlobals(); });

const todo: StudentCanvasTodoItem = { id: "52", courseId: "301", title: "报告", courseName: "操作系统",
  dueLabel: "今天", dueAt: null, urgency: "critical", url: "https://canvas.tongji.edu.cn", submitted: false };
const source = { status: "ok", title: todo.title, original: "在此填写结果。", facts: [],
  submission_types: ["online_text_entry", "online_url"] };
const review = { course_id: 301, assignment_id: 52, title: "报告", attempt: 1, remaining: 1,
  group: true, ticket: "first" };
const panel = '[data-testid="canvas-delivery"]';
async function setup(enabled=true) {
  const fetcher = vi.fn().mockResolvedValueOnce(Response.json(source));
  vi.stubGlobal("fetch",fetcher);
  const ui = mount(ContextInsight,{ props: { todo, expanded: true, allowDelivery: enabled } });
  await flushPromises();
  return {ui,fetcher};
}

describe("Canvas 交件", () => {
  it("keeps delivery out of the demo even with a real detail response", async () => {
    const { ui } = await setup(false);
    expect(ui.find(panel).exists()).toBe(false);
  });
  it("never resends a submission when checking an ambiguous receipt", async () => {
    const {ui,fetcher} = await setup();
    fetcher.mockResolvedValueOnce(Response.json(review))
      .mockRejectedValueOnce(new Error("lost"))
      .mockResolvedValueOnce(Response.json({ status: "submitted", attempt: 2, submitted_at: "2026-12-24T22:41:00+08:00" }));
    const click = async () => {
      await ui.get(panel+" .action").trigger("click");
      await flushPromises();
    };
    await click();
    await ui.get("textarea").setValue("正确结果");
    await click();
    expect(ui.text()).toContain("代表小组提交");
    expect(ui.text()).toContain("剩 1 次机会");
    expect(fetcher).toHaveBeenCalledTimes(2);
    expect(JSON.parse(fetcher.mock.calls[1]?.[1].body)).toEqual({ text: "正确结果" });
    await click();
    expect(ui.text()).toContain("核对提交记录");
    expect(ui.text()).not.toContain("Canvas 已确认");
    await ui.get(panel+" button").trigger("click");
    await flushPromises();
    expect(fetcher.mock.calls.slice(1).map(([url])=>url.split("/").pop())).toEqual(["preview","submit","receipt"]);
    expect(JSON.parse(fetcher.mock.calls[2]?.[1].body)).toEqual({ticket:review.ticket});
    expect(ui.text()).toContain("Canvas 已确认");
    expect(ui.emitted("submitted")).toHaveLength(1);
  });
  it("keeps local files and text out of a remote site", async () => {
    vi.stubGlobal("location", new URL("https://example.org/"));
    const { ui } = await setup();
    expect(ui.find(panel).exists()).toBe(false);
  });

  it("allows a fresh preview after rejection before a click", async () => {
    const { ui, fetcher } = await setup();
    fetcher.mockResolvedValueOnce(Response.json(review))
      .mockResolvedValueOnce(Response.json({ detail: "预览已失效" }, { status: 409 }));
    await ui.get(panel+" button").trigger("click");
    await ui.get("textarea").setValue("保留实验内容");
    await ui.get(panel+" .action").trigger("click");
    await flushPromises();
    await ui.get(panel+" .action").trigger("click");
    await flushPromises();
    expect(ui.text()).toContain("预览已失效");
    expect(ui.get("textarea").element.value).toBe("保留实验内容");
    expect(ui.text()).toContain("核对提交内容");
  });

  it("discards a stale preview when changing assignments", async () => {
    const {ui,fetcher} = await setup();
    fetcher.mockResolvedValueOnce(Response.json(review))
      .mockResolvedValueOnce(Response.json({}))
      .mockResolvedValueOnce(Response.json(source));
    await ui.get(panel+" button").trigger("click");
    await ui.get("textarea").setValue("实验内容");
    await ui.get(panel+" .action").trigger("click");
    await flushPromises();
    expect(ui.text()).toContain("重新提交到 Canvas");
    await ui.setProps({todo:{...todo,id:"53"}});
    await flushPromises();
    expect(fetcher.mock.calls.map(([url])=>url)).toContain("/api/v1/insights/canvas/301/52/discard");
    expect(ui.text()).not.toContain("实验内容");
    expect(ui.text()).not.toContain("重新提交到 Canvas");
  });
});
