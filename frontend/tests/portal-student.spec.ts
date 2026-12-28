import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useAuthStore } from "../src/composables/useAuthStore";
import { buildRouter } from "../src/router";
import PortalView from "../src/views/PortalView.vue";

const title = "期末实践报名";
const body = "请于 12 月 31 日前提交申请。";
const url = "https://1.tongji.edu.cn/myAnnouncement";
const attachmentUrl = "https://1.tongji.edu.cn/files/application.pdf";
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
  const calls = vi.fn(async (input: RequestInfo | URL) => {
    const path = String(input);
    if (path.includes("/hud/student-board")) return Response.json(board);
    if (path.includes("/public/entries")) return Response.json([]);
    const item = { id: "one", title, url };
    return Response.json({
      status: "ok", fetched_at: auth.authStatus.value?.checkedAt, official_portal_url: url,
      data: path.endsWith("/one") ? { item: {
        id: item.id, title, body, attachments: ["申请表.pdf", "填表说明.docx"],
        links: [{ title: "申请表.pdf", url: attachmentUrl }],
      } } : { items: [item] },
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
  it("shows the original notice, its source and available attachment links directly", async () => {
    const { wrapper, router, calls } = await openPortal();
    await wrapper.get('[data-testid="jw-notice-row"] button').trigger("click");
    await flushPromises();
    const reader = wrapper.get('[data-testid="jw-notice-detail"]');
    expect(reader.text()).toContain(body);
    expect(reader.get(`a[href="${url}"]`).text()).toContain("原文");
    expect(reader.get(`a[href="${attachmentUrl}"]`).text()).toContain("申请表.pdf");
    expect(reader.text().match(/申请表\.pdf/g)).toHaveLength(1);
    expect(reader.text()).toContain("填表说明.docx");
    expect(reader.find('[data-testid="insight-toggle"]').exists()).toBe(false);
    expect(calls.mock.calls.some(([path]) => String(path).includes("/insights/"))).toBe(false);
    expect(router.currentRoute.value.path).toBe("/portal");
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
    expect(router.currentRoute.value.query.tab).toBe("courses");
    expect(wrapper.text()).toContain("社区经验 · YourTJ");
    router.back();
    await flushPromises();
    expect(wrapper.get('[data-testid="portal-community"]').text()).toContain("冬季书市");
    wrapper.unmount();
  });
});
