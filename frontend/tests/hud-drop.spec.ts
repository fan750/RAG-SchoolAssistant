import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, expect, it, vi } from "vitest";

import { useAuthStore } from "../src/composables/useAuthStore";
import { parseStudentBoard } from "../src/api/studentBoard";
import HudNotchIsland, { HOVER_CLOSE_GRACE_MS } from "../src/components/hud/HudNotchIsland.vue";
import ContextInsight from "../src/components/ContextInsight.vue";

const parsed = parseStudentBoard({
  auth_state: { authenticated: true },
  canvas_todos: {
    status: "ok",
    items: [
      { id: "1", title: "实验报告", course_name: "操作系统", submitted: false },
      { id: "2", course_id: "101", title: "实验报告", course_name: "计算机网络 1234567", submitted: false },
      { id: "3", title: "数据分析", course_name: "统计学", submitted: true },
    ],
  },
});

if (!parsed.ok) throw new Error(parsed.reason);
const board = parsed.value;

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("expands on a drag over the strip and keeps all files local until an assignment is selected", async () => {
  vi.useFakeTimers();
  const fetch = vi.fn().mockResolvedValueOnce(Response.json({
    status: "ok", title: "实验报告", original: "提交报告", facts: [], submission_types: ["online_upload"],
  }));
  vi.stubGlobal("fetch", fetch);
  const wrapper = mount(HudNotchIsland, { props: { studentBoard: board } });
  const files = [new File(["paper"], "计算机网络_实验报告.pdf"), new File(["data"], "数据分析.zip")];
  await wrapper.get('[data-testid="hud-state1-pill"]').trigger("dragenter");
  expect(wrapper.emitted("hover-change")).toEqual([[true]]);
  const panel = wrapper.get('[data-testid="hud-state2-panel"]');
  await panel.trigger("drop", { dataTransfer: { files } });
  expect(wrapper.emitted("keyboard-focus")).toEqual([[true]]);
  await wrapper.trigger("mouseleave");
  await vi.advanceTimersByTimeAsync(HOVER_CLOSE_GRACE_MS);
  expect(panel.attributes("data-visible")).toBe("true");
  for (const file of files) expect(panel.text()).toContain(file.name);
  const targets = wrapper.findAll('[data-testid="hud-drop-assignment"]');
  expect(targets).toHaveLength(2);
  expect(targets[0]!.text()).toContain("计算机网络");
  expect(fetch).not.toHaveBeenCalled();

  await targets[0]!.trigger("click");
  const insight = wrapper.getComponent(ContextInsight);
  expect(insight.props("todo").id).toBe("2");
  await flushPromises();
  for (const file of files) expect(insight.text()).toContain(file.name);
  expect(fetch.mock.calls.map(([url]) => url)).toEqual(["/api/v1/insights/canvas/101/2"]);
  expect(wrapper.emitted("open-route")).toBeUndefined();

  for (const expanded of [false, true]) {
    window.dispatchEvent(new CustomEvent("tongji-hud:native-hover", { detail: { expanded } }));
    await flushPromises();
    expect(panel.attributes("data-visible")).toBe(String(expanded));
  }
  expect(wrapper.getComponent(ContextInsight).props("initialFiles")).toEqual(files);
  await insight.get('[aria-label="关闭详情"]').trigger("click");
  expect(panel.text()).toContain("计算机网络_实验报告.pdf");
  await panel.get('[aria-label="取消选择作业"]').trigger("click");
  expect(wrapper.emitted("keyboard-focus")?.at(-1)).toEqual([false]);
  expect(panel.text()).not.toContain("计算机网络_实验报告.pdf");
  wrapper.unmount();
});

it("can use a screenshot as an attachment and blocks delivery from demo assignments", async () => {
  const wrapper = mount(HudNotchIsland, { props: { studentBoard: { ...board, isDemoData: true } } });
  const screenshot = new File(["pic"], "实验.png", { type: "image/png" });
  const text = "明天下午两点在南楼 310 开会";
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  await wrapper.trigger("drop", { dataTransfer: { files: [], getData: () => text } });
  await flushPromises();
  const source = wrapper.get("textarea");
  expect(source.element.value).toBe(text);
  expect(wrapper.get<HTMLInputElement>('input[type="time"]').element.value).toBe("14:00");
  await source.trigger("drop", { dataTransfer: { files: [screenshot] } });
  await flushPromises();
  expect(fetch).not.toHaveBeenCalled();
  await wrapper.get('[data-testid="hud-attach-file"]').trigger("click");
  await wrapper.get('[data-testid="hud-drop-assignment"]').trigger("click");
  const insight = wrapper.getComponent(ContextInsight);
  expect(insight.props("initialFiles")).toEqual([screenshot]);
  expect(insight.props("allowDelivery")).toBe(false);
  wrapper.unmount();
});

it("refreshes Canvas only after an explicit confirmation returns a receipt", async () => {
  const fetch = vi.fn()
    .mockResolvedValueOnce(Response.json({
      status: "ok", title: "实验报告", original: "提交报告", facts: [], submission_types: ["online_upload"],
    }))
    .mockResolvedValueOnce(Response.json({
      course_id: 101, assignment_id: 2, title: "实验报告", attempt: 0, remaining: 2, group: false, ticket: "preview",
    }))
    .mockResolvedValueOnce(Response.json({ status: "submitted", attempt: 1, submitted_at: "10:30" }));
  vi.stubGlobal("fetch", fetch);
  const refresh = vi.fn();
  window.addEventListener("tongji-hud:refresh", refresh, { once: true });
  const wrapper = mount(HudNotchIsland, { props: { studentBoard: board } });
  const file = new File(["test"], "计算机网络.pdf");
  await wrapper.trigger("drop", { dataTransfer: { files: [file] } });
  await wrapper.get('[data-testid="hud-drop-assignment"]').trigger("click");
  await flushPromises();
  const delivery = wrapper.get('[data-testid="canvas-delivery"]');
  const button = (name: string) => delivery.findAll("button").find(item => item.text() === name)!;
  await button("核对提交内容").trigger("click");
  await vi.waitFor(() => expect(delivery.text()).toContain("提交到 Canvas"));
  expect(refresh).not.toHaveBeenCalled();
  expect(fetch.mock.calls[1]?.[0]).toBe("/api/v1/insights/canvas/101/2/preview");
  expect(JSON.parse(fetch.mock.calls[1]?.[1].body).files).toEqual([{ name: file.name, base64: "dGVzdA==" }]);
  await button("提交到 Canvas").trigger("click");
  await flushPromises();
  expect(fetch.mock.calls[2]?.[0]).toBe("/api/v1/insights/canvas/101/2/submit");
  expect(delivery.text()).toContain("Canvas 已确认");
  expect(refresh.mock.calls[0]?.[0].detail).toEqual({ source: "canvas" });
  expect(wrapper.emitted("keyboard-focus")?.at(-1)).toEqual([false]);
  await wrapper.get('[aria-label="关闭详情"]').trigger("click");
  expect(wrapper.text()).not.toContain(file.name);
  wrapper.unmount();
});

it("clears attachments when the signed-in user changes", async () => {
  const wrapper = mount(HudNotchIsland, { props: { studentBoard: board } });
  await wrapper.trigger("drop", { dataTransfer: { files: [new File(["report"], "private.pdf")] } });
  expect(wrapper.text()).toContain("private.pdf");
  useAuthStore().authVersion.value++;
  await flushPromises();
  expect(wrapper.text()).not.toContain("private.pdf");
  wrapper.unmount();
});

it("forgets a dropped file when the main window announces another login", async () => {
  const wrapper = mount(HudNotchIsland, { props: { studentBoard: board } });
  await wrapper.trigger("drop", { dataTransfer: { files: [new File(["x"], "personal.pdf")] } });
  expect(wrapper.text()).toContain("personal.pdf");
  window.dispatchEvent(new CustomEvent("tongji-hud:auth-succeeded"));
  await flushPromises();
  expect(wrapper.text()).not.toContain("personal.pdf");
  wrapper.unmount();
});
