import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import App from "../src/App.vue";
import {
  parseHealthStatus,
  parsePublicEntryCard,
  parseUserProfile,
} from "../src/api/client";
import { buildRouter } from "../src/router";
import { formatOutcomeLabel, type TurnOutcome } from "../src/types/domain";

describe("Boundary parsers and BR-09 invariants", () => {
  it("parses valid health and user profile responses", () => {
    const health = parseHealthStatus({
      status: "ok",
      app_version: "0.1.0",
      database: "ok",
    });
    expect(health).toEqual({
      ok: true,
      value: { status: "ok", appVersion: "0.1.0", database: "ok" },
    });

    const profile = parseUserProfile({
      user_id: "00000000-0000-4000-8000-000000000001",
      display_name: "测试同学",
      roles: ["user", "kb_admin"],
    });
    expect(profile.ok).toBe(true);
    if (profile.ok) {
      expect(profile.value.roles).toEqual(["user", "kb_admin"]);
    }

    const badRole = parseUserProfile({
      user_id: "00000000-0000-4000-8000-000000000001",
      display_name: "非法角色",
      roles: ["custom_admin"],
    });
    expect(badRole.ok).toBe(false);
  });

  it("enforces BR-09 when location is pending_change", () => {
    const validPending = parsePublicEntryCard({
      entry_id: "00000000-0000-4000-8000-000000000010",
      title: "周五学术讲座",
      scene: "lecture",
      display_status: "pending_change",
      confirmed_time: "周五 14:00",
      confirmed_location: null,
      pending_fields: ["location"],
      pending_notice: "公告有更新，地点待核实",
      source_url: "https://example.edu/lectures/1",
      published_at: null,
      valid_until: null,
    });
    expect(validPending.ok).toBe(true);
    if (validPending.ok) {
      expect(validPending.value.kind).toBe("pending_change");
    }

    const leakedLocation = parsePublicEntryCard({
      entry_id: "00000000-0000-4000-8000-000000000010",
      title: "周五学术讲座",
      scene: "lecture",
      display_status: "pending_change",
      confirmed_time: "周五 14:00",
      confirmed_location: "旧地点 A",
      pending_fields: ["location"],
      pending_notice: "公告有更新，地点待核实",
      source_url: "https://example.edu/lectures/1",
    });
    expect(leakedLocation.ok).toBe(false);
  });
});

describe("TurnOutcome exhaustiveness and SPA router", () => {
  it("formats all five mutually exclusive TurnOutcome variants", () => {
    const samples: TurnOutcome[] = [
      { resultType: "complete", confirmedFacts: [{ factKey: "time", statement: "周五 14:00" }] },
      {
        resultType: "partial_missing",
        confirmedFacts: [{ factKey: "time", statement: "周五 14:00" }],
        unconfirmedItems: ["speaker"],
      },
      {
        resultType: "partial_pending_change",
        confirmedFacts: [{ factKey: "time", statement: "周五 14:00" }],
        pendingNotices: [
          {
            field: "location",
            notice: "公告有更新，地点待核实",
            sourceUrl: "https://example.edu/lectures/1",
          },
        ],
        unconfirmedItems: [],
      },
      {
        resultType: "pending_only",
        pendingNotices: [
          {
            field: "location",
            notice: "公告有更新，地点待核实",
            sourceUrl: "https://example.edu/lectures/1",
          },
        ],
      },
      { resultType: "refused", helpEntryUrl: "https://example.edu/help" },
    ];
    expect(samples.map(formatOutcomeLabel)).toEqual([
      "已完整查证",
      "部分事项已查证，其余暂未确认",
      "部分事项已查证，变更字段待核实",
      "公告有更新，相关字段待核实",
      "暂无有效依据，请通过求助入口咨询",
    ]);
  });

  it("navigates across /portal, /chat, /organizer, and /admin routes", async () => {
    const originalFetch = globalThis.fetch;
    globalThis.fetch = async (input: RequestInfo | URL): Promise<Response> => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.includes("/api/v1/auth/tongji/status")) {
        return new Response(
          JSON.stringify({
            app_authenticated: false,
            user: null,
            cli_installed: true,
            sites: { jw: "unverified", canvas: "unverified" },
            checked_at: "2026-12-25T00:00:00Z",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/v1/public/entries")) {
        return new Response(JSON.stringify([]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(
        JSON.stringify({
          status: "login_required",
          fetched_at: "2026-12-25T00:00:00Z",
          official_portal_url: "https://1.tongji.edu.cn",
          data: null,
          notice: null,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    };
    try {
      const router = buildRouter(true);
      await router.push("/portal");
      await router.isReady();
      const wrapper = mount(App, { global: { plugins: [router] } });
      expect(wrapper.text()).toContain("校园公开信息浏览");

      await router.push("/chat");
      expect(wrapper.text()).toContain("今天想查点什么？");

      await router.push("/organizer");
      expect(wrapper.text()).toContain("活动组织者管理");

      await router.push("/admin");
      expect(wrapper.text()).toContain("知识审核与系统治理");
      wrapper.unmount();
    } finally {
      globalThis.fetch = originalFetch;
    }
  });
});
