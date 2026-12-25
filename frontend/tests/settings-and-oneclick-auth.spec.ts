import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "../src/App.vue";
import { fetchTongjiAuthStatus, loginWithTongjiIam } from "../src/api/auth";
import { isRecord } from "../src/api/guards";
import { useStudentPrefs } from "../src/api/studentBoard";
import TongjiAuthModal from "../src/components/TongjiAuthModal.vue";
import { useAuthStore } from "../src/composables/useAuthStore";
import { useCommandPalette } from "../src/composables/useCommandPalette";
import { useHudTheme } from "../src/composables/useHudTheme";
import { buildRouter } from "../src/router";
import SettingsView from "../src/views/SettingsView.vue";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeAuthPayload(authenticated: boolean, displayName = "同济统一认证用户") {
  return {
    app_authenticated: authenticated,
    user: authenticated
      ? {
          user_id: "00000000-0000-4000-8000-000000000021",
          display_name: displayName,
          roles: ["user", "organizer"],
        }
      : null,
    cli_installed: true,
    sites: {
      jw: authenticated ? "authenticated" : "login_required",
      canvas: authenticated ? "authenticated" : "login_required",
      card: authenticated ? "authenticated" : "unknown",
      space: authenticated ? "ok" : "unknown",
    },
    checked_at: "2026-04-12T08:00:00Z",
  };
}

function makeStudentBoardPayload(dorm: {
  readonly roomLabel: string;
  readonly electricityText: string;
  readonly waterText: string;
  readonly notice: string | null;
}) {
  return {
    generated_at: "2026-04-12T08:00:00Z",
    is_demo_data: false,
    auth_state: {
      authenticated: true,
      tongji_connected: true,
      user_name: "嘉定同学",
      sites: { jw: "authenticated", canvas: "authenticated", card: "ok", space: "ok" },
    },
    current_or_next_class: {
      state: "upcoming",
      course_name: "操作系统",
      status_label: "下节课",
      time_range: "14:00-15:35",
      room: "济事楼 417",
      section_label: "第 5-6 节",
      campus: "嘉定校区",
      progress_percent: 0,
    },
    week_timetable: {
      semester_label: "2025-2026学年第二学期",
      week_number: 8,
      week_mode: "this",
      today_weekday: 3,
      courses: [],
    },
    canvas_todos: {
      status: "ok",
      total_pending: 2,
      overdue_count: 0,
      official_url: "https://canvas.tongji.edu.cn/",
      items: [],
    },
    card_balance: {
      status: "ok",
      balance_text: "¥ 92.40",
      subtitle: "校园一卡通",
      official_url: "https://yikatong.tongji.edu.cn/",
    },
    dorm_balance: {
      status: "ok",
      electricity_text: dorm.electricityText,
      water_text: dorm.waterText,
      room_label: dorm.roomLabel,
      notice: dorm.notice,
    },
    yourtj_hot: {
      status: "ok",
      official_url: "https://f.yourtj.de/?sort=hot",
      items: [],
    },
  };
}

function installWebkitStub(postMessage: ReturnType<typeof vi.fn>): void {
  Reflect.set(window, "webkit", {
    messageHandlers: {
      tongjiHud: {
        postMessage,
      },
    },
  });
}

function resetAllStores(): void {
  Reflect.deleteProperty(window, "__TONGJI_HUD_DESKTOP__");
  Reflect.deleteProperty(window, "webkit");
  useAuthStore().resetForTests();
  useHudTheme().resetForTests();
  useCommandPalette().resetForTests();
  const studentPrefs = useStudentPrefs();
  studentPrefs.clearDormBinding();
  studentPrefs.setEdgeSide("edge-right");
  studentPrefs.setDemoMode(false);
}

describe("One-click Unified SSO API, Auth Store & TongjiAuthModal", () => {
  beforeEach(() => {
    resetAllStores();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    resetAllStores();
  });

  it("supports auto_restore=true on status check, defaults loginWithTongjiIam to site='all', and skips auto_restore on signOut", async () => {
    const calledUrls: string[] = [];
    let capturedLoginPayload: unknown = null;

    const fetcher = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calledUrls.push(url);
      if (url.includes("/api/v1/auth/tongji/login")) {
        if (typeof init?.body === "string") {
          capturedLoginPayload = JSON.parse(init.body);
        }
        return jsonResponse(makeAuthPayload(true));
      }
      if (url.includes("/api/v1/auth/logout")) {
        return new Response(null, { status: 204 });
      }
      return jsonResponse(makeAuthPayload(url.includes("auto_restore=true")));
    });

    const restored = await fetchTongjiAuthStatus({ autoRestore: true, fetcher });
    expect(restored.ok).toBe(true);
    expect(calledUrls[0]).toBe("/api/v1/auth/tongji/status?probe=false&auto_restore=true");

    const loginRes = await loginWithTongjiIam({}, { fetcher });
    expect(loginRes.ok).toBe(true);
    expect(capturedLoginPayload).toEqual({ site: "all", interactive: true });

    // Store auto-restores when unauthenticated and avoids auto_restore right after explicit signOut
    vi.stubGlobal("fetch", fetcher);
    const auth = useAuthStore();
    await auth.refreshStatus(false);
    expect(calledUrls[calledUrls.length - 1]).toBe(
      "/api/v1/auth/tongji/status?probe=false&auto_restore=true",
    );
    expect(auth.isAuthenticated.value).toBe(true);

    await auth.signOut();
    expect(calledUrls[calledUrls.length - 1]).toBe("/api/v1/auth/tongji/status?probe=false");
    expect(auth.isAuthenticated.value).toBe(false);
  });

  it("renders a single one-click SSO CTA sending site='all' with zero chaoxing/学习通 clutter and collapsible offline demo", async () => {
    let capturedBody: Record<string, unknown> | null = null;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/tongji/login")) {
        if (typeof init?.body === "string") {
          const parsed: unknown = JSON.parse(init.body);
          if (isRecord(parsed)) {
            capturedBody = parsed;
          }
        }
        return jsonResponse(makeAuthPayload(true, "嘉定统一认证同学"));
      }
      if (url.includes("/api/v1/auth/callback")) {
        return jsonResponse({ ok: true });
      }
      if (url.includes("/api/v1/auth/tongji/status")) {
        return jsonResponse(makeAuthPayload(true, "同济演示同学"));
      }
      return jsonResponse({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const auth = useAuthStore();
    auth.openAuthModal();
    const wrapper = mount(TongjiAuthModal, {
      global: { stubs: { Teleport: true } },
    });

    // Zero 学习通 or chaoxing anywhere in rendered modal text or HTML
    expect(wrapper.text()).not.toMatch(/学习通|chaoxing/i);
    expect(wrapper.html()).not.toMatch(/学习通|chaoxing/i);

    // No nickname input or 3-site radio cards
    expect(wrapper.find("input").exists()).toBe(false);
    expect(wrapper.text()).not.toContain("全部站点");

    // 4 compact live status pills exist
    expect(wrapper.get('[data-testid="tongji-site-pill-jw"]').text()).toContain("1系统课表");
    expect(wrapper.get('[data-testid="tongji-site-pill-canvas"]').text()).toContain("Canvas 待办");
    expect(wrapper.get('[data-testid="tongji-site-pill-card"]').text()).toContain("一卡通");
    expect(wrapper.get('[data-testid="tongji-site-pill-space"]').text()).toContain("图书馆空间");

    // Offline demo mode is tucked inside a collapsed <details> disclosure
    const disclosure = wrapper.get('[data-testid="offline-demo-disclosure"]');
    expect(disclosure.element.tagName).toBe("DETAILS");
    expect(disclosure.attributes("open")).toBeUndefined();

    // Primary hero button sends site: "all"
    const heroBtn = wrapper.get('[data-testid="tongji-oneclick-login-btn"]');
    expect(heroBtn.text()).toContain("一键同济统一身份认证");
    await heroBtn.trigger("click");
    await flushPromises();

    expect(capturedBody).toEqual({ site: "all", interactive: true });
    expect(auth.isAuthenticated.value).toBe(true);
    expect(auth.currentUser.value?.displayName).toBe("嘉定统一认证同学");

    // Offline student demo login works cleanly too
    await wrapper.get('[data-testid="mock-login-student"]').trigger("click");
    await flushPromises();
    expect(auth.currentUser.value?.displayName).toBe("同济演示同学");

    wrapper.unmount();
  });
});

describe("SettingsView (/settings) Dorm Binding, Edge-Only Controls & Demo Mode", () => {
  beforeEach(() => {
    resetAllStores();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    resetAllStores();
  });

  it("loads dorm locations, saves dorm room binding, queries live water/electricity, and switches edge-right/edge-left cleanly", async () => {
    const postMessageSpy = vi.fn();
    installWebkitStub(postMessageSpy);

    const requestedBoardUrls: string[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/hud/dorm-locations")) {
        if (url.includes("building=")) {
          return jsonResponse({
            status: "ok",
            campuses: ["四平路校区", "嘉定校区", "沪西校区", "彰武校区"],
            buildings: ["友园8号楼", "友园12号楼"],
            floors: ["3层", "4层"],
            notice: null,
          });
        }
        if (url.includes("campus=")) {
          return jsonResponse({
            status: "ok",
            campuses: ["四平路校区", "嘉定校区", "沪西校区", "彰武校区"],
            buildings: ["友园8号楼", "友园12号楼"],
            floors: [],
            notice: null,
          });
        }
        return jsonResponse({
          status: "ok",
          campuses: ["四平路校区", "嘉定校区", "沪西校区", "彰武校区"],
          buildings: [],
          floors: [],
          notice: null,
        });
      }
      if (url.includes("/api/v1/hud/student-board")) {
        requestedBoardUrls.push(url);
        return jsonResponse(
          makeStudentBoardPayload({
            roomLabel: "嘉定校区 友园8号楼 4层 422",
            electricityText: "52.6 度",
            waterText: "11.8 吨",
            notice: "实时抄表已更新",
          }),
        );
      }
      return jsonResponse({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const router = buildRouter(true);
    await router.push("/settings");
    await router.isReady();

    const wrapper = mount(SettingsView, {
      global: { plugins: [router] },
    });
    await flushPromises();

    // No Dynamic Island / Notch / 学习通 option in SettingsView
    expect(wrapper.text()).not.toMatch(/灵动岛|刘海|学习通|chaoxing/i);

    // Quick campus chips loaded from /api/v1/hud/dorm-locations
    await wrapper.get('[data-testid="dorm-campus-chip-嘉定校区"]').trigger("click");
    await flushPromises();

    await wrapper.get('[data-testid="dorm-building-input"]').setValue("友园8号楼");
    await wrapper.get('[data-testid="dorm-floor-input"]').setValue("4层");
    await wrapper.get('[data-testid="dorm-room-input"]').setValue("422");

    await wrapper.get('[data-testid="save-and-query-dorm-btn"]').trigger("click");
    await flushPromises();

    // Persisted in useStudentPrefs
    const studentPrefs = useStudentPrefs();
    expect(studentPrefs.prefs.value.dormCampus).toBe("嘉定校区");
    expect(studentPrefs.prefs.value.dormBuilding).toBe("友园8号楼");
    expect(studentPrefs.prefs.value.dormFloor).toBe("4层");
    expect(studentPrefs.prefs.value.dormRoom).toBe("422");

    // Live student-board query called with dorm params and rendered
    expect(requestedBoardUrls).toHaveLength(1);
    const boardQuery = requestedBoardUrls[0] ?? "";
    expect(boardQuery).toContain("dorm_campus=%E5%98%89%E5%AE%9A%E6%A0%A1%E5%8C%BA");
    expect(boardQuery).toContain("dorm_building=%E5%8F%8B%E5%9B%AD8%E5%8F%B7%E6%A5%BC");
    expect(boardQuery).toContain("dorm_floor=4%E5%B1%82");
    expect(boardQuery).toContain("dorm_room=422");

    expect(wrapper.get('[data-testid="dorm-electricity-value"]').text()).toBe("52.6 度");
    expect(wrapper.get('[data-testid="dorm-water-value"]').text()).toBe("11.8 吨");

    // Switch edge dock side: edge-right -> edge-left -> edge-right
    const hudTheme = useHudTheme();
    await wrapper.get('[data-testid="edge-side-left"]').trigger("click");
    expect(studentPrefs.prefs.value.edgeSide).toBe("edge-left");
    expect(hudTheme.hudSurfaceMode.value).toBe("edge-left");
    expect(postMessageSpy).toHaveBeenCalledWith({ action: "setMode", mode: "edge-left" });

    await wrapper.get('[data-testid="edge-side-right"]').trigger("click");
    expect(studentPrefs.prefs.value.edgeSide).toBe("edge-right");
    expect(hudTheme.hudSurfaceMode.value).toBe("edge-right");
    expect(postMessageSpy).toHaveBeenCalledWith({ action: "setMode", mode: "edge-right" });

    // Toggle floating HUD widget, theme, and demo mode
    await wrapper.get('[data-testid="settings-toggle-hud"]').trigger("click");
    expect(postMessageSpy).toHaveBeenCalledWith({ action: "toggleHud" });

    await wrapper.get('[data-testid="theme-light-btn"]').trigger("click");
    expect(hudTheme.theme.value).toBe("light");

    await wrapper.get('[data-testid="demo-mode-switch"]').trigger("click");
    expect(studentPrefs.prefs.value.demoMode).toBe(true);

    // Section 4 links present
    expect(wrapper.get('[data-testid="settings-link-portal"]').attributes("href")).toBe("/portal");
    expect(wrapper.get('[data-testid="settings-link-stats"]').attributes("href")).toBe("/stats");
    expect(wrapper.get('[data-testid="settings-link-organizer"]').attributes("href")).toBe(
      "/organizer",
    );
    expect(wrapper.get('[data-testid="settings-link-admin"]').attributes("href")).toBe("/admin");

    wrapper.unmount();
  });
});

describe("App.vue Native 120Hz Draggable Titlebar, Student-First Nav & Edge-Only Preview", () => {
  beforeEach(() => {
    resetAllStores();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    resetAllStores();
  });

  it("dispatches startWindowDrag / toggleWindowZoom on empty header events, ignores buttons/links, and docks floating preview to screen edge", async () => {
    const postMessageSpy = vi.fn();
    installWebkitStub(postMessageSpy);

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/tongji/status")) {
        return jsonResponse(makeAuthPayload(false));
      }
      if (url.includes("/api/v1/hud/dorm-locations")) {
        return jsonResponse({
          status: "ok",
          campuses: ["四平路校区", "嘉定校区"],
          buildings: [],
          floors: [],
          notice: null,
        });
      }
      return jsonResponse({
        status: "ok",
        fetched_at: "2026-04-12T08:00:00Z",
        official_portal_url: "https://1.tongji.edu.cn",
        data: null,
        notice: null,
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    const router = buildRouter(true);
    await router.push("/settings");
    await router.isReady();

    const wrapper = mount(App, {
      global: {
        plugins: [router],
        stubs: {
          Teleport: true,
          HudNotchIsland: {
            template: '<div data-testid="stub-edge-hud" />',
          },
        },
      },
    });
    await flushPromises();

    // Student-first centered navigation
    const navLinks = wrapper.findAll("nav[aria-label='主导航'] a");
    expect(navLinks.map((a) => a.text())).toEqual([
      "今日与课表",
      "AI 助手",
      "校园百宝箱",
      "统计",
      "设置",
    ]);
    expect(navLinks.map((a) => a.attributes("href"))).toEqual([
      "/workbench",
      "/chat",
      "/portal",
      "/stats",
      "/settings",
    ]);

    // Toolbar floating button uses 边栏浮窗 (no 刘海)
    const hudToggleBtn = wrapper.get('[data-testid="toggle-floating-hud"]');
    expect(hudToggleBtn.text()).toContain("边栏浮窗");
    expect(hudToggleBtn.attributes("aria-label")).not.toContain("刘海");

    const header = wrapper.get("header[data-window-drag]");

    // Empty header left-button mousedown -> startWindowDrag
    await header.trigger("mousedown", { button: 0 });
    expect(postMessageSpy).toHaveBeenCalledWith({ action: "startWindowDrag" });

    // Right-click mousedown on header -> ignored
    postMessageSpy.mockClear();
    await header.trigger("mousedown", { button: 2 });
    expect(postMessageSpy).not.toHaveBeenCalled();

    // Mousedown on interactive button inside header -> ignored
    await hudToggleBtn.trigger("mousedown", { button: 0 });
    expect(postMessageSpy).not.toHaveBeenCalled();

    // Mousedown on navigation link inside header -> ignored
    const settingsNavLink = navLinks[4];
    expect(settingsNavLink).toBeDefined();
    await settingsNavLink?.trigger("mousedown", { button: 0 });
    expect(postMessageSpy).not.toHaveBeenCalled();

    // Double-click on empty header -> toggleWindowZoom
    await header.trigger("dblclick");
    expect(postMessageSpy).toHaveBeenCalledWith({ action: "toggleWindowZoom" });

    // Double-click on interactive button -> ignored
    postMessageSpy.mockClear();
    await wrapper.get('[data-testid="open-tongji-auth"]').trigger("dblclick");
    expect(postMessageSpy).not.toHaveBeenCalled();

    // Floating HUD preview layer docks to right-0 top-[22%] by default, left-0 top-[22%] on edge-left
    const hudTheme = useHudTheme();
    hudTheme.setFloatingHudVisible(true);
    await flushPromises();

    const previewLayerRight = wrapper.get('[data-testid="floating-hud-preview-layer"]');
    expect(previewLayerRight.attributes("data-edge-side")).toBe("edge-right");
    expect(previewLayerRight.classes()).toContain("right-0");
    expect(previewLayerRight.classes()).toContain("top-[22%]");

    useStudentPrefs().setEdgeSide("edge-left");
    await flushPromises();

    const previewLayerLeft = wrapper.get('[data-testid="floating-hud-preview-layer"]');
    expect(previewLayerLeft.attributes("data-edge-side")).toBe("edge-left");
    expect(previewLayerLeft.classes()).toContain("left-0");
    expect(previewLayerLeft.classes()).toContain("top-[22%]");

    wrapper.unmount();
  });
});
