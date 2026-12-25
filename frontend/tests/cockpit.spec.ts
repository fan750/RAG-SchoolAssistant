import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { parseTongjiAuthStatus } from "../src/api/auth";
import {
  parseAcademicsData,
  parseCampusOverviewData,
  parseCampusServiceEnvelope,
  parseYourTjCoursesData,
} from "../src/api/campus";
import TongjiAuthModal from "../src/components/TongjiAuthModal.vue";
import { useAuthStore } from "../src/composables/useAuthStore";
import { buildRouter } from "../src/router";
import { isUserId } from "../src/types/domain";
import PortalView from "../src/views/PortalView.vue";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Tongji IAM & Campus Adapter boundary parsers", () => {
  it("parses TongjiAuthStatus and rejects invalid payloads", () => {
    const parsed = parseTongjiAuthStatus({
      app_authenticated: true,
      user: {
        user_id: "00000000-0000-4000-8000-000000000001",
        display_name: "嘉定同学",
        roles: ["user", "kb_admin"],
      },
      cli_installed: true,
      sites: { jw: "authenticated", canvas: "login_required", space: "unknown", card: "ok" },
      checked_at: "2026-04-01T08:00:00Z",
    });
    expect(parsed.ok).toBe(true);
    if (parsed.ok) {
      expect(parsed.value.appAuthenticated).toBe(true);
      expect(parsed.value.sites.jw).toBe("authenticated");
      expect(parsed.value.user?.displayName).toBe("嘉定同学");
    }

    expect(parseTongjiAuthStatus("not-an-object").ok).toBe(false);
    expect(parseTongjiAuthStatus({ app_authenticated: "yes" }).ok).toBe(false);
  });

  it("parses CampusServiceEnvelope across overview, academics, and YourTJ courses", () => {
    const overview = parseCampusServiceEnvelope(
      {
        status: "ok",
        fetched_at: "2026-04-01T08:00:00Z",
        official_portal_url: "https://1.tongji.edu.cn",
        data: {
          calendar_week: { semester: "2025-2026学年第二学期", week: 7 },
          library_hours_siping: "08:00 - 22:00",
          library_hours_jiading: "08:00 - 22:30",
          clinic_guide: "四平/嘉定校医院周一至周五开诊",
          shuttle_hint: "下一班 14:30 四平 -> 嘉定",
        },
        notice: null,
      },
      parseCampusOverviewData,
    );
    expect(overview.ok).toBe(true);
    if (overview.ok) {
      expect(overview.value.data?.calendarWeek.week).toBe(7);
      expect(overview.value.data?.shuttleHint).toContain("14:30");
    }

    const academics = parseCampusServiceEnvelope(
      {
        status: "ok",
        fetched_at: "2026-04-01T08:00:00Z",
        official_portal_url: "https://1.tongji.edu.cn",
        data: {
          credits: { gpa: "4.65", earned_credits: "112.5" },
          grades: [{ course_name: "软件工程", credit: "3", score: "95", grade_point: "5.0" }],
        },
      },
      parseAcademicsData,
    );
    expect(academics.ok).toBe(true);
    if (academics.ok) {
      expect(academics.value.data?.gpa).toBe("4.65");
      expect(academics.value.data?.grades[0]?.score).toBe("95");
    }

    const yourtj = parseCampusServiceEnvelope(
      {
        status: "ok",
        fetched_at: "2026-04-01T08:00:00Z",
        official_portal_url: "https://f.yourtj.de",
        notice: "数据源自 YourTJ 学生社区",
        data: {
          items: [{ title: "数据结构", teacher: "张老师", rating: "4.8", review_count: 42 }],
        },
      },
      parseYourTjCoursesData,
    );
    expect(yourtj.ok).toBe(true);
    if (yourtj.ok) {
      expect(yourtj.value.data?.[0]?.title).toBe("数据结构");
      expect(yourtj.value.data?.[0]?.reviewCount).toBe(42);
    }

    expect(
      parseCampusServiceEnvelope({ status: "bogus" }, parseCampusOverviewData).ok,
    ).toBe(false);
  });
});

describe("TongjiAuthModal & PortalView Cockpit", () => {
  beforeEach(() => {
    useAuthStore().resetForTests();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("connects TongjiAuthModal to /api/v1/auth/tongji/login and Mock SSO fallback", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/tongji/login")) {
        return jsonResponse({
          app_authenticated: true,
          user: {
            user_id: "00000000-0000-4000-8000-000000000002",
            display_name: "同济统一认证用户",
            roles: ["user", "organizer", "kb_admin"],
          },
          cli_installed: true,
          sites: { jw: "authenticated", canvas: "authenticated", space: "unknown", card: "unknown" },
          checked_at: "2026-04-01T09:00:00Z",
        });
      }
      if (url.includes("/api/v1/auth/callback")) {
        return jsonResponse({ ok: true }, 200);
      }
      if (url.includes("/api/v1/auth/tongji/status")) {
        return jsonResponse({
          app_authenticated: true,
          user: {
            user_id: "00000000-0000-4000-8000-000000000003",
            display_name: "同济演示管理员",
            roles: ["user", "organizer", "kb_admin"],
          },
          cli_installed: false,
          sites: { jw: "unknown", canvas: "unknown", space: "unknown", card: "unknown" },
          checked_at: "2026-04-01T09:00:00Z",
        });
      }
      return jsonResponse({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const auth = useAuthStore();
    auth.openAuthModal();
    const wrapper = mount(TongjiAuthModal, {
      global: { stubs: { Teleport: true } },
    });

    expect(wrapper.text()).toContain("1系统教务");
    expect(wrapper.text()).toContain("Canvas 课程");
    expect(wrapper.text()).toContain("空间预约");
    expect(wrapper.text()).toContain("一卡通");

    const loginBtn = wrapper
      .findAll("button")
      .find((b) => b.text().includes("同济统一身份认证登录"));
    expect(loginBtn).toBeDefined();
    await loginBtn?.trigger("click");
    await flushPromises();

    expect(auth.isAuthenticated.value).toBe(true);
    expect(auth.currentUser.value?.displayName).toBe("同济统一认证用户");

    const mockBtn = wrapper
      .findAll("button")
      .find((b) => b.text().includes("Mock 演示登录"));
    await mockBtn?.trigger("click");
    await flushPromises();
    expect(auth.currentUser.value?.displayName).toBe("同济演示管理员");

    wrapper.unmount();
  });

  it("renders Cockpit omnibar, login_required gate, blurred grades, YourTJ attribution, and BR-09 badge", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/campus-services/overview")) {
        return jsonResponse({
          status: "ok",
          fetched_at: "2026-04-01T09:00:00Z",
          official_portal_url: "https://1.tongji.edu.cn",
          data: {
            calendar_week: { semester: "2025-2026学年第二学期", week: 8 },
            library_hours_siping: "08:00 - 22:00",
            library_hours_jiading: "08:00 - 22:00",
            clinic_guide: "四平/嘉定校医院门诊 08:00-17:00",
            shuttle_hint: "嘉定班车下一班 15:00",
          },
          notice: null,
        });
      }
      if (url.includes("/api/v1/public/entries")) {
        return jsonResponse([
          {
            entry_id: "00000000-0000-4000-8000-000000000010",
            title: "周五人工智能前沿学术讲座",
            scene: "lecture",
            display_status: "pending_change",
            confirmed_time: "周五 14:00",
            confirmed_location: null,
            pending_fields: ["location"],
            pending_notice: "公告有更新，地点待核实",
            source_url: "https://news.tongji.edu.cn/lectures/1",
            published_at: "2026-04-01T08:00:00Z",
            valid_until: null,
          },
        ]);
      }
      if (url.includes("/api/v1/campus-services/academics")) {
        return jsonResponse({
          status: "ok",
          fetched_at: "2026-04-01T09:00:00Z",
          official_portal_url: "https://1.tongji.edu.cn",
          data: {
            credits: { gpa: "4.72", earned_credits: "120" },
            grades: [{ course_name: "编译原理", semester: "2025秋", credit: "3", score: "96", grade_point: "5.0" }],
          },
          notice: null,
        });
      }
      if (url.includes("/api/v1/campus-services/yourtj/courses")) {
        return jsonResponse({
          status: "ok",
          fetched_at: "2026-04-01T09:00:00Z",
          official_portal_url: "https://f.yourtj.de",
          notice: "数据源自 YourTJ 学生社区 f.yourtj.de，仅供选课参考",
          data: {
            items: [{ title: "数据结构", teacher: "李教授", rating: "4.9", review_count: 35 }],
          },
        });
      }
      return jsonResponse({
        status: "login_required",
        fetched_at: "2026-04-01T09:00:00Z",
        official_portal_url: "https://1.tongji.edu.cn",
        data: null,
        notice: "请先完成同济统一身份认证",
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    const router = buildRouter(true);
    await router.push("/portal");
    await router.isReady();

    const wrapper = mount(PortalView, { global: { plugins: [router] } });
    await flushPromises();

    // 1. Focus strip & login_required gate (zero unauthenticated 401 calls on mount)
    expect(wrapper.text()).toContain("第 8 教学周");
    expect(wrapper.text()).toContain("连接同济统一认证");
    const calledUrls = fetchMock.mock.calls.map((c) => String(c[0]));
    expect(calledUrls.some((u) => u.includes("/api/v1/campus-services/today"))).toBe(false);
    expect(calledUrls.some((u) => u.includes("/api/v1/campus-services/timetable"))).toBe(false);

    // Authenticate session before accessing personal academics tab
    const rawUserId = "00000000-0000-4000-8000-000000000001";
    expect(isUserId(rawUserId)).toBe(true);
    if (isUserId(rawUserId)) {
      useAuthStore().authStatus.value = {
        appAuthenticated: true,
        user: {
          userId: rawUserId,
          displayName: "测试同学",
          roles: ["user"],
        },
        cliInstalled: true,
        sites: {
          jw: "authenticated",
          canvas: "authenticated",
          space: "unverified",
          card: "unverified",
        },
        checkedAt: "2026-04-01T09:00:00Z",
      };
    }

    // 2. Academics tab: grades blurred by default, unblurred on toggle
    const academicsTab = wrapper
      .findAll("button[role='tab']")
      .find((b) => b.text().includes("学业与成绩"));
    await academicsTab?.trigger("click");
    await flushPromises();

    const gpaCell = wrapper.find("[data-testid='gpa-value']");
    expect(gpaCell.classes()).toContain("privacy-blur");
    expect(wrapper.find("[data-testid='grade-score-cell']").classes()).toContain("privacy-blur");

    await wrapper.find("[data-testid='toggle-grade-privacy']").trigger("click");
    expect(wrapper.find("[data-testid='gpa-value']").classes()).not.toContain("privacy-blur");

    // 3. YourTJ tab: explicit community attribution
    const yourtjTab = wrapper
      .findAll("button[role='tab']")
      .find((b) => b.text().includes("评课与百科"));
    await yourtjTab?.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("社区经验 · YourTJ");

    const sampleChip = wrapper.findAll("button").find((b) => b.text().trim() === "数据结构");
    await sampleChip?.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("李教授");

    // 4. Announcements tab: BR-09 pending_change badge + ask assistant redirect
    const annTab = wrapper
      .findAll("button[role='tab']")
      .find((b) => b.text().includes("校内讲座与公告"));
    await annTab?.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("地点待核实");
    expect(wrapper.text()).toContain("公告有更新，地点待核实");

    const askBtn = wrapper.findAll("button").find((b) => b.text().includes("就此公告问助手"));
    await askBtn?.trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/chat");
    expect(String(router.currentRoute.value.query["q"])).toContain("周五人工智能前沿学术讲座");

    wrapper.unmount();
  });
});
