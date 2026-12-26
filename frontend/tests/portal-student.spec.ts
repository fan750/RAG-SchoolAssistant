import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useAuthStore } from "../src/composables/useAuthStore";
import { buildRouter } from "../src/router";
import PortalView from "../src/views/PortalView.vue";

const title = "期末实践报名";
const body = "请于 12 月 31 日前提交申请。";
const url = "https://1.tongji.edu.cn/myAnnouncement";
const board = {
  card_balance: { status: "ok", balance_text: "¥ 82.75" },
  dorm_balance: { status: "ok", electricity_text: "电 42 度", water_text: "水 7 吨" },
  yourtj_hot: { status: "ok", items: [{ title: "冬季书市", url: "https://f.yourtj.de/d/8" }] },
};

async function openPortal() {
  const auth = useAuthStore();
  const router = buildRouter(true);
  await router.push("/portal");
  await router.isReady();
  auth.authStatus.value = {
    appAuthenticated: true, user: null, cliInstalled: true,
    sites: { jw: "authenticated", canvas: "authenticated", card: "authenticated", space: "unknown" },
    checkedAt: "2026-12-25T00:00:00Z",
  };
  const calls = vi.fn(async (input: RequestInfo | URL, _options?: RequestInit) => {
    const path = String(input);
    if (path.includes("/hud/student-board")) return Response.json(board);
    if (path.includes("/public/entries")) return Response.json([]);
    if (path.includes("/insights/notice")) {
      return Response.json({ status: "ok", title, original: body, facts: [{ label: "截止时间", text: body }] });
    }
    const item = { id: "one", title, url };
    return Response.json({
      status: "ok", fetched_at: auth.authStatus.value?.checkedAt, official_portal_url: url,
      data: path.endsWith("/one") ? { item: { ...item, body, attachments: ["申请表.pdf"] } } : { items: [item] },
    });
  });
  vi.stubGlobal("fetch", calls);
  const wrapper = mount(PortalView, { global: { plugins: [router] } });
  await flushPromises();
  return { wrapper, router, calls };
}

afterEach(() => {
  useAuthStore().resetForTests();
  vi.unstubAllGlobals();
});

describe("百宝箱", () => {
  it("uses the opened announcement body and preserves the original when returning from the summary", async () => {
    const { wrapper, router, calls } = await openPortal();
    await wrapper.get('[data-testid="jw-notice-row"] button').trigger("click");
    await flushPromises();
    expect(wrapper.get('[data-testid="jw-notice-detail"]').text()).toContain("申请表.pdf");
    await wrapper.get('[data-testid="insight-toggle"]').trigger("click");
    await flushPromises();
    const summary = calls.mock.calls.find(([path]) => String(path).endsWith("/insights/notice"));
    expect(JSON.parse(String(summary?.[1]?.body))).toEqual({ title, text: body, url });
    expect(router.currentRoute.value.path).toBe("/portal");
    expect(wrapper.get('[data-testid="context-insight"]').text()).toContain("截止时间");
    await wrapper.get('[data-testid="insight-toggle"]').trigger("click");
    expect(wrapper.get('[data-testid="jw-notice-detail"]').text()).toContain(body);
    wrapper.unmount();
  });

  it("keeps the community and balances in view, refreshing only the requested source", async () => {
    const { wrapper, router, calls } = await openPortal();
    expect(wrapper.get('[data-testid="portal-balances"]').text()).toContain("水 7 吨");
    expect(wrapper.get('[data-testid="portal-community"]').text()).toContain("冬季书市");
    await wrapper.get('button[aria-label="刷新一卡通"]').trigger("click");
    await flushPromises();
    expect(calls.mock.calls.some(([path]) => String(path).includes("student-board?refresh=card"))).toBe(true);
    await wrapper.get('[data-testid="portal-community"] button').trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.query.tab).toBe("guides");
    expect(wrapper.text()).toContain("社区经验 · YourTJ");
    router.back();
    await flushPromises();
    expect(wrapper.get('[data-testid="portal-community"]').text()).toContain("冬季书市");
    wrapper.unmount();
  });
});
