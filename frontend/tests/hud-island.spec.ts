import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import HudNotchIsland, {
  type HudSnapshotData,
  parseHudSnapshot,
} from "../src/components/hud/HudNotchIsland.vue";
import HudVitalRing, {
  type VitalRingLevel,
} from "../src/components/hud/HudVitalRing.vue";
import { useAuthStore } from "../src/composables/useAuthStore";
import { useCommandPalette } from "../src/composables/useCommandPalette";
import { buildRouter } from "../src/router";
import HudOverlayView from "../src/views/HudOverlayView.vue";

function buildRawSnapshotPayload(authenticated = false): Record<string, unknown> {
  return {
    generated_at: "2026-06-08T06:00:00Z",
    host_label: "同济校园 HUD · 本机服务",
    app_authenticated: authenticated,
    user: authenticated
      ? {
          user_id: "00000000-0000-4000-8000-000000000001",
          display_name: "四平路同学",
          roles: ["user"],
        }
      : null,
    tongji_iam: {
      cli_installed: true,
      sites: {
        jw: authenticated ? "authenticated" : "login_required",
        canvas: authenticated ? "authenticated" : "login_required",
        space: "ok",
        card: authenticated ? "authenticated" : "unknown",
      },
      checked_at: "2026-06-08T06:00:00Z",
      status_label: authenticated ? "已连接同济统一认证" : "需统一身份认证",
    },
    semester_week: {
      semester: "2025-2026学年第二学期",
      week: 15,
      label: "第15周",
      date: "2026-06-08",
    },
    vital_rings: [
      {
        id: "jw_schedule",
        label: "今日教务课表",
        short_label: "教务",
        level: authenticated ? "ok" : "idle",
        percent: authenticated ? 65 : null,
        figure: authenticated ? "2节" : "未认证",
        detail: authenticated ? "下一节 14:00 · 衷和楼" : "登录后同步个人课表",
        subdetail: "1.tongji.edu.cn",
        official_url: "https://1.tongji.edu.cn",
      },
      {
        id: "canvas_homework",
        label: "Canvas 作业截止",
        short_label: "作业",
        level: authenticated ? "warning" : "idle",
        percent: authenticated ? 80 : null,
        figure: authenticated ? "1项" : "待登录",
        detail: authenticated ? "软件工程实验 · 今晚 23:59" : "登录后查看近期截止",
        subdetail: "canvas.tongji.edu.cn",
        official_url: "https://canvas.tongji.edu.cn",
      },
      {
        id: "library_space",
        label: "图书馆与空间",
        short_label: "空间",
        level: "ok",
        percent: 72,
        figure: "72%",
        detail: "四平/嘉定主馆开放中",
        subdetail: "lib.tongji.edu.cn",
        official_url: "https://www.lib.tongji.edu.cn",
      },
      {
        id: "campus_card",
        label: "校园一卡通",
        short_label: "一卡通",
        level: authenticated ? "ok" : "idle",
        percent: authenticated ? 84 : null,
        figure: authenticated ? "¥86.4" : "未认证",
        detail: authenticated ? "余额充足 · 正常" : "登录后查看实时余额",
        subdetail: "card.tongji.edu.cn",
        official_url: "https://card.tongji.edu.cn",
      },
      {
        id: "shuttle_notices",
        label: "班车与校内公告",
        short_label: "公告",
        level: "warning",
        percent: 45,
        figure: "1待核",
        detail: "BR-09 待核实 · 1条变更审核中",
        subdetail: "tongji.edu.cn",
        official_url: "https://www.tongji.edu.cn/notice/lecture-friday",
      },
    ],
    active_alerts: [
      {
        id: "alert-br09-lecture",
        kind: "pending_change",
        severity: "warning",
        badge: "BR-09 待核实",
        title: "周五学术讲座地点变更待核实",
        summary: "该公告地点字段正在核实中，暂不展示旧地点或待确认新地点，请以官方原文为准。",
        command_preview: "tongji notices inspect --entry lecture-friday --br09",
        primary_action_label: "✓ 核对原文",
        primary_action_route: "/portal",
        secondary_action_label: "查看官方源",
        official_url: "https://www.tongji.edu.cn/notice/lecture-friday",
        created_at: "2026-06-08T05:50:00Z",
      },
    ],
    pulse_items: [
      {
        id: "pulse-lecture",
        category: "notice",
        title: "周五学术讲座时间已确认",
        subtitle: "14:00 开始 · 地点待官方核实",
        status_badge: "BR-09 待核实",
        level: "warning",
        ask_prompt: "同济大学周五学术讲座几点举行？",
        official_url: "https://www.tongji.edu.cn/notice/lecture-friday",
      },
    ],
  };
}

function buildParsedSnapshot(authenticated = false): HudSnapshotData {
  const parsed = parseHudSnapshot(buildRawSnapshotPayload(authenticated));
  if (!parsed.ok) {
    throw new Error(`Expected valid snapshot fixture: ${parsed.reason}`);
  }
  return parsed.value;
}

function buildIdleSnapshot(): HudSnapshotData {
  const base = buildParsedSnapshot(false);
  return {
    ...base,
    vitalRings: base.vitalRings.map((ring) => ({
      ...ring,
      level: "idle" as const,
      percent: null,
      figure: "待机",
    })),
    activeAlerts: [],
  };
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function installWebkitStub(postMessage: ReturnType<typeof vi.fn>): void {
  Object.defineProperty(window, "webkit", {
    value: {
      messageHandlers: {
        tongjiHud: {
          postMessage,
        },
      },
    },
    configurable: true,
    writable: true,
  });
}

function clearWebkitStub(): void {
  Reflect.deleteProperty(window, "webkit");
}

describe("parseHudSnapshot boundary parser", () => {
  it("parses valid authenticated and unauthenticated snapshots", () => {
    const unauth = parseHudSnapshot(buildRawSnapshotPayload(false));
    expect(unauth.ok).toBe(true);
    if (unauth.ok) {
      expect(unauth.value.appAuthenticated).toBe(false);
      expect(unauth.value.user).toBeNull();
      expect(unauth.value.semesterWeek.week).toBe(15);
      expect(unauth.value.vitalRings).toHaveLength(5);
      expect(unauth.value.activeAlerts[0]?.badge).toBe("BR-09 待核实");
    }

    const auth = parseHudSnapshot(buildRawSnapshotPayload(true));
    expect(auth.ok).toBe(true);
    if (auth.ok) {
      expect(auth.value.appAuthenticated).toBe(true);
      expect(auth.value.user?.displayName).toBe("四平路同学");
      expect(auth.value.vitalRings[3]?.figure).toBe("¥86.4");
    }
  });

  it("rejects malformed snapshot payloads cleanly", () => {
    expect(parseHudSnapshot(null).ok).toBe(false);
    expect(parseHudSnapshot("bad").ok).toBe(false);
    expect(parseHudSnapshot({ app_authenticated: "true" }).ok).toBe(false);
    expect(
      parseHudSnapshot({
        ...buildRawSnapshotPayload(false),
        vital_rings: "not-an-array",
      }).ok,
    ).toBe(false);
    expect(
      parseHudSnapshot({
        ...buildRawSnapshotPayload(false),
        vital_rings: [
          {
            id: "jw_schedule",
            label: "课表",
            short_label: "教务",
            level: "bogus",
            percent: 50,
            figure: "2节",
          },
        ],
      }).ok,
    ).toBe(false);
  });
});

describe("HudVitalRing circular SVG meter", () => {
  const levelExpectations: readonly {
    readonly level: VitalRingLevel;
    readonly colorToken: string;
    readonly figure: string;
  }[] = [
    { level: "ok", colorToken: "#3ddc84", figure: "¥86.4" },
    { level: "warning", colorToken: "#ffd23f", figure: "1待核" },
    { level: "critical", colorToken: "#ff453a", figure: "逾期" },
    { level: "idle", colorToken: "#9a9aa0", figure: "未认证" },
  ] as const;

  it.each(levelExpectations)(
    "renders $level level arc color and tabular figure",
    ({ level, colorToken, figure }) => {
      const wrapper = mount(HudVitalRing, {
        props: {
          label: "校园状态",
          shortLabel: "状态",
          figure,
          percent: level === "idle" ? null : 72,
          level,
          size: "md",
          detail: "实时状态说明",
        },
      });

      const root = wrapper.get('[data-testid="hud-vital-ring"]');
      expect(root.attributes("data-level")).toBe(level);

      const arc = wrapper.get('[data-testid="hud-vital-ring-arc"]');
      expect(arc.attributes("stroke")).toContain(colorToken);

      const figureEl = wrapper.get('[data-testid="hud-vital-ring-figure"]');
      expect(figureEl.text()).toBe(figure);
      expect(figureEl.classes()).toContain("hud-tabular");
    },
  );

  it("supports sm/md/lg diameters and emits peek, leave, and select", async () => {
    const wrapper = mount(HudVitalRing, {
      props: {
        label: "校园一卡通",
        shortLabel: "卡",
        figure: "¥86.4",
        percent: 84,
        level: "ok",
        size: "lg",
        active: true,
        detail: "余额充足",
      },
    });

    const svg = wrapper.get("svg");
    expect(svg.attributes("width")).toBe("54");
    expect(svg.attributes("height")).toBe("54");

    const btn = wrapper.get('[data-testid="hud-vital-ring"]');
    await btn.trigger("mouseenter");
    expect(wrapper.emitted("peek")?.[0]?.[0]).toEqual({
      label: "校园一卡通",
      shortLabel: "卡",
      figure: "¥86.4",
      detail: "余额充足",
      level: "ok",
      percent: 84,
    });

    await btn.trigger("click");
    expect(wrapper.emitted("select")).toHaveLength(1);

    await btn.trigger("mouseleave");
    expect(wrapper.emitted("leave")).toHaveLength(1);
  });
});

describe("HudNotchIsland Notch Mode & Simple Screen-Edge Ring Dock", () => {
  it("renders Notch resting strip, expands on hover/click with IAM header, 5 rows, BR-09 #3ddc84 card, and emits resize-native & open-quick-ask", async () => {
    const snapshot = buildParsedSnapshot(false);
    const wrapper = mount(HudNotchIsland, {
      props: {
        snapshot,
        mode: "notch",
        theme: "dark",
      },
    });

    expect(wrapper.get('[data-testid="hud-notch-island-root"]').attributes("data-glow-state")).toBe(
      "breathing",
    );
    expect(wrapper.get('[data-testid="hud-notch-left-wing"]').text()).toContain("同济 HUD · 第15周");
    expect(wrapper.get('[data-testid="hud-notch-right-wing"]').text()).toContain("BR-09 待核实");
    expect(wrapper.get('[data-testid="hud-island-housing"]').attributes("d")).toContain("Q ");
    expect(wrapper.find('[data-testid="hud-notch-panel"]').exists()).toBe(false);

    // Initial compact resize emission
    const resizeEvents = wrapper.emitted("resize-native");
    expect(resizeEvents?.[0]).toEqual([380, 44, "notch"]);

    // Click compact trigger to expand into 470px HoverPanel
    await wrapper.get('[data-testid="hud-notch-trigger"]').trigger("click");
    expect(wrapper.find('[data-testid="hud-notch-panel"]').exists()).toBe(true);

    const updatedResizes = wrapper.emitted("resize-native");
    expect(updatedResizes?.[updatedResizes.length - 1]).toEqual([490, 474, "notch"]);

    // 1. Tongji IAM Account Header
    expect(wrapper.get('[data-testid="hud-iam-title"]').text()).toBe("同济统一身份认证 · 未连接");
    expect(wrapper.find('[data-testid="hud-site-dot-jw"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="hud-site-dot-canvas"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="hud-site-dot-space"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="hud-site-dot-card"]').exists()).toBe(true);

    await wrapper.get('[data-testid="hud-header-auth-btn"]').trigger("click");
    expect(wrapper.emitted("open-auth")).toHaveLength(1);

    // 2. 5 Campus Progress & Countdown Rows
    const rows = wrapper.findAll('[data-testid="hud-campus-row"]');
    expect(rows).toHaveLength(5);
    expect(rows[4]?.text()).toContain("BR-09 待核实");

    // 3. Inline BR-09 Action Card with #3ddc84 primary CTA
    const alertCard = wrapper.get('[data-testid="hud-alert-card"]');
    expect(alertCard.attributes("data-alert-kind")).toBe("pending_change");
    expect(wrapper.get('[data-testid="hud-alert-command"]').text()).toContain(
      "tongji notices inspect",
    );

    const primaryBtn = wrapper.get('[data-testid="hud-alert-primary"]');
    expect(primaryBtn.text()).toContain("✓ 核对原文");
    expect(primaryBtn.classes()).toContain("bg-[#3ddc84]");
    await primaryBtn.trigger("click");
    expect(wrapper.emitted("open-route")?.[0]).toEqual(["/portal"]);

    // 4. Inline Mini Quick-Ask Bar
    const input = wrapper.get('[data-testid="hud-quick-ask-input"]');
    await input.trigger("focus");
    expect(wrapper.emitted("keyboard-focus")?.[0]).toEqual([true]);

    await input.setValue("同济大学周五学术讲座几点？");
    await wrapper.get('[data-testid="hud-quick-ask-form"]').trigger("submit");
    expect(wrapper.emitted("open-quick-ask")?.[0]).toEqual([
      "同济大学周五学术讲座几点？",
      "来自同济悬浮 HUD 快捷提问",
    ]);
    expect(wrapper.emitted("keyboard-focus")?.slice(-1)[0]).toEqual([false]);
  });

  it("keeps calm idle grey rim when all 5 vital rings are idle", () => {
    const wrapper = mount(HudNotchIsland, {
      props: {
        snapshot: buildIdleSnapshot(),
        mode: "notch",
      },
    });
    expect(wrapper.get('[data-testid="hud-notch-island-root"]').attributes("data-glow-state")).toBe(
      "idle",
    );
    expect(wrapper.find('[data-testid="hud-island-glow-aura"]').exists()).toBe(false);
  });

  it("switches to edge-left Simple Ring Dock with 5 vertical rings, hover 1-line peek, and 22px detached detail card", async () => {
    const snapshot = buildParsedSnapshot(true);
    const wrapper = mount(HudNotchIsland, {
      props: {
        snapshot,
        mode: "notch",
      },
    });

    // Expand and switch to edge-left via footer button
    await wrapper.get('[data-testid="hud-notch-trigger"]').trigger("click");
    await wrapper.get('[data-testid="hud-mode-switch"]').trigger("click");

    expect(wrapper.emitted("change-mode")?.[0]).toEqual(["edge-left"]);
    expect(wrapper.get('[data-testid="hud-edge-dock-surface"]').attributes("data-edge-side")).toBe(
      "edge-left",
    );

    const edgeRings = wrapper.findAll('[data-testid="hud-vital-ring"]');
    expect(edgeRings).toHaveLength(5);
    const cardRing = edgeRings[3];
    expect(cardRing).toBeDefined();
    if (cardRing === undefined) {
      throw new Error("Expected 4th vital ring in edge dock");
    }

    // Hover a ring -> shows 1-line peek bubble beside hovered ring
    await cardRing.trigger("mouseenter");
    const peek = wrapper.get('[data-testid="hud-edge-peek"]');
    expect(peek.text()).toContain("校园一卡通");
    expect(peek.text()).toContain("¥86.4");

    // Click the ring -> opens detached 22px-radius detail card
    await cardRing.trigger("click");
    const detailCard = wrapper.get('[data-testid="hud-edge-detail-card"]');
    expect(detailCard.classes()).toContain("rounded-[22px]");
    expect(detailCard.text()).toContain("校园一卡通");
    expect(wrapper.find('[data-testid="hud-edge-peek"]').exists()).toBe(false);

    const lastResize = wrapper.emitted("resize-native")?.slice(-1)[0];
    expect(lastResize).toEqual([460, 440, "edge-left"]);
  });
});

describe("HudOverlayView standalone /hud integration", () => {
  beforeEach(() => {
    useAuthStore().resetForTests();
    useCommandPalette().resetForTests();
    clearWebkitStub();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    clearWebkitStub();
  });

  it("fetches /api/v1/hud/snapshot cleanly and forwards native bridge messages to stubbed window.webkit.messageHandlers.tongjiHud", async () => {
    const postMessage = vi.fn();
    installWebkitStub(postMessage);

    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(jsonResponse(buildRawSnapshotPayload(true)));

    const wrapper = mount(HudOverlayView, {
      props: {
        pollIntervalMs: 0,
      },
    });
    await flushPromises();

    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(fetchSpy.mock.calls[0]?.[0]).toBe("/api/v1/hud/snapshot");
    expect(wrapper.get('[data-testid="hud-overlay-view"]').attributes("data-snapshot-live")).toBe(
      "true",
    );
    expect(wrapper.get('[data-testid="hud-overlay-view"]').classes()).toContain("bg-transparent");

    // Initial compact resize forwarded to WebKit
    expect(postMessage).toHaveBeenCalledWith({
      action: "resize",
      width: 380,
      height: 44,
      mode: "notch",
    });

    // Expand -> expanded resize forwarded
    await wrapper.get('[data-testid="hud-notch-trigger"]').trigger("click");
    expect(postMessage).toHaveBeenCalledWith({
      action: "resize",
      width: 490,
      height: 474,
      mode: "notch",
    });

    // Authenticated display name appears
    expect(wrapper.get('[data-testid="hud-iam-title"]').text()).toBe("四平路同学");

    // Focus input -> setKeyboardFocus(true) forwarded
    const input = wrapper.get('[data-testid="hud-quick-ask-input"]');
    await input.trigger("focus");
    expect(postMessage).toHaveBeenCalledWith({
      action: "setKeyboardFocus",
      enabled: true,
    });

    // Open route -> openRoute forwarded
    await wrapper.get('[data-testid="hud-footer-stats"]').trigger("click");
    expect(postMessage).toHaveBeenCalledWith({
      action: "openRoute",
      path: "/stats",
    });

    // Open auth -> openTongjiAuth forwarded
    await wrapper.get('[data-testid="hud-footer-auth"]').trigger("click");
    expect(postMessage).toHaveBeenCalledWith({
      action: "openTongjiAuth",
    });

    // Secondary official link -> openExternal forwarded
    await wrapper.get('[data-testid="hud-alert-secondary"]').trigger("click");
    expect(postMessage).toHaveBeenCalledWith({
      action: "openExternal",
      url: "https://www.tongji.edu.cn/notice/lecture-friday",
    });

    wrapper.unmount();
  });

  it("falls back gracefully when offline and uses vue-router, useAuthStore, and useCommandPalette in browser mode", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("Network offline"));

    const router = buildRouter(true);
    router.addRoute({
      path: "/workbench",
      name: "workbench",
      component: { template: "<div />" },
    });
    await router.push("/portal");
    await router.isReady();

    const wrapper = mount(HudOverlayView, {
      props: {
        pollIntervalMs: 0,
      },
      global: {
        plugins: [router],
      },
    });
    await flushPromises();

    // Never throws, shows fallback idle snapshot
    expect(wrapper.get('[data-testid="hud-overlay-view"]').attributes("data-snapshot-live")).toBe(
      "false",
    );
    expect(wrapper.get('[data-testid="hud-notch-left-wing"]').text()).toContain("离线待机");

    await wrapper.get('[data-testid="hud-notch-trigger"]').trigger("click");

    // Browser auth modal opens cleanly
    await wrapper.get('[data-testid="hud-header-auth-btn"]').trigger("click");
    expect(useAuthStore().authModalOpen.value).toBe(true);

    // Browser quick-ask opens CommandPalette drawer cleanly
    const input = wrapper.get('[data-testid="hud-quick-ask-input"]');
    await input.setValue("图书馆几点关门？");
    await wrapper.get('[data-testid="hud-quick-ask-form"]').trigger("submit");
    expect(useCommandPalette().isQuickAskOpen.value).toBe(true);
    expect(useCommandPalette().quickAskDraft.value).toBe("图书馆几点关门？");

    // Browser route navigation calls router.push
    const pushSpy = vi.spyOn(router, "push");
    await wrapper.get('[data-testid="hud-footer-workbench"]').trigger("click");
    expect(pushSpy).toHaveBeenCalledWith("/workbench");

    wrapper.unmount();
  });

  it("polls /api/v1/hud/snapshot every 30s and clears interval on unmount", async () => {
    vi.useFakeTimers();
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async () => jsonResponse(buildRawSnapshotPayload(false)));

    const wrapper = mount(HudOverlayView);
    await flushPromises();
    expect(fetchSpy).toHaveBeenCalledTimes(1);

    await vi.advanceTimersByTimeAsync(30_000);
    await flushPromises();
    expect(fetchSpy).toHaveBeenCalledTimes(2);

    wrapper.unmount();
    await vi.advanceTimersByTimeAsync(60_000);
    expect(fetchSpy).toHaveBeenCalledTimes(2);
  });
});
