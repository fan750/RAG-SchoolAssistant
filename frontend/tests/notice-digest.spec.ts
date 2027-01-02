import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";

import NoticesPanel from "../src/components/portal/NoticesPanel.vue";
import { useAuthStore } from "../src/composables/useAuthStore";

const common = "限本校本科生。";
const deadline = "请于 6 月 2 日前提交申请表。";
const current = { id: "2", title: "申请延期", body: common + deadline, attachments: ["新表.pdf"] };
const old = { id: "1", title: "申请通知", body: common + "5 月 31 日截止。", attachments: ["旧表.pdf"] };
const notice = "/api/v1/insights/notice";
const api = "/api/v1/campus-services/jw/notices";

enableAutoUnmount(afterEach);
afterEach(() => {
  useAuthStore().resetForTests();
  vi.unstubAllGlobals();
});

async function openNotice(model: string | null = null, digest: string | null = null, previous = old) {
  useAuthStore().authStatus.value = {
    appAuthenticated: true, user: null, cliInstalled: true,
    sites: { jw: "authenticated", canvas: "unknown", card: "unknown", space: "unknown" },
    checkedAt: "2026-05-30T00:00:00Z",
  };
  const calls = vi.fn(async (path: string, init: RequestInit) => {
    if (path === api) return Response.json({ status: "ok", data: [current, previous] });
    if (path === api + "/2") return Response.json({ status: "ok", data: current });
    if (path === api + "/1") return Response.json({ status: "ok", data: previous });
    if (path === notice) return Response.json({
      status: "ok", model_name: model, title: current.title, original: current.body,
      facts: [{ label: "截止时间", text: deadline }, { label: "所需材料", text: deadline }],
    });
    if (path === notice + "/digest" && init.method === "POST") return Response.json({
      facts: digest ? [{ label: "适用对象", text: digest }] : [],
    });
    return Response.json({ status: "empty" });
  });
  vi.stubGlobal("fetch", calls);
  const panel = mount(NoticesPanel, { global: { stubs: { CampusSidebar: true } } });
  await flushPromises();
  await panel.get('[data-id="2"]').trigger("click");
  await flushPromises();
  const reader = panel.get('[data-testid="jw-notice-detail"]');
  const section = reader.get('[aria-label="公告速读"]');
  return { reader, section, calls };
}

describe("教务公告速读与对比", () => {
  it("keeps overlapping local quotes together and sends only this body on AI click", async () => {
    const { reader, section, calls } = await openNotice("configured", common);
    expect(calls.mock.calls.some(([path]) => path.startsWith(notice))).toBe(false);
    await section.get("button").trigger("click");
    await flushPromises();
    expect(section.get("dt").text()).toBe("截止时间、所需材料");
    expect(section.findAll("dd").map(item => item.text())).toEqual([deadline]);
    expect(calls.mock.calls.some(([path]) => path.endsWith("/digest"))).toBe(false);
    await section.get("button").trigger("click");
    await flushPromises();
    expect(calls).toHaveBeenCalledWith(notice + "/digest", expect.objectContaining({
      body: JSON.stringify({ excerpt: current.body }),
    }));
    expect(section.get("dd").text()).toBe(common);
    expect(reader.get(".reader-body").text()).toBe(current.body);
    await section.get("button").trigger("click");
    expect(section.get("dd").text()).toBe(deadline);
  });

  it("keeps the original and local findings when AI cannot select valid sentences", async () => {
    const { reader, section } = await openNotice("configured");
    await section.get("button").trigger("click");
    await flushPromises();
    await section.get("button").trigger("click");
    await flushPromises();
    expect(section.get('[role="status"]').text()).toContain("核对原文");
    expect(section.get("dd").text()).toBe(deadline);
    expect(reader.get(".reader-body").text()).toBe(current.body);
  });

  it("compares selected sources offline, skipping unchanged sentences", async () => {
    const { section, calls } = await openNotice();
    await section.get("button").trigger("click");
    await flushPromises();
    expect(section.text()).not.toContain("AI");
    await section.get("select").setValue(old.id);
    await flushPromises();
    const changes = section.get(".notice-changes").text();
    expect(changes).toContain(old.title);
    expect(changes).toContain("5 月 31 日截止。");
    expect(changes).toContain(current.title);
    expect(changes).toContain(deadline);
    expect(changes).toContain("旧表.pdf");
    expect(changes).toContain("新表.pdf");
    expect(changes).not.toContain(common);
    expect(calls.mock.calls.some(([path]) => path.endsWith("/digest"))).toBe(false);
    await section.get("select").setValue("");
    expect(section.find(".notice-changes").exists()).toBe(false);
  });

  it("ignores identical content across notices with different titles", async () => {
    const { section } = await openNotice(null, null, { ...current, id: old.id, title: old.title });
    await section.get("select").setValue(old.id);
    await flushPromises();
    expect(section.get(".notice-changes").text()).toContain("未发现差异");
    expect(section.get(".notice-changes").text()).not.toContain(common);
  });

  it("does not treat a missing original as an all-new notice", async () => {
    const { section, reader } = await openNotice(null, null, { ...old, body: "" });
    await section.get("select").setValue(old.id);
    await flushPromises();
    expect(section.text()).toContain("未能读取旧公告正文");
    expect(section.find(".notice-changes").exists()).toBe(false);
    expect(reader.get(".reader-body").text()).toBe(current.body);
  });
});
