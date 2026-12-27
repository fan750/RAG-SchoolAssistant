import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "../src/App.vue";
import {
  cancelTongjiLoginSession,
  fetchTongjiAuthStatus,
  fetchTongjiLoginProgress,
  loginWithTongjiIam,
  parseTongjiAuthStatus,
  startTongjiLoginSession,
} from "../src/api/auth";
import { isRecord } from "../src/api/guards";
import { useStudentPrefs } from "../src/api/studentBoard";
import TongjiAuthModal from "../src/components/TongjiAuthModal.vue";
import { useAuthStore } from "../src/composables/useAuthStore";
import { useCommandPalette } from "../src/composables/useCommandPalette";
import { useHudTheme } from "../src/composables/useHudTheme";
import { buildRouter } from "../src/router";
import HudWorkbenchView from "../src/views/HudWorkbenchView.vue";
import SettingsView from "../src/views/SettingsView.vue";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

interface Deferred<T> {
  readonly promise: Promise<T>;
  resolve: (value: T) => void;
}

function createDeferred<T>(): Deferred<T> {
  let resolveFn: (value: T) => void = () => {};
  const promise = new Promise<T>((resolve) => {
    resolveFn = resolve;
  });
  return {
    promise,
    resolve: (value: T) => {
      resolveFn(value);
    },
  };
}

function makeAuthPayload(
  authenticated: boolean,
  displayName = "同济统一认证用户",
  cliBundled?: boolean,
) {
  const base: Record<string, unknown> = {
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
  if (cliBundled !== undefined) {
    base["cli_bundled"] = cliBundled;
  }
  return base;
}

function makeLoginProgressPayload(opts: {
  readonly phase:
    | "idle"
    | "launching_browser"
    | "waiting_user_login"
    | "authenticated"
    | "failed"
    | "cancelled";
  readonly appAuthenticated?: boolean;
  readonly displayName?: string;
  readonly message?: string;
  readonly cliInstalled?: boolean;
  readonly cliBundled?: boolean;
}) {
  const authenticated = opts.appAuthenticated ?? opts.phase === "authenticated";
  return {
    flow_id: "flow-w11-001",
    phase: opts.phase,
    message:
      opts.message ??
      (opts.phase === "launching_browser"
        ? "内置认证引擎已启动，正在弹出同济统一身份认证窗口..."
        : opts.phase === "waiting_user_login"
          ? "请在弹出的同济官方窗口完成登录，完成后将自动同步课表与 Canvas"
          : opts.phase === "authenticated"
            ? "已完成同济统一身份认证，正在自动同步课表与 Canvas 数据。"
            : opts.phase === "cancelled"
              ? "已取消本次登录等待"
              : ""),
    started_at: "2026-04-12T08:00:00Z",
    updated_at: "2026-04-12T08:00:02Z",
    app_authenticated: authenticated,
    user: authenticated
      ? {
          user_id: "00000000-0000-4000-8000-000000000021",
          display_name: opts.displayName ?? "嘉定统一认证同学",
          roles: ["user", "organizer"],
        }
      : null,
    cli_installed: opts.cliInstalled ?? true,
    cli_bundled: opts.cliBundled ?? true,
    sites: {
      jw: authenticated ? "authenticated" : "login_required",
      canvas: authenticated ? "authenticated" : "login_required",
      card: authenticated ? "authenticated" : "unknown",
      space: authenticated ? "ok" : "unknown",
    },
  };
}

function makeStudentBoardPayload(
  dorm: {
    readonly roomLabel: string;
    readonly electricityText: string;
    readonly waterText: string;
    readonly notice: string | null;
  },
  opts: {
    readonly isDemoData?: boolean;
    readonly authenticated?: boolean;
    readonly classState?: "in_progress" | "upcoming";
    readonly courseName?: string;
  } = {},
) {
  const isDemo = opts.isDemoData ?? false;
  const authenticated = opts.authenticated ?? !isDemo;
  const classState = opts.classState ?? "upcoming";
  return {
    generated_at: "2026-04-12T08:00:00Z",
    is_demo_data: isDemo,
    auth_state: {
      authenticated,
      tongji_connected: authenticated,
      user_name: isDemo ? "演示同学" : "嘉定同学",
      sites: { jw: "authenticated", canvas: "authenticated", card: "ok", space: "ok" },
    },
    current_or_next_class: {
      state: classState,
      course_name: opts.courseName ?? "操作系统",
      status_label: classState === "in_progress" ? "正在上课" : "下节课",
      time_range: "14:00-15:35",
      room: "济事楼 417",
      section_label: "第 5-6 节",
      campus: "嘉定校区",
      progress_percent: classState === "in_progress" ? 55 : 0,
    },
    week_timetable: {
      semester_label: "2025-2026学年第二学期",
      week_number: 8,
      week_mode: "this",
      today_weekday: 3,
      courses: [
        {
          id: "slot-1",
          course_name: opts.courseName ?? "操作系统",
          short_name: "操作系统",
          teacher: "张老师",
          room: "济事楼 417",
          campus: "嘉定",
          weekday: 3,
          start_section: 5,
          end_section: 6,
          time_range: "14:00-15:35",
          is_current: classState === "in_progress",
          is_next: classState === "upcoming",
        },
      ],
    },
    canvas_todos: {
      status: "ok",
      total_pending: 1,
      overdue_count: 0,
      official_url: "https://canvas.tongji.edu.cn/",
      items: [
        {
          id: "todo-live-1",
          title: "内核调度实验",
          course_name: "操作系统",
          due_at: "2026-04-14T23:59:00Z",
          due_label: "明天 23:59",
          urgency: "high",
          submitted: false,
          url: "https://canvas.tongji.edu.cn/courses/1/assignments/1",
        },
      ],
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
      items: [
        {
          id: "hot-live-1",
          title: "嘉定跨校区班车预约技巧",
          category: "校园生活",
          author: "tj_student",
          reply_count: 15,
          view_count: 640,
          like_count: 32,
          url: "https://f.yourtj.de/d/888",
        },
      ],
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

describe("One-click Instant Non-Blocking SSO API, Auth Store & TongjiAuthModal", () => {
  beforeEach(() => {
    resetAllStores();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    resetAllStores();
  });

  it("parses cliBundled defaults and validates async login session endpoints strictly", async () => {
    // Default cliBundled = true when cli_installed is true and cli_bundled is absent
    const parsedImplicit = parseTongjiAuthStatus(makeAuthPayload(false));
    expect(parsedImplicit.ok).toBe(true);
    if (parsedImplicit.ok) {
      expect(parsedImplicit.value.cliInstalled).toBe(true);
      expect(parsedImplicit.value.cliBundled).toBe(true);
    }

    const parsedExplicitFalse = parseTongjiAuthStatus(makeAuthPayload(false, "同学", false));
    expect(parsedExplicitFalse.ok).toBe(true);
    if (parsedExplicitFalse.ok) {
      expect(parsedExplicitFalse.value.cliBundled).toBe(false);
    }

    const calledEndpoints: string[] = [];
    const fetcher = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      calledEndpoints.push(url);
      if (url === "/api/v1/auth/tongji/login/start") {
        return jsonResponse(makeLoginProgressPayload({ phase: "launching_browser" }));
      }
      if (url === "/api/v1/auth/tongji/login/progress") {
        return jsonResponse(makeLoginProgressPayload({ phase: "waiting_user_login" }));
      }
      if (url === "/api/v1/auth/tongji/login/cancel") {
        return jsonResponse(makeLoginProgressPayload({ phase: "cancelled" }));
      }
      return jsonResponse({ detail: "not found" }, 404);
    });

    const startRes = await startTongjiLoginSession("all", undefined, { fetcher });
    expect(startRes.ok).toBe(true);
    if (startRes.ok) {
      expect(startRes.value.phase).toBe("launching_browser");
      expect(startRes.value.cliBundled).toBe(true);
    }

    const progressRes = await fetchTongjiLoginProgress({ fetcher });
    expect(progressRes.ok).toBe(true);
    if (progressRes.ok) {
      expect(progressRes.value.phase).toBe("waiting_user_login");
    }

    const cancelRes = await cancelTongjiLoginSession({ fetcher });
    expect(cancelRes.ok).toBe(true);
    if (cancelRes.ok) {
      expect(cancelRes.value.phase).toBe("cancelled");
    }

    expect(calledEndpoints).toEqual([
      "/api/v1/auth/tongji/login/start",
      "/api/v1/auth/tongji/login/progress",
      "/api/v1/auth/tongji/login/cancel",
    ]);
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

  it("starts on first click, distinguishes launch from user login, closes on success and supports cancellation", async () => {
    vi.useFakeTimers();

    let progressCalls = 0;
    let cancelCalls = 0;
    let capturedStartBody: Record<string, unknown> | null = null;
    const startDeferred = createDeferred<Response>();

    const authSucceededListener = vi.fn();
    window.addEventListener("tongji-hud:auth-succeeded", authSucceededListener);

    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
      const url = String(input);
      if (url === "/api/v1/auth/tongji/login/start") {
        if (typeof init?.body === "string") {
          const parsed: unknown = JSON.parse(init.body);
          if (isRecord(parsed)) {
            capturedStartBody = parsed;
          }
        }
        return startDeferred.promise;
      }
      if (url === "/api/v1/auth/tongji/login/progress") {
        progressCalls += 1;
        if (progressCalls === 1) {
          return Promise.resolve(
            jsonResponse(makeLoginProgressPayload({ phase: "waiting_user_login" })),
          );
        }
        return Promise.resolve(
          jsonResponse(
            makeLoginProgressPayload({
              phase: "authenticated",
              appAuthenticated: true,
              displayName: "嘉定统一认证同学",
            }),
          ),
        );
      }
      if (url === "/api/v1/auth/tongji/login/cancel") {
        cancelCalls += 1;
        return Promise.resolve(jsonResponse(makeLoginProgressPayload({ phase: "cancelled" })));
      }
      if (url.includes("/api/v1/auth/callback")) {
        return Promise.resolve(jsonResponse({ ok: true }));
      }
      if (url.includes("/api/v1/auth/tongji/status")) {
        return Promise.resolve(jsonResponse(makeAuthPayload(true, "同济演示同学")));
      }
      return Promise.resolve(jsonResponse({}, 404));
    });
    vi.stubGlobal("fetch", fetchMock);

    const auth = useAuthStore();
    auth.openAuthModal();
    const wrapper = mount(TongjiAuthModal, {
      global: { stubs: { Teleport: true } },
    });

    // Zero 学习通 or chaoxing anywhere, and never asks user to install tongji-cli
    expect(wrapper.text()).not.toMatch(/学习通|chaoxing|安装\s*tongji-cli|未检测到/i);
    expect(wrapper.html()).not.toMatch(/学习通|chaoxing/i);

    expect(wrapper.text()).not.toContain("tongji-cli");
    expect(wrapper.find('[data-testid="tongji-probe-btn"]').exists()).toBe(false);

    // 4 compact live status pills + collapsed offline demo disclosure
    expect(wrapper.get('[data-testid="tongji-site-pill-jw"]').text()).toContain("1系统教务");
    expect(wrapper.get('[data-testid="tongji-site-pill-canvas"]').text()).toContain("Canvas 课程");
    expect(wrapper.get('[data-testid="tongji-site-pill-card"]').text()).toContain("一卡通");
    expect(wrapper.get('[data-testid="tongji-site-pill-space"]').text()).toContain("空间预约");
    expect(wrapper.get('[data-testid="offline-demo-disclosure"]').attributes("open")).toBeUndefined();

    const firstRequest = auth.loginOrManage();
    await auth.loginOrManage();
    await flushPromises();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(auth.loginPhase.value).toBe("launching_browser");
    expect(auth.errorMessage.value).toBeNull();
    const initial = wrapper.get('[data-testid="tongji-login-progress-card"]');
    expect(initial.attributes("data-login-phase")).toBe("launching_browser");
    expect(initial.text()).toContain("正在准备同济认证窗口");
    expect(initial.text()).not.toContain("请在弹出的");
    expect(wrapper.find('[data-testid="tongji-oneclick-login-btn"]').exists()).toBe(false);
    expect(wrapper.find('[data-testid="offline-demo-disclosure"]').exists()).toBe(false);

    const cancelBtn = wrapper.get('[data-testid="tongji-login-cancel-btn"]');
    expect(cancelBtn.text()).toContain("取消等待");
    expect(cancelBtn.classes()).toContain("shrink-0");
    expect(cancelBtn.classes()).toContain("whitespace-nowrap");

    // Resolve /login/start (< 10ms non-blocking response in launching_browser)
    expect(capturedStartBody).toEqual({ site: "all", interactive: true });
    startDeferred.resolve(jsonResponse(makeLoginProgressPayload({ phase: "launching_browser" })));
    await flushPromises();

    await firstRequest;
    await vi.advanceTimersByTimeAsync(250);
    expect(auth.loginPhase.value).toBe("waiting_user_login");
    expect(wrapper.get('[role="status"]').text()).toContain("请在弹出的同济官方窗口完成登录");

    await vi.advanceTimersByTimeAsync(250);
    await flushPromises();

    expect(auth.authModalOpen.value).toBe(false);
    expect(auth.loginPhase.value).toBe("authenticated");
    expect(auth.isAuthenticated.value).toBe(true);
    expect(auth.currentUser.value?.displayName).toBe("嘉定统一认证同学");
    expect(auth.sites.value.jw).toBe("authenticated");
    expect(authSucceededListener).toHaveBeenCalledTimes(1);
    expect(wrapper.find('[data-testid="tongji-login-progress-card"]').exists()).toBe(false);

    // Advancing timers by 3000ms makes 0 further progress polls (cleanly stopped on terminal phase)
    const settledProgressCalls = progressCalls;
    await vi.advanceTimersByTimeAsync(3000);
    await flushPromises();
    expect(progressCalls).toBe(settledProgressCalls);

    // Test 取消等待 cancel flow: start another interactive sign-in, then click 取消等待
    fetchMock.mockImplementation((input: RequestInfo | URL): Promise<Response> => {
      const url = String(input);
      if (url === "/api/v1/auth/tongji/login/start") {
        return Promise.resolve(
          jsonResponse(makeLoginProgressPayload({ phase: "waiting_user_login" })),
        );
      }
      if (url === "/api/v1/auth/tongji/login/progress") {
        progressCalls += 1;
        return Promise.resolve(
          jsonResponse(makeLoginProgressPayload({ phase: "waiting_user_login" })),
        );
      }
      if (url === "/api/v1/auth/tongji/login/cancel") {
        cancelCalls += 1;
        return Promise.resolve(jsonResponse(makeLoginProgressPayload({ phase: "cancelled" })));
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    await auth.loginOrManage();
    await flushPromises();
    expect(auth.authModalOpen.value).toBe(true);
    expect(auth.loginPhase.value).toBe("authenticated");
    expect(wrapper.get('[data-testid="tongji-oneclick-login-btn"]').text()).toBe("重新认证");
    expect(
      wrapper.get('[data-testid="tongji-oneclick-login-btn"]').attributes("disabled"),
    ).toBeUndefined();
    await wrapper.get('[data-testid="tongji-oneclick-login-btn"]').trigger("click");
    await flushPromises();
    expect(auth.loginPhase.value).toBe("waiting_user_login");
    expect(wrapper.find('[data-testid="tongji-login-progress-card"]').exists()).toBe(true);

    const beforeCancelPolls = progressCalls;
    await wrapper.get('[data-testid="tongji-login-cancel-btn"]').trigger("click");
    await flushPromises();

    expect(cancelCalls).toBe(1);
    expect(auth.loginPhase.value).toBe("idle");
    expect(auth.loggingIn.value).toBe(false);
    expect(wrapper.find('[data-testid="tongji-login-progress-card"]').exists()).toBe(false);

    await vi.advanceTimersByTimeAsync(2400);
    await flushPromises();
    expect(progressCalls).toBe(beforeCancelPolls);

    window.removeEventListener("tongji-hud:auth-succeeded", authSucceededListener);
    wrapper.unmount();
  });

  it("starts a new login without querying status first, and waits for a real app session", async () => {
    vi.useFakeTimers();
    const fetcher = vi.fn()
      .mockResolvedValueOnce(jsonResponse(makeLoginProgressPayload({ phase: "launching_browser" })))
      .mockResolvedValueOnce(jsonResponse(makeLoginProgressPayload({
        phase: "authenticated",
        appAuthenticated: false,
      })))
      .mockResolvedValueOnce(jsonResponse(makeLoginProgressPayload({ phase: "authenticated" })));
    vi.stubGlobal("fetch", fetcher);
    const auth = useAuthStore();
    await auth.loginOrManage();
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(fetcher.mock.calls[0]?.[0]).toBe("/api/v1/auth/tongji/login/start");
    expect(auth.authModalOpen.value).toBe(true);
    await vi.advanceTimersByTimeAsync(250);
    expect(auth.loginProgressMessage.value).toBe("正在确认登录状态…");
    expect(auth.isAuthenticated.value).toBe(false);
    expect(auth.authModalOpen.value).toBe(true);
    await vi.advanceTimersByTimeAsync(250);
    expect(auth.isAuthenticated.value).toBe(true);
    expect(auth.authModalOpen.value).toBe(false);
  });

  it("does not replace a successful login with an older startup status", async () => {
    const startup = createDeferred<Response>();
    vi.stubGlobal("fetch", vi.fn()
      .mockReturnValueOnce(startup.promise)
      .mockResolvedValueOnce(jsonResponse(makeLoginProgressPayload({ phase: "authenticated" }))));
    const auth = useAuthStore();
    const initialStatus = auth.refreshStatus();
    await auth.loginOrManage();
    startup.resolve(jsonResponse(makeAuthPayload(false)));
    await initialStatus;
    expect(auth.isAuthenticated.value).toBe(true);
    expect(auth.currentUser.value?.displayName).toBe("嘉定统一认证同学");
  });

  it("transparently falls back to legacy /api/v1/auth/tongji/login when /login/start returns HTTP 404", async () => {
    const calledUrls: string[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      calledUrls.push(url);
      if (url === "/api/v1/auth/tongji/login/start") {
        return jsonResponse({ detail: "Not Found" }, 404);
      }
      if (url === "/api/v1/auth/tongji/login") {
        return jsonResponse(makeAuthPayload(true, "兼容模式认证同学"));
      }
      return jsonResponse({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const auth = useAuthStore();
    const ok = await auth.startInteractiveSignIn("all");
    expect(ok).toBe(true);
    expect(calledUrls).toEqual([
      "/api/v1/auth/tongji/login/start",
      "/api/v1/auth/tongji/login",
    ]);
    expect(auth.isAuthenticated.value).toBe(true);
    expect(auth.currentUser.value?.displayName).toBe("兼容模式认证同学");
  });

  it("stops polling and surfaces crisp Chinese error message when login progress poll returns failed", async () => {
    vi.useFakeTimers();

    let pollCount = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/v1/auth/tongji/login/start") {
        return jsonResponse(makeLoginProgressPayload({ phase: "waiting_user_login" }));
      }
      if (url === "/api/v1/auth/tongji/login/progress") {
        pollCount += 1;
        return jsonResponse(
          makeLoginProgressPayload({
            phase: "failed",
            appAuthenticated: false,
            message: "认证窗口已关闭，未检测到有效的同济统一身份认证登录态。",
          }),
        );
      }
      return jsonResponse({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const auth = useAuthStore();
    auth.openAuthModal();
    const wrapper = mount(TongjiAuthModal, {
      global: { stubs: { Teleport: true } },
    });

    await wrapper.get('[data-testid="tongji-oneclick-login-btn"]').trigger("click");
    await flushPromises();
    expect(auth.loginPhase.value).toBe("waiting_user_login");

    await vi.advanceTimersByTimeAsync(600);
    await flushPromises();

    expect(auth.loginPhase.value).toBe("failed");
    expect(auth.loggingIn.value).toBe(false);
    expect(auth.errorMessage.value).toBe(
      "认证窗口已关闭，未检测到有效的同济统一身份认证登录态。",
    );
    expect(wrapper.get('[role="alert"]').text()).toContain("认证窗口已关闭");
    expect(wrapper.find('[data-testid="tongji-login-progress-card"]').exists()).toBe(false);

    await vi.advanceTimersByTimeAsync(2400);
    await flushPromises();
    expect(pollCount).toBe(1);

    wrapper.unmount();
  });
});

describe("SettingsView (/settings) Instant Auth, Dorm Binding, Edge-Only Controls & Demo Mode", () => {
  beforeEach(() => {
    resetAllStores();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    resetAllStores();
  });

  it("wires settings one-click auth to startInteractiveSignIn, shows built-in CLI badge, saves dorm room binding, and switches edge-right/edge-left", async () => {
    const postMessageSpy = vi.fn();
    installWebkitStub(postMessageSpy);
    Reflect.set(window, "__TONGJI_HUD_DESKTOP__", true);

    const requestedBoardUrls: string[] = [];
    let startCalledFromSettings = false;
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/v1/auth/tongji/login/start") {
        startCalledFromSettings = true;
        return jsonResponse(
          makeLoginProgressPayload({
            phase: "authenticated",
            appAuthenticated: true,
            displayName: "设置页一键认证同学",
          }),
        );
      }
      if (url.includes("/api/v1/hud/dorm-locations")) {
        if (url.includes("floor=")) {
          return jsonResponse({
            status: "ok",
            campuses: ["四平路校区", "嘉定校区", "沪西校区", "彰武校区"],
            buildings: ["友园8号楼", "友园12号楼"],
            floors: ["3层", "4层"],
            rooms: ["421", "422"],
            notice: null,
          });
        }
        if (url.includes("building=")) {
          return jsonResponse({
            status: "ok",
            campuses: ["四平路校区", "嘉定校区", "沪西校区", "彰武校区"],
            buildings: ["友园8号楼", "友园12号楼"],
            floors: ["3层", "4层"],
            rooms: [],
            notice: null,
          });
        }
        if (url.includes("campus=")) {
          return jsonResponse({
            status: "ok",
            campuses: ["四平路校区", "嘉定校区", "沪西校区", "彰武校区"],
            buildings: ["友园8号楼", "友园12号楼"],
            floors: [],
            rooms: [],
            notice: null,
          });
        }
        return jsonResponse({
          status: "ok",
          campuses: ["四平路校区", "嘉定校区", "沪西校区", "彰武校区"],
          buildings: [],
          floors: [],
          rooms: [],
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

    // No Dynamic Island / Notch / 学习通 / install-CLI text in SettingsView
    expect(wrapper.text()).not.toMatch(/灵动岛|刘海|学习通|chaoxing|安装\s*tongji-cli/i);
    expect(wrapper.get('[data-testid="settings-cli-builtin-badge"]').text()).toContain(
      "本机查询已就绪",
    );

    // Settings one-click SSO button invokes instant startInteractiveSignIn("all")
    await wrapper.get('[data-testid="settings-oneclick-login-btn"]').trigger("click");
    await flushPromises();
    expect(startCalledFromSettings).toBe(true);
    expect(useAuthStore().currentUser.value?.displayName).toBe("设置页一键认证同学");
    for (const service of ["jw", "canvas", "card", "space"]) {
      expect(wrapper.get(`[data-testid="settings-service-${service}"]`).text()).toContain("已连接");
    }

    // 4-level cascading dropdown selection: 校区 -> 楼栋 -> 楼层 -> 房号
    await wrapper.get('[data-testid="dorm-campus-select"]').setValue("嘉定校区");
    await flushPromises();
    await wrapper.get('[data-testid="dorm-building-select"]').setValue("友园8号楼");
    await flushPromises();
    await wrapper.get('[data-testid="dorm-floor-select"]').setValue("4层");
    await flushPromises();
    await wrapper.get('[data-testid="dorm-room-select"]').setValue("422");
    await flushPromises();

    await wrapper.get('[data-testid="save-and-query-dorm-btn"]').trigger("click");
    await flushPromises();

    const studentPrefs = useStudentPrefs();
    expect(studentPrefs.prefs.value.dormCampus).toBe("嘉定校区");
    expect(studentPrefs.prefs.value.dormBuilding).toBe("友园8号楼");
    expect(studentPrefs.prefs.value.dormFloor).toBe("4层");
    expect(studentPrefs.prefs.value.dormRoom).toBe("422");

    expect(requestedBoardUrls).toHaveLength(1);
    const boardQuery = requestedBoardUrls[0] ?? "";
    expect(boardQuery).toContain("dorm_campus=%E5%98%89%E5%AE%9A%E6%A0%A1%E5%8C%BA");
    expect(boardQuery).toContain("dorm_building=%E5%8F%8B%E5%9B%AD8%E5%8F%B7%E6%A5%BC");
    expect(boardQuery).toContain("dorm_floor=4%E5%B1%82");
    expect(boardQuery).toContain("dorm_room=422");

    expect(wrapper.get('[data-testid="dorm-electricity-value"]').text()).toBe("52.6 度");
    expect(wrapper.get('[data-testid="dorm-water-value"]').text()).toBe("11.8 吨");

    const hudTheme = useHudTheme();
    await wrapper.get('[data-testid="edge-side-left"]').trigger("click");
    expect(studentPrefs.prefs.value.edgeSide).toBe("edge-left");
    expect(hudTheme.hudSurfaceMode.value).toBe("edge-left");
    expect(postMessageSpy).toHaveBeenCalledWith({ action: "setMode", mode: "edge-left" });

    await wrapper.get('[data-testid="edge-side-right"]').trigger("click");
    expect(studentPrefs.prefs.value.edgeSide).toBe("edge-right");
    expect(hudTheme.hudSurfaceMode.value).toBe("edge-right");
    expect(postMessageSpy).toHaveBeenCalledWith({ action: "setMode", mode: "edge-right" });

    await wrapper.get('[data-testid="settings-toggle-hud"]').trigger("click");
    expect(postMessageSpy).toHaveBeenCalledWith({ action: "setHudVisible", visible: true });

    await wrapper.get('[data-testid="theme-light-btn"]').trigger("click");
    expect(hudTheme.theme.value).toBe("light");
    await wrapper.get('[data-testid="theme-dark-btn"]').trigger("click");
    expect(hudTheme.theme.value).toBe("dark");

    const glow = wrapper.get('[data-testid="settings-toggle-glow"]');
    expect(glow.attributes("aria-checked")).toBe("true");
    await wrapper.get('[data-testid="glow-style-dots"]').trigger("click");
    await wrapper.get('[data-testid="glow-effect-flow"]').trigger("click");
    expect(studentPrefs.prefs.value).toMatchObject({ glowStyle: "dots", glowEffect: "flow" });
    await glow.trigger("click");
    expect(studentPrefs.prefs.value.glowEnabled).toBe(false);
    expect(glow.attributes("aria-checked")).toBe("false");
    expect(wrapper.find('[aria-label="光效样式"]').exists()).toBe(false);
    expect(wrapper.find('[aria-label="光效动效"]').exists()).toBe(false);
    await glow.trigger("click");
    expect(glow.attributes("aria-checked")).toBe("true");
    expect(wrapper.get('[data-testid="glow-style-dots"]').attributes("aria-checked")).toBe("true");
    expect(wrapper.get('[data-testid="glow-effect-flow"]').attributes("aria-checked")).toBe("true");

    await wrapper.get('[data-testid="demo-mode-switch"]').trigger("click");
    expect(studentPrefs.prefs.value.demoMode).toBe(true);

    expect(wrapper.get('[data-testid="settings-link-portal"]').attributes("href")).toBe("/portal");
    expect(wrapper.get('[data-testid="settings-link-stats"]').attributes("href")).toBe("/stats");
    expect(wrapper.get('[data-testid="settings-link-organizer"]').attributes("href")).toBe(
      "/organizer",
    );
    expect(wrapper.get('[data-testid="settings-link-admin"]').attributes("href")).toBe("/admin");

    wrapper.unmount();
  });
});

describe("State 3 Workbench AgentHUD Tactile Physics & Instant Auth Auto-Refresh", () => {
  beforeEach(() => {
    resetAllStores();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    resetAllStores();
  });

  it("updates current and next course markers and exits the demo on tongji-hud:auth-succeeded", async () => {
    const studentPrefs = useStudentPrefs();
    studentPrefs.setDemoMode(true);

    const streamTurnDeferred = createDeferred<Response>();
    const convId = "00000000-0000-4000-8000-000000000555";

    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
      const url = String(input);
      const method = init?.method ?? "GET";

      if (url.includes("/api/v1/hud/student-board")) {
        const isDemoReq = url.includes("demo=true");
        if (isDemoReq) {
          return Promise.resolve(
            jsonResponse(
              makeStudentBoardPayload(
                {
                  roomLabel: "演示寝室 422",
                  electricityText: "48.2 度",
                  waterText: "9.4 吨",
                  notice: null,
                },
                {
                  isDemoData: true,
                  authenticated: false,
                  classState: "in_progress",
                  courseName: "演示数据结构",
                },
              ),
            ),
          );
        }
        return Promise.resolve(
          jsonResponse(
            makeStudentBoardPayload(
              {
                roomLabel: "嘉定 友园8号楼 422",
                electricityText: "61.0 度",
                waterText: "12.5 吨",
                notice: null,
              },
              {
                isDemoData: false,
                authenticated: true,
                classState: "upcoming",
                courseName: "编译原理",
              },
            ),
          ),
        );
      }

      if (url === "/api/v1/auth/tongji/login/start") {
        return Promise.resolve(
          jsonResponse(
            makeLoginProgressPayload({
              phase: "authenticated",
              appAuthenticated: true,
              displayName: "实时同步同学",
            }),
          ),
        );
      }

      if (url.endsWith("/api/v1/conversations") && method === "POST") {
        return Promise.resolve(
          jsonResponse({
            conversation_id: convId,
            scene_filter: null,
            created_at: "2026-04-12T08:10:00Z",
            turn_count: 0,
          }),
        );
      }

      if (url.includes(`/api/v1/conversations/${convId}/turns`) && method === "POST") {
        return streamTurnDeferred.promise;
      }

      return Promise.resolve(jsonResponse({}, 404));
    });
    vi.stubGlobal("fetch", fetchMock);

    const router = buildRouter(true);
    await router.push("/workbench");
    await router.isReady();

    const wrapper = mount(HudWorkbenchView, {
      global: { plugins: [router], stubs: { Teleport: true } },
    });
    await flushPromises();

    expect(wrapper.find('[data-testid="demo-active-strip"]').exists()).toBe(true);
    expect(wrapper.get('[data-testid="hero-card-class"]').classes()).toContain("hud-spring-card");
    expect(wrapper.get('[data-testid="hero-card-class"]').attributes("data-class-state")).toBe("in_progress");
    expect(wrapper.get('[data-testid="hero-card-canvas"]').classes()).toContain("hud-spring-card");
    expect(wrapper.get('[data-testid="hero-card-balance"]').classes()).toContain("hud-spring-card");
    expect(wrapper.get('[data-testid="hero-card-dorm"]').classes()).toContain("hud-spring-card");
    expect(wrapper.get('[data-testid="timetable-course-card"]').classes()).toContain(
      "hud-spring-card",
    );
    expect(wrapper.get('[data-testid="timetable-course-card"]').attributes("data-current")).toBe("true");
    expect(wrapper.get('[data-testid="canvas-todo-item"]').classes()).toContain("hud-spring-card");
    expect(wrapper.get('[data-testid="yourtj-hot-item"]').classes()).toContain("hud-spring-card");

    // Complete instant SSO -> dispatches tongji-hud:auth-succeeded -> auto-fetches live studentBoard & turns off demo banner!
    await useAuthStore().startInteractiveSignIn("all");
    await flushPromises();

    expect(studentPrefs.prefs.value.demoMode).toBe(false);
    expect(wrapper.find('[data-testid="demo-active-strip"]').exists()).toBe(false);
    expect(wrapper.get('[data-testid="hero-class-name"]').text()).toBe("编译原理");
    expect(wrapper.get('[data-testid="hero-card-class"]').attributes("data-class-state")).toBe("upcoming");
    expect(wrapper.get('[data-testid="timetable-course-card"]').attributes("data-next")).toBe("true");
    expect(wrapper.find('[data-testid="docked-ai-pane"]').exists()).toBe(false);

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

    const navLinks = wrapper.findAll("nav[aria-label='主导航'] a");
    expect(navLinks.map((a) => a.text())).toEqual([
      "今日与课表",
      "校园百宝箱",
      "统计",
      "设置",
    ]);
    expect(navLinks.map((a) => a.attributes("href"))).toEqual([
      "/workbench",
      "/portal",
      "/stats",
      "/settings",
    ]);

    const hudToggleBtn = wrapper.get('[data-testid="toggle-floating-hud"]');
    expect(hudToggleBtn.text()).toContain("边栏浮窗");
    expect(hudToggleBtn.attributes("aria-label")).not.toContain("刘海");

    const header = wrapper.get("header[data-window-drag]");

    await header.trigger("mousedown", { button: 0 });
    expect(postMessageSpy).toHaveBeenCalledWith({ action: "startWindowDrag" });

    postMessageSpy.mockClear();
    await header.trigger("mousedown", { button: 2 });
    expect(postMessageSpy).not.toHaveBeenCalled();

    await hudToggleBtn.trigger("mousedown", { button: 0 });
    expect(postMessageSpy).not.toHaveBeenCalled();

    const settingsNavLink = navLinks.find((link) => link.attributes("href") === "/settings");
    expect(settingsNavLink).toBeDefined();
    await settingsNavLink?.trigger("mousedown", { button: 0 });
    expect(postMessageSpy).not.toHaveBeenCalled();

    await header.trigger("dblclick");
    expect(postMessageSpy).toHaveBeenCalledWith({ action: "toggleWindowZoom" });

    postMessageSpy.mockClear();
    await wrapper.get('[data-testid="open-tongji-auth"]').trigger("dblclick");
    expect(postMessageSpy).not.toHaveBeenCalled();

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
