import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { nextTick } from "vue";

import App from "../src/App.vue";
import { useAuthStore } from "../src/composables/useAuthStore";
import {
  MAGPIE_SIDE_DEFAULT,
  MAGPIE_SIDE_MAX,
  MAGPIE_SIDE_MIN,
  clampSidebarWidth,
  planNavSpring,
  sampleNavSpringAt,
  useMagpieNav,
} from "../src/composables/useMagpieNav";
import { buildRouter } from "../src/router";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Magpie Navigation Physics, Sidebar/Topbar Morph & Auth Store Resilience", () => {
  beforeEach(() => {
    window.localStorage.clear();
    useMagpieNav().resetForTests();
    useAuthStore().resetForTests();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    window.localStorage.clear();
    useMagpieNav().resetForTests();
    useAuthStore().resetForTests();
  });

  it.each([
    [null, "top"],
    ["auto", "top"],
    ["top", "top"],
    ["side", "side"],
  ] as const)("loads the saved layout %s without switching when the window resizes", async (saved, expected) => {
    vi.stubGlobal("innerWidth", 1440);
    if (saved) window.localStorage.setItem("tongji_hud.navLayout", saved);
    vi.resetModules();
    const { useMagpieNav: loadNav } = await import("../src/composables/useMagpieNav");
    const nav = loadNav();
    expect(nav.navLayout.value).toBe(expected);
    vi.stubGlobal("innerWidth", 960);
    nav.syncViewportWidth();
    expect(nav.navLayout.value).toBe(expected);
    expect(window.localStorage.getItem("tongji_hud.navLayout")).toBe(saved);
  });

  it("integrates SwiftUI-calibrated damped spring keyframes and supports mid-flight sampling", () => {
    const plan = planNavSpring({ y: 0, vy: 0, h: 30, vh: 0 }, 96, 30);
    expect(plan.samples.length).toBeGreaterThan(8);
    expect(plan.durationMs).toBeGreaterThan(150);

    const last = plan.samples[plan.samples.length - 1];
    expect(last?.y).toBe(96);
    expect(last?.vy).toBe(0);
    expect(last?.h).toBe(30);

    const mid = sampleNavSpringAt(plan, 1000, 1120);
    expect(mid.y).toBeGreaterThan(0);
    expect(mid.y).toBeLessThanOrEqual(105);

    expect(clampSidebarWidth(100)).toBe(MAGPIE_SIDE_MIN);
    expect(clampSidebarWidth(500, 1280)).toBe(MAGPIE_SIDE_MAX);
    expect(clampSidebarWidth(MAGPIE_SIDE_DEFAULT, 1280)).toBe(MAGPIE_SIDE_DEFAULT);
  });

  it.each(["top", "side"] as const)("shows the selected page without waiting for the previous page to leave in %s mode", async layout => {
    vi.stubGlobal("fetch", async () => jsonResponse({ app_authenticated: false, user: null, sites: {} }));
    useMagpieNav().setNavLayout(layout, false);
    const router = buildRouter(true);
    await router.push("/settings");
    const wrapper = mount(App, {
      global: { plugins: [router], stubs: { Teleport: true, Transition: false } },
    });
    for (const [path, panel] of [
      ["/portal", "portal-toolbox-view"],
      ["/stats", "study-stats"],
      ["/portal", "portal-toolbox-view"],
      ["/settings", "settings-view"],
    ] as const) {
      await router.push(path);
      await nextTick();
      expect(wrapper.get('nav[aria-label="主导航"] a[aria-current="page"]').attributes("href")).toBe(path);
      expect(wrapper.get('main[data-vt-name="page"]').find(`[data-testid="${panel}"]`).exists()).toBe(true);
    }
    wrapper.unmount();
  });

  it("toggles smoothly between sidebar and topbar layouts with view transitions and keyboard shortcut", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/api/v1/auth/tongji/status")) {
          return jsonResponse({
            app_authenticated: true,
            user: {
              user_id: "00000000-0000-4000-8000-000000000001",
              display_name: "同济统一认证用户",
              roles: ["user"],
            },
            cli_installed: true,
            cli_bundled: true,
            sites: { jw: "authenticated", canvas: "authenticated", card: "authenticated", space: "ok" },
            checked_at: "2026-12-26T00:00:00Z",
          });
        }
        return jsonResponse({ status: "ok", data: null });
      }),
    );

    const startViewTransitionSpy = vi.fn((cb: () => void | Promise<void>) => {
      void cb();
      return { finished: Promise.resolve(), skipTransition: vi.fn() };
    });
    Object.defineProperty(document, "startViewTransition", {
      configurable: true,
      value: startViewTransitionSpy,
    });

    const router = buildRouter(true);
    await router.push("/settings");
    await router.isReady();

    const wrapper = mount(App, {
      global: {
        plugins: [router],
        stubs: {
          Teleport: true,
          HudNotchIsland: { template: '<div data-testid="stub-edge-hud" />' },
        },
      },
    });
    await flushPromises();

    // Initially in topbar mode
    expect(wrapper.find('[data-testid="magpie-sidebar"]').exists()).toBe(false);
    expect(wrapper.find('[data-testid="magpie-topbar-nav"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="magpie-top-thumb"]').exists()).toBe(true);

    for (const tool of ["toggle-floating-hud", "open-command-palette", "toggle-hud-theme", "open-tongji-auth"]) {
      const button = wrapper.get(`[data-testid="${tool}"]`);
      expect(button.attributes("title")).toBeTruthy();
      expect(button.attributes("aria-label")).toBeTruthy();
      expect(button.find("svg").exists()).toBe(true);
    }
    expect(wrapper.get('[data-testid="open-tongji-auth"]').attributes("title")).toContain("同济统一认证用户");

    // Click sidebar toggle button -> morphs into sidebar mode with View Transition
    await wrapper.get('[data-testid="toggle-nav-layout"]').trigger("click");
    await flushPromises();

    expect(startViewTransitionSpy).toHaveBeenCalledTimes(1);
    expect(wrapper.find('[data-testid="magpie-sidebar"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="magpie-breadcrumb"]').text()).toContain("系统");
    expect(wrapper.find('[data-testid="magpie-breadcrumb"]').text()).toContain("设置");
    expect(wrapper.findAll("nav[aria-label='主导航'] a").map((a) => a.text())).toEqual([
      "今日与课表",
      "校园百宝箱",
      "统计",
      "设置",
    ]);
    expect(window.localStorage.getItem("tongji_hud.navLayout")).toBe("side");

    // Ctrl+Meta+S toggles cleanly back to topbar mode
    window.dispatchEvent(
      new KeyboardEvent("keydown", { key: "s", ctrlKey: true, metaKey: true, bubbles: true }),
    );
    await flushPromises();

    expect(wrapper.find('[data-testid="magpie-sidebar"]').exists()).toBe(false);
    expect(wrapper.find('[data-testid="magpie-topbar-nav"]').exists()).toBe(true);
    expect(window.localStorage.getItem("tongji_hud.navLayout")).toBe("top");

    wrapper.unmount();
    Reflect.deleteProperty(document, "startViewTransition");
  });

  it("keeps a named login action visible for signed-out visitors", async () => {
    vi.stubGlobal("fetch", async () => jsonResponse({ app_authenticated: false, user: null, sites: {} }));
    const router = buildRouter(true);
    await router.push("/settings");
    await router.isReady();
    const wrapper = mount(App, { global: { plugins: [router], stubs: { Teleport: true } } });
    await flushPromises();
    const button = wrapper.get('[data-testid="open-tongji-auth"]');
    expect(button.text()).toBe("登录同济");
    expect(button.attributes("aria-label")).toBe("登录同济");
    wrapper.unmount();
  });

  it("deduplicates concurrent probe refreshes and preserves authenticated site states on transient errors", async () => {
    let callCount = 0;
    let releaseFirst!: () => void;
    const gate = new Promise<void>((resolve) => {
      releaseFirst = resolve;
    });

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        callCount += 1;
        const url = String(input);
        if (callCount === 1) {
          await gate;
          return jsonResponse({
            app_authenticated: true,
            user: {
              user_id: "00000000-0000-4000-8000-000000000001",
              display_name: "同济统一认证用户",
              roles: ["user"],
            },
            cli_installed: true,
            cli_bundled: true,
            sites: { jw: "authenticated", canvas: "authenticated", card: "authenticated", space: "ok" },
            checked_at: "2026-12-26T00:00:00Z",
          });
        }
        if (url.includes("probe=false")) {
          // Transient unverified blip must NOT overwrite authenticated sites
          return jsonResponse({
            app_authenticated: true,
            user: {
              user_id: "00000000-0000-4000-8000-000000000001",
              display_name: "同济统一认证用户",
              roles: ["user"],
            },
            cli_installed: true,
            cli_bundled: true,
            sites: { jw: "unverified", canvas: "unavailable", card: "unverified", space: "unverified" },
            checked_at: "2026-12-26T00:01:00Z",
          });
        }
        return jsonResponse({ detail: "Internal error" }, 500);
      }),
    );

    const auth = useAuthStore();
    // Fire 3 concurrent probe=true calls -> must coalesce to 1 network request!
    const p1 = auth.refreshStatus(true);
    const p2 = auth.refreshStatus(true);
    const p3 = auth.refreshStatus(true);
    releaseFirst();
    const [r1, r2, r3] = await Promise.all([p1, p2, p3]);
    expect([r1, r2, r3]).toEqual([true, true, true]);
    expect(callCount).toBe(1);
    expect(auth.isAuthenticated.value).toBe(true);
    expect(auth.sites.value.jw).toBe("authenticated");
    expect(auth.sites.value.canvas).toBe("authenticated");

    // Transient unverified response preserves authenticated sites!
    await auth.refreshStatus(false);
    expect(auth.sites.value.jw).toBe("authenticated");
    expect(auth.sites.value.canvas).toBe("authenticated");

    // Transient HTTP 500 preserves authenticated status without clobbering user!
    const failedOk = await auth.refreshStatus(true);
    expect(failedOk).toBe(false);
    expect(auth.isAuthenticated.value).toBe(true);
    expect(auth.authError.value).toBeNull();
  });

  it("passes force=true on explicit probe and promotes sites from live student-board", async () => {
    const requestedUrls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        requestedUrls.push(String(input));
        return jsonResponse({
          app_authenticated: true,
          user: {
            user_id: "00000000-0000-4000-8000-000000000001",
            display_name: "同济统一认证用户",
            roles: ["user"],
          },
          cli_installed: true,
          cli_bundled: true,
          sites: { jw: "unverified", canvas: "unverified", card: "unverified", space: "unverified" },
          checked_at: "2026-12-26T00:00:00Z",
        });
      }),
    );

    const auth = useAuthStore();
    await auth.refreshStatus(true);
    expect(requestedUrls[0]).toContain("probe=true");
    expect(requestedUrls[0]).toContain("force=true");
    expect(auth.sites.value.jw).toBe("unverified");

    // Background board-sync completes and student-board reports live authenticated sites:
    auth.syncSitesFromBoard(
      { jw: "authenticated", canvas: "authenticated", card: "authenticated", space: "unverified" },
      true,
    );
    expect(auth.sites.value.jw).toBe("authenticated");
    expect(auth.sites.value.canvas).toBe("authenticated");
    expect(auth.sites.value.card).toBe("authenticated");
    expect(auth.sites.value.space).toBe("unverified");
  });
});
