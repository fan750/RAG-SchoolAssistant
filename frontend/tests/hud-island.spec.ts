import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import HudNotchIsland, {
  HOVER_CLOSE_GRACE_MS,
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
  it("parses valid authenticated, unauthenticated, and info-level snapshots", () => {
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

    const infoPayload = {
      ...buildRawSnapshotPayload(true),
      vital_rings: [
        {
          id: "shuttle_notices",
          label: "班车动态",
          short_label: "班车",
          level: "info",
          percent: 60,
          figure: "15m",
          detail: "下一班四平→嘉定",
          subdetail: "tongji.edu.cn",
          official_url: "https://www.tongji.edu.cn",
        },
      ],
    };
    const infoParsed = parseHudSnapshot(infoPayload);
    expect(infoParsed.ok).toBe(true);
    if (infoParsed.ok) {
      expect(infoParsed.value.vitalRings[0]?.level).toBe("info");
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
    { level: "info", colorToken: "#82aaff", figure: "15m" },
    { level: "idle", colorToken: "#9a9aa0", figure: "未认证" },
  ] as const;

  it.each(levelExpectations)(
    "renders $level level round-capped arc color and tabular figure",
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
      expect(arc.attributes("stroke-linecap")).toBe("round");

      const figureEl = wrapper.get('[data-testid="hud-vital-ring-figure"]');
      expect(figureEl.text()).toBe(figure);
      expect(figureEl.classes()).toContain("hud-tabular");
    },
  );

  it("keeps small rings (<= 34px) free of cramped inner text and places label neatly below", () => {
    const wrapper = mount(HudVitalRing, {
      props: {
        label: "校园一卡通",
        shortLabel: "一卡通",
        figure: "¥86.4",
        percent: 84,
        level: "ok",
        size: "sm",
        detail: "余额充足",
      },
    });

    const root = wrapper.get('[data-testid="hud-vital-ring"]');
    expect(root.attributes("data-compact")).toBe("true");
    expect(Number(root.attributes("data-diameter"))).toBeLessThanOrEqual(34);

    const visual = wrapper.get('[data-testid="hud-vital-ring-visual"]');
    expect(visual.find('[data-testid="hud-vital-ring-short-label"]').exists()).toBe(false);
    expect(visual.find('[data-testid="hud-vital-ring-center-dot"]').exists()).toBe(true);

    const shortLabelBelow = wrapper.get('[data-testid="hud-vital-ring-short-label"]');
    expect(shortLabelBelow.text()).toBe("一卡通");
  });

  it("supports icon slot inside compact rings and emits peek, leave, and select on lg rings", async () => {
    const compactWithIcon = mount(HudVitalRing, {
      props: {
        label: "今日教务课表",
        shortLabel: "教务",
        figure: "2节",
        percent: 65,
        level: "ok",
        size: "sm",
      },
      slots: {
        icon: '<span data-testid="custom-ring-icon">★</span>',
      },
    });

    const visual = compactWithIcon.get('[data-testid="hud-vital-ring-visual"]');
    expect(visual.find('[data-testid="custom-ring-icon"]').exists()).toBe(true);
    expect(visual.find('[data-testid="hud-vital-ring-short-label"]').exists()).toBe(false);
    expect(compactWithIcon.get('[data-testid="hud-vital-ring-short-label"]').text()).toBe("教务");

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

describe("HudNotchIsland Sleek Resting Pill, 180ms Hover Grace, 420px HoverPanel & Mode Toggle", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("renders sleek 260x32 pure-black resting notch pill with subtle 1px rim, breathing dot, teaching week / next-class text, and mini vital arcs", () => {
    const authWrapper = mount(HudNotchIsland, {
      props: {
        snapshot: buildParsedSnapshot(true),
        mode: "notch",
        pillShape: "notch",
        theme: "dark",
      },
    });

    const pill = authWrapper.get('[data-testid="hud-notch-trigger"]');
    expect(pill.classes()).toContain("w-[260px]");
    expect(pill.classes()).toContain("h-[32px]");
    expect(pill.classes()).toContain("bg-[#000000]");
    expect(pill.classes()).toContain("rounded-b-[14px]");
    expect(pill.classes()).toContain("border-[rgba(255,255,255,0.12)]");
    expect(authWrapper.find('[data-testid="hud-island-glow-aura"]').exists()).toBe(false);
    expect(authWrapper.find('[data-testid="hud-notch-panel"]').exists()).toBe(false);

    expect(authWrapper.get('[data-testid="hud-resting-dot"]').classes()).toContain(
      "hud-status-dot-pulse",
    );
    expect(authWrapper.get('[data-testid="hud-notch-left-wing"]').text()).toBe(
      "第15周 · 14:00 衷和楼",
    );
    expect(authWrapper.findAll('[data-testid="hud-mini-vital-arc"]')).toHaveLength(5);

    // Initial tightened compact frame (280x38)
    expect(authWrapper.emitted("resize-native")?.[0]).toEqual([280, 38, "notch"]);

    // Island pill mode uses rounded-full
    const islandWrapper = mount(HudNotchIsland, {
      props: {
        snapshot: buildParsedSnapshot(false),
        mode: "notch",
        pillShape: "island",
      },
    });
    const islandPill = islandWrapper.get('[data-testid="hud-notch-trigger"]');
    expect(islandPill.classes()).toContain("rounded-full");
    expect(islandWrapper.get('[data-testid="hud-notch-left-wing"]').text()).toBe(
      "第15周 · 同济 HUD",
    );
  });

  it("applies 180ms hoverCloseTimer grace so moving from resting pill into HoverPanel never flickers or collapses prematurely", async () => {
    vi.useFakeTimers();
    const wrapper = mount(HudNotchIsland, {
      props: {
        snapshot: buildParsedSnapshot(true),
        mode: "notch",
      },
    });

    expect(HOVER_CLOSE_GRACE_MS).toBe(180);

    // Hover resting pill -> expands immediately and emits hover-change(true) + 448x520 resize
    await wrapper.get('[data-testid="hud-notch-trigger"]').trigger("mouseenter");
    expect(wrapper.find('[data-testid="hud-notch-panel"]').exists()).toBe(true);
    expect(wrapper.emitted("hover-change")?.slice(-1)[0]).toEqual([true]);
    expect(wrapper.emitted("resize-native")?.slice(-1)[0]).toEqual([448, 520, "notch"]);

    // Pointer leaves pill -> starts 180ms grace timer; still open at 100ms
    await wrapper.get('[data-testid="hud-notch-trigger"]').trigger("mouseleave");
    await vi.advanceTimersByTimeAsync(100);
    expect(wrapper.find('[data-testid="hud-notch-panel"]').exists()).toBe(true);

    // Pointer enters HoverPanel bridge within 180ms -> clears timer, stays open indefinitely
    await wrapper.get('[data-testid="hud-hover-bridge"]').trigger("mouseenter");
    await vi.advanceTimersByTimeAsync(400);
    expect(wrapper.find('[data-testid="hud-notch-panel"]').exists()).toBe(true);

    // Pointer truly leaves HoverPanel -> stays open at 179ms, collapses cleanly at 180ms
    await wrapper.get('[data-testid="hud-hover-bridge"]').trigger("mouseleave");
    await vi.advanceTimersByTimeAsync(179);
    expect(wrapper.find('[data-testid="hud-notch-panel"]').exists()).toBe(true);

    await vi.advanceTimersByTimeAsync(1);
    expect(wrapper.find('[data-testid="hud-notch-panel"]').exists()).toBe(false);
    expect(wrapper.emitted("hover-change")?.slice(-1)[0]).toEqual([false]);
    expect(wrapper.emitted("resize-native")?.slice(-1)[0]).toEqual([280, 38, "notch"]);

    wrapper.unmount();
  });

  it("expands 420px HoverPanel on click with 5 vital rings strip, .hud-settings-card alert/schedule rows, and compact 4-button action bar", async () => {
    const wrapper = mount(HudNotchIsland, {
      props: {
        snapshot: buildParsedSnapshot(false),
        mode: "notch",
        theme: "dark",
      },
    });

    await wrapper.get('[data-testid="hud-notch-trigger"]').trigger("click");
    const panel = wrapper.get('[data-testid="hud-notch-panel"]');
    expect(panel.classes()).toContain("w-[420px]");
    expect(panel.classes()).toContain("rounded-[16px]");

    // IAM identity header + 4 site dots
    expect(wrapper.get('[data-testid="hud-iam-title"]').text()).toBe("同济统一身份认证 · 未连接");
    expect(wrapper.find('[data-testid="hud-site-dot-jw"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="hud-site-dot-canvas"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="hud-site-dot-space"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="hud-site-dot-card"]').exists()).toBe(true);

    // Top 5 Vital Rings Strip (all <= 34px compact rings)
    const ringStrip = wrapper.get('[data-testid="hud-vital-rings-strip"]');
    expect(ringStrip.classes()).toContain("hud-settings-card");
    const stripRings = ringStrip.findAll('[data-testid="hud-vital-ring"]');
    expect(stripRings).toHaveLength(5);
    expect(stripRings[0]?.attributes("data-diameter")).toBe("32");

    // Middle .hud-settings-card BR-09 Alert Card with #3ddc84 primary CTA
    const alertCard = wrapper.get('[data-testid="hud-alert-card"]');
    expect(alertCard.classes()).toContain("hud-settings-card");
    expect(alertCard.attributes("data-alert-kind")).toBe("pending_change");
    expect(wrapper.get('[data-testid="hud-alert-command"]').text()).toContain(
      "tongji notices inspect",
    );

    const primaryBtn = wrapper.get('[data-testid="hud-alert-primary"]');
    expect(primaryBtn.text()).toContain("✓ 核对原文");
    expect(primaryBtn.classes()).toContain("bg-[#3ddc84]");
    await primaryBtn.trigger("click");
    expect(wrapper.emitted("open-route")?.[0]).toEqual(["/portal"]);

    // Middle .hud-settings-card 5 schedule/status rows
    const rowsContainer = wrapper.get('[data-testid="hud-campus-rows"]');
    expect(rowsContainer.classes()).toContain("hud-settings-card");
    const rows = wrapper.findAll('[data-testid="hud-campus-row"]');
    expect(rows).toHaveLength(5);
    expect(rows[4]?.text()).toContain("BR-09 待核实");

    // Inline Quick-Ask Bar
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

    // Compact 4-button Bottom Action Bar: 打开工作台, 快速提问, 同济认证, 统计
    expect(wrapper.get('[data-testid="hud-footer-workbench"]').text()).toContain("打开工作台");
    expect(wrapper.get('[data-testid="hud-footer-quick-ask"]').text()).toContain("快速提问");
    expect(wrapper.get('[data-testid="hud-footer-auth"]').text()).toContain("同济认证");
    expect(wrapper.get('[data-testid="hud-footer-stats"]').text()).toContain("统计");

    await wrapper.get('[data-testid="hud-footer-workbench"]').trigger("click");
    expect(wrapper.emitted("open-route")?.slice(-1)[0]).toEqual(["/workbench"]);

    await wrapper.get('[data-testid="hud-footer-quick-ask"]').trigger("click");
    expect(wrapper.emitted("open-quick-ask")?.slice(-1)[0]).toEqual([
      "",
      "来自同济悬浮 HUD 快捷提问",
    ]);

    await wrapper.get('[data-testid="hud-footer-auth"]').trigger("click");
    expect(wrapper.emitted("open-auth")).toHaveLength(1);

    await wrapper.get('[data-testid="hud-footer-stats"]').trigger("click");
    expect(wrapper.emitted("open-route")?.slice(-1)[0]).toEqual(["/stats"]);

    // Escape collapses cleanly
    await wrapper.get('[data-testid="hud-notch-island-root"]').trigger("keydown.escape");
    expect(wrapper.find('[data-testid="hud-notch-panel"]').exists()).toBe(false);
  });

  it("keeps calm idle state without dot pulse when all 5 vital rings are idle", () => {
    const wrapper = mount(HudNotchIsland, {
      props: {
        snapshot: buildIdleSnapshot(),
        mode: "notch",
      },
    });
    expect(wrapper.get('[data-testid="hud-notch-island-root"]').attributes("data-glow-state")).toBe(
      "idle",
    );
    expect(wrapper.get('[data-testid="hud-resting-dot"]').classes()).not.toContain(
      "hud-status-dot-pulse",
    );
  });

  it("toggles between notch/island pill shapes and edge-left/edge-right Simple Screen-Edge Ring Dock", async () => {
    const wrapper = mount(HudNotchIsland, {
      props: {
        snapshot: buildParsedSnapshot(true),
        mode: "notch",
        pillShape: "notch",
      },
    });

    // Expand and toggle pill shape notch -> island
    await wrapper.get('[data-testid="hud-notch-trigger"]').trigger("click");
    await wrapper.get('[data-testid="hud-pill-shape-switch"]').trigger("click");
    expect(wrapper.emitted("change-pill-shape")?.[0]).toEqual(["island"]);
    expect(wrapper.get('[data-testid="hud-notch-trigger"]').classes()).toContain("rounded-full");

    // Switch to edge-left ring dock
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

    // Hover ring -> 1-line peek bubble
    await cardRing.trigger("mouseenter");
    const peek = wrapper.get('[data-testid="hud-edge-peek"]');
    expect(peek.text()).toContain("校园一卡通");
    expect(peek.text()).toContain("¥86.4");

    // Click ring -> detached 22px-radius detail card
    await cardRing.trigger("click");
    const detailCard = wrapper.get('[data-testid="hud-edge-detail-card"]');
    expect(detailCard.classes()).toContain("rounded-[22px]");
    expect(detailCard.text()).toContain("校园一卡通");
    expect(wrapper.find('[data-testid="hud-edge-peek"]').exists()).toBe(false);
    expect(wrapper.emitted("resize-native")?.slice(-1)[0]).toEqual([460, 440, "edge-left"]);

    // Flip side -> edge-right, then switch back to notch
    await wrapper.get('[data-testid="hud-edge-flip-side"]').trigger("click");
    expect(wrapper.emitted("change-mode")?.slice(-1)[0]).toEqual(["edge-right"]);
    await wrapper.get('[data-testid="hud-edge-to-notch"]').trigger("click");
    expect(wrapper.emitted("change-mode")?.slice(-1)[0]).toEqual(["notch"]);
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

  it("fetches /api/v1/hud/snapshot and forwards resize (280x38 -> 448x520), hudHoverChanged, and actions to WebKit bridge", async () => {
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

    // Initial tightened compact resize forwarded to WebKit
    expect(postMessage).toHaveBeenCalledWith({
      action: "resize",
      width: 280,
      height: 38,
      mode: "notch",
    });

    // Expand -> both hudHoverChanged(true) and expanded resize(448x520) forwarded
    await wrapper.get('[data-testid="hud-notch-trigger"]').trigger("click");
    expect(postMessage).toHaveBeenCalledWith({
      action: "hudHoverChanged",
      expanded: true,
    });
    expect(postMessage).toHaveBeenCalledWith({
      action: "resize",
      width: 448,
      height: 520,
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

    // Quick-ask action button -> openQuickAsk forwarded
    await wrapper.get('[data-testid="hud-footer-quick-ask"]').trigger("click");
    expect(postMessage).toHaveBeenCalledWith({
      action: "openQuickAsk",
      question: "",
      contextLabel: "来自同济悬浮 HUD 快捷提问",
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

    // Custom native mode-change event switches surface mode cleanly
    window.dispatchEvent(
      new CustomEvent("tongji-hud:mode-change", { detail: { mode: "edge-left" } }),
    );
    await flushPromises();
    expect(wrapper.find('[data-testid="hud-edge-dock-surface"]').exists()).toBe(true);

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
