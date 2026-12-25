import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { isRecord } from "../src/api/guards";
import {
  type EventItemSummary,
  parseEvalBenchmarkRunResponse,
  parseEvalComparison,
  parseEventSubscriptionMutation,
  parseKnowledgeExpirySweep,
  parseModerationTicket,
  parseMyEventSubscription,
  parseQualityMetrics,
  parseSeedEvalDatasetResult,
  parseUpdatedCampusEvent,
  parseVenueItem,
  parseVenueNavigation,
} from "../src/api/ops_and_events";
import OpsQualityAndEvalPanel from "../src/components/admin/OpsQualityAndEvalPanel.vue";
import EventDiscoveryAndSubPanel from "../src/components/events/EventDiscoveryAndSubPanel.vue";
import { useAuthStore } from "../src/composables/useAuthStore";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("ops_and_events boundary parsers", () => {
  it("parses valid QualityMetrics and rejects malformed payloads", () => {
    const valid = parseQualityMetrics({
      period_type: "daily",
      period_date: "2026-12-25",
      refreshed_at: "2026-12-25T08:00:00Z",
      total_questions: 42,
      refusal_rate: "0.1429",
      citation_coverage: 0.9286,
      helpful_rate: 0.881,
      by_scene: [
        {
          scene: "lecture",
          question_count: 18,
          refusal_rate: 0.0556,
          citation_coverage: 0.9444,
          helpful_rate: 0.9,
        },
      ],
      top_unanswered: [
        {
          question: "嘉定校区游泳馆寒假开放吗？",
          count: 4,
          scene: "venue",
          result_type: "refused",
        },
      ],
    });
    expect(valid.ok).toBe(true);
    if (valid.ok) {
      expect(valid.value.periodType).toBe("daily");
      expect(valid.value.totalQuestions).toBe(42);
      expect(valid.value.refusalRate).toBeCloseTo(0.1429, 4);
      expect(valid.value.byScene).toHaveLength(1);
      expect(valid.value.topUnanswered[0]?.question).toBe("嘉定校区游泳馆寒假开放吗？");
      expect(valid.value.topUnanswered[0]?.resultType).toBe("refused");
    }

    const badPeriod = parseQualityMetrics({
      period_type: "monthly",
      total_questions: 10,
      refusal_rate: 0.1,
      citation_coverage: 0.9,
      helpful_rate: 0.8,
    });
    expect(badPeriod.ok).toBe(false);

    const badNumbers = parseQualityMetrics({
      period_type: "daily",
      total_questions: "not-a-number",
      refusal_rate: 0.1,
      citation_coverage: 0.9,
      helpful_rate: 0.8,
    });
    expect(badNumbers.ok).toBe(false);
  });

  it("parses seedEvalDataset, eval runs, and 3-mode comparison payloads", () => {
    const seeded = parseSeedEvalDatasetResult({
      dataset_version: "tongji-eval-v1",
      cases_created: 50,
      cases_updated: 0,
      total_cases: 50,
      kb_entries_created: 8,
      kb_chunks_created: 24,
    });
    expect(seeded.ok).toBe(true);
    if (seeded.ok) {
      expect(seeded.value.totalCases).toBe(50);
      expect(seeded.value.insertedCount).toBe(50);
      expect(seeded.value.knowledgeEntriesSeeded).toBe(8);
      expect(seeded.value.knowledgeChunksSeeded).toBe(24);
    }
    expect(parseSeedEvalDatasetResult({ dataset_version: "tongji-eval-v1" }).ok).toBe(false);

    const compareRes = parseEvalComparison({
      dataset_version: "tongji-eval-v1",
      modes: {
        keyword: {
          run_id: "run-k",
          retrieval_mode: "keyword",
          total_cases: 50,
          passed_cases: 36,
          hit_rate: 0.72,
          citation_accuracy: 0.84,
          refusal_accuracy: 0.9,
          avg_latency_ms: 14.2,
          p95_latency_ms: 28.4,
        },
        vector: {
          run_id: "run-v",
          retrieval_mode: "vector",
          total_cases: 50,
          passed_cases: 39,
          hit_rate: 0.78,
          citation_accuracy: 0.86,
          refusal_accuracy: 0.92,
          avg_latency_ms: 22.1,
          p95_latency_ms: 41.0,
        },
        hybrid: {
          run_id: "run-h",
          retrieval_mode: "hybrid",
          total_cases: 50,
          passed_cases: 46,
          hit_rate: 0.92,
          citation_accuracy: 0.96,
          refusal_accuracy: 0.98,
          avg_latency_ms: 25.4,
          p95_latency_ms: 46.8,
        },
      },
      deltas: {
        hybrid_vs_keyword_hit_delta: 0.2,
        hybrid_vs_vector_hit_delta: 0.14,
      },
    });
    expect(compareRes.ok).toBe(true);
    if (compareRes.ok) {
      expect(compareRes.value.orderedRuns.map((r) => r.retrievalMode)).toEqual([
        "keyword",
        "vector",
        "hybrid",
      ]);
      expect(compareRes.value.deltas.hybridVsKeywordHitDelta).toBeCloseTo(0.2, 4);
      expect(compareRes.value.deltas.hybridVsVectorHitDelta).toBeCloseTo(0.14, 4);
      expect(compareRes.value.deltas.hybridVsKeywordCitationDelta).toBeCloseTo(0.12, 4);
    }

    const runPayload = parseEvalBenchmarkRunResponse({
      dataset_version: "tongji-eval-v1",
      runs: [
        {
          run_id: "run-1",
          retrieval_mode: "hybrid",
          total_cases: 50,
          passed_cases: 46,
          hit_rate: 0.92,
          citation_accuracy: 0.96,
          refusal_accuracy: 0.98,
          p95_latency_ms: 44.2,
        },
      ],
    });
    expect(runPayload.ok).toBe(true);
    expect(
      parseEvalBenchmarkRunResponse({
        dataset_version: "tongji-eval-v1",
        runs: [{ retrieval_mode: "invalid_mode", hit_rate: 0.5 }],
      }).ok,
    ).toBe(false);
  });

  it("parses moderation tickets, expiry sweep, subscriptions, venues, and D-3 navigation", () => {
    const ticket = parseModerationTicket({
      id: "00000000-0000-4000-8000-000000000701",
      turn_id: "00000000-0000-4000-8000-000000000702",
      block_reason: "sensitive_keyword",
      restricted_content: "被拦截测试文本",
      status: "pending",
      handler_user_id: null,
      handled_at: null,
      resolution: null,
      question_preview: "敏感测试提问",
    });
    expect(ticket.ok).toBe(true);
    if (ticket.ok) {
      expect(ticket.value.status).toBe("pending");
      expect(ticket.value.questionPreview).toBe("敏感测试提问");
    }
    expect(
      parseModerationTicket({
        id: "t1",
        turn_id: "turn1",
        block_reason: "x",
        restricted_content: "y",
        status: "unknown_status",
      }).ok,
    ).toBe(false);

    const expiry = parseKnowledgeExpirySweep({
      scanned_count: 15,
      expired_count: 2,
      expired_entry_ids: ["e-1", "e-2"],
    });
    expect(expiry.ok).toBe(true);
    if (expiry.ok) {
      expect(expiry.value.expiredCount).toBe(2);
    }

    const sub = parseMyEventSubscription({
      subscription_id: "sub-1",
      event_id: "ev-1",
      title: "同济人工智能讲座",
      starts_at: "2026-12-28T14:00:00Z",
      location_text: "四平路校区衷和楼报告厅",
      status: "active",
      notifications: [
        {
          notification_id: "notif-1",
          trigger_reason: "event_updated",
          delivery_status: "sent",
          sent_at: "2026-12-25T10:00:00Z",
        },
      ],
    });
    expect(sub.ok).toBe(true);

    const subMut = parseEventSubscriptionMutation({
      subscription_id: "sub-1",
      event_id: "ev-1",
      status: "cancelled",
    });
    expect(subMut.ok).toBe(true);

    const updatedEv = parseUpdatedCampusEvent({
      event_id: "ev-1",
      title: "同济人工智能讲座（更新）",
      event_type: "lecture",
      starts_at: "2026-12-28T14:00:00Z",
      valid_until: "2026-12-29T14:00:00Z",
      location_text: "嘉定校区济事楼 417",
      notified_subscribers: 5,
    });
    expect(updatedEv.ok).toBe(true);
    if (updatedEv.ok) {
      expect(updatedEv.value.notifiedSubscribers).toBe(5);
    }

    const venue = parseVenueItem({
      id: "v-1",
      name: "衷和楼报告厅",
      campus: "四平路校区",
      address: "上海市杨浦区四平路1239号",
      latitude: "31.2831",
      longitude: "121.5015",
    });
    expect(venue.ok).toBe(true);
    if (venue.ok) {
      expect(venue.value.latitude).toBeCloseTo(31.2831, 4);
    }

    const navOk = parseVenueNavigation({
      venue_id: "v-1",
      name: "衷和楼报告厅",
      campus: "四平路校区",
      address: "四平路1239号",
      latitude: 31.2831,
      longitude: 121.5015,
      map_status: "ok",
      map_url: "https://www.openstreetmap.org/?mlat=31.2831&mlon=121.5015",
      fallback_directions: "地铁10号线同济大学站5号口出站步行6分钟",
    });
    expect(navOk.ok).toBe(true);
    if (navOk.ok) {
      expect(navOk.value.mapStatus).toBe("ok");
      if (navOk.value.mapStatus === "ok") {
        expect(navOk.value.mapUrl).toContain("openstreetmap.org");
      }
    }

    // map_status="ok" without map_url must fail boundary validation
    expect(
      parseVenueNavigation({
        venue_id: "v-1",
        name: "衷和楼报告厅",
        campus: "四平路校区",
        address: "四平路1239号",
        map_status: "ok",
        map_url: null,
        fallback_directions: "步行指南",
      }).ok,
    ).toBe(false);

    const navDegraded = parseVenueNavigation({
      venue_id: "v-2",
      name: "济事楼 417",
      campus: "嘉定校区",
      address: "嘉定区曹安公路4800号",
      latitude: null,
      longitude: null,
      map_status: "degraded",
      map_url: null,
      fallback_directions: "乘坐北安跨线或11号线至昌吉东路站换乘短驳车至嘉定校区南门，步行至济事楼4楼417室。",
    });
    expect(navDegraded.ok).toBe(true);
    if (navDegraded.ok) {
      expect(navDegraded.value.mapStatus).toBe("degraded");
      expect(navDegraded.value.mapUrl).toBeNull();
    }
  });
});

describe("OpsQualityAndEvalPanel", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders KPI metrics, switches period, triggers UC-10 expiry sweep, runs 3-mode eval comparison, and resolves moderation tickets", async () => {
    const ticketId = "00000000-0000-4000-8000-000000000801";
    const called: string[] = [];
    let resolvedPayload: Record<string, unknown> | null = null;

    const comparisonPayload = {
      dataset_version: "tongji-eval-v1",
      modes: {
        keyword: {
          run_id: "run-k",
          dataset_version: "tongji-eval-v1",
          retrieval_mode: "keyword",
          total_cases: 50,
          passed_cases: 34,
          hit_rate: 0.68,
          citation_accuracy: 0.82,
          refusal_accuracy: 0.9,
          avg_latency_ms: 12.0,
          p95_latency_ms: 24.5,
        },
        vector: {
          run_id: "run-v",
          dataset_version: "tongji-eval-v1",
          retrieval_mode: "vector",
          total_cases: 50,
          passed_cases: 38,
          hit_rate: 0.76,
          citation_accuracy: 0.85,
          refusal_accuracy: 0.92,
          avg_latency_ms: 20.5,
          p95_latency_ms: 39.0,
        },
        hybrid: {
          run_id: "run-h",
          dataset_version: "tongji-eval-v1",
          retrieval_mode: "hybrid",
          total_cases: 50,
          passed_cases: 46,
          hit_rate: 0.92,
          citation_accuracy: 0.96,
          refusal_accuracy: 0.98,
          avg_latency_ms: 23.8,
          p95_latency_ms: 45.2,
        },
      },
      deltas: {
        hybrid_vs_keyword_hit_delta: 0.24,
        hybrid_vs_vector_hit_delta: 0.16,
      },
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      called.push(`${method} ${url}`);

      if (url.includes("/api/v1/admin/metrics/quality")) {
        const isWeekly = url.includes("period=weekly");
        return jsonResponse({
          period_type: isWeekly ? "weekly" : "daily",
          total_questions: isWeekly ? 128 : 36,
          refusal_rate: 0.1111,
          citation_coverage: 0.9444,
          helpful_rate: 0.8889,
          by_scene: [
            {
              scene: "lecture",
              question_count: isWeekly ? 60 : 20,
              refusal_rate: 0.05,
              citation_coverage: 0.95,
              helpful_rate: 0.92,
            },
          ],
          top_unanswered: [
            { question: "暑期校车末班车时间？", count: 3, scene: "daily" },
          ],
        });
      }

      if (url.includes("/api/v1/admin/entries/run-expiry") && method === "POST") {
        return jsonResponse({
          scanned_count: 18,
          expired_count: 3,
          expired_entry_ids: ["e-1", "e-2", "e-3"],
        });
      }

      if (url.includes("/api/v1/admin/eval/datasets/seed") && method === "POST") {
        return jsonResponse({
          dataset_version: "tongji-eval-v1",
          cases_created: 50,
          cases_updated: 0,
          total_cases: 50,
          kb_entries_created: 10,
          kb_chunks_created: 30,
        });
      }

      if (url.includes("/api/v1/admin/eval/runs/compare") && method === "GET") {
        return jsonResponse({
          dataset_version: "tongji-eval-v1",
          modes: {},
        });
      }

      if (url.endsWith("/api/v1/admin/eval/runs") && method === "POST") {
        return jsonResponse({
          dataset_version: "tongji-eval-v1",
          runs: [
            comparisonPayload.modes.keyword,
            comparisonPayload.modes.vector,
            comparisonPayload.modes.hybrid,
          ],
          comparison: comparisonPayload,
        });
      }

      if (url.includes("/api/v1/admin/moderation") && method === "GET") {
        return jsonResponse([
          {
            id: ticketId,
            turn_id: "00000000-0000-4000-8000-000000000802",
            block_reason: "policy_keyword",
            restricted_content: "触发敏感词复核的提问片段",
            status: "pending",
            handler_user_id: null,
            handled_at: null,
            resolution: null,
            question_preview: "原问题摘要示例",
          },
        ]);
      }

      if (url.includes(`/api/v1/admin/moderation/${ticketId}`) && method === "PATCH") {
        if (typeof init?.body === "string") {
          const parsed: unknown = JSON.parse(init.body);
          if (isRecord(parsed)) {
            resolvedPayload = parsed;
          }
        }
        return jsonResponse({
          id: ticketId,
          turn_id: "00000000-0000-4000-8000-000000000802",
          block_reason: "policy_keyword",
          restricted_content: "触发敏感词复核的提问片段",
          status: "approved",
          handler_user_id: "00000000-0000-4000-8000-000000000099",
          handled_at: "2026-12-25T09:00:00Z",
          resolution: "人工复核为正常校务咨询，予以放行",
          question_preview: "原问题摘要示例",
        });
      }

      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    const wrapper = mount(OpsQualityAndEvalPanel);
    await flushPromises();

    // 1. KPI metrics and scene breakdown rendered
    expect(wrapper.find("[data-testid='kpi-total-questions']").text()).toBe("36");
    expect(wrapper.find("[data-testid='kpi-citation-coverage']").text()).toBe("94.4%");
    expect(wrapper.text()).toContain("学术讲座");
    expect(wrapper.text()).toContain("暑期校车末班车时间？");

    // Switch to weekly metrics
    await wrapper.find("[data-testid='period-weekly']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='kpi-total-questions']").text()).toBe("128");

    // Trigger UC-10 expiry sweep
    await wrapper.find("[data-testid='run-expiry-sweep-btn']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='expiry-sweep-result']").text()).toContain("扫描 18 条");
    expect(wrapper.find("[data-testid='expiry-sweep-result']").text()).toContain("标记 3 条");

    // 2. Seed 50-question eval dataset + run 3-mode comparison
    await wrapper.find("[data-testid='seed-eval-btn']").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("共 50 题");

    await wrapper.find("[data-testid='run-eval-compare-btn']").trigger("click");
    await flushPromises();

    expect(wrapper.find("[data-testid='eval-mode-card-keyword']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='eval-mode-card-vector']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='eval-mode-card-hybrid']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='delta-hybrid-vs-keyword']").text()).toContain("+24.0%");
    expect(wrapper.find("[data-testid='delta-hybrid-vs-vector']").text()).toContain("+16.0%");
    // 4 metrics × 3 modes = 12 accessible progress bars
    expect(wrapper.findAll("[role='progressbar']")).toHaveLength(12);
    expect(wrapper.text()).toContain("45.2 ms");

    // 3. Resolve moderation ticket
    const input = wrapper.find(`[data-testid='moderation-input-${ticketId}']`);
    await input.setValue("人工复核为正常校务咨询，予以放行");
    await wrapper.find(`[data-testid='moderation-approve-${ticketId}']`).trigger("click");
    await flushPromises();

    expect(called.some((c) => c.startsWith(`PATCH /api/v1/admin/moderation/${ticketId}`))).toBe(
      true,
    );
    expect(resolvedPayload).toEqual({
      status: "approved",
      resolution: "人工复核为正常校务咨询，予以放行",
    });
    expect(wrapper.text()).toContain("已放行");
    expect(wrapper.text()).toContain("人工复核为正常校务咨询，予以放行");

    wrapper.unmount();
  });

  it("skips initial network fetches when autoLoad is false", async () => {
    const fetchMock = vi.fn(async () => jsonResponse({}));
    vi.stubGlobal("fetch", fetchMock);

    const wrapper = mount(OpsQualityAndEvalPanel, {
      props: { autoLoad: false },
    });
    await flushPromises();
    expect(fetchMock).not.toHaveBeenCalled();
    wrapper.unmount();
  });
});

describe("EventDiscoveryAndSubPanel", () => {
  const sampleEvents: readonly EventItemSummary[] = [
    {
      eventId: "00000000-0000-4000-8000-000000000901",
      organizerUserId: "00000000-0000-4000-8000-000000000099",
      venueId: "00000000-0000-4000-8000-000000000951",
      title: "同济大模型与校园知识库研讨会",
      eventType: "lecture",
      startsAt: "2026-12-28T14:00:00Z",
      validUntil: "2026-12-29T18:00:00Z",
      locationText: "嘉定校区济事楼 417",
      sourceUrl: "https://news.tongji.edu.cn/events/901",
    },
    {
      eventId: "00000000-0000-4000-8000-000000000902",
      organizerUserId: "00000000-0000-4000-8000-000000000088",
      venueId: "00000000-0000-4000-8000-000000000952",
      title: "同济程序设计校赛宣讲",
      eventType: "competition",
      startsAt: "2026-12-30T18:30:00Z",
      validUntil: "2026-12-31T21:00:00Z",
      locationText: "四平路校区衷和楼报告厅",
      sourceUrl: "https://news.tongji.edu.cn/events/902",
    },
  ];

  beforeEach(() => {
    useAuthStore().resetForTests();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("skips /events/subscriptions/me when unauthenticated and emits request-login", async () => {
    const calledUrls: string[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      calledUrls.push(url);
      if (url.endsWith("/api/v1/venues")) {
        return jsonResponse([]);
      }
      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    const wrapper = mount(EventDiscoveryAndSubPanel, {
      props: {
        authenticated: false,
        events: sampleEvents,
      },
    });
    await flushPromises();

    // Critical guard: zero 401 requests to /subscriptions/me
    expect(calledUrls.some((u) => u.includes("/subscriptions/me"))).toBe(false);
    expect(wrapper.text()).toContain("同济大模型与校园知识库研讨会");

    await wrapper.find("[data-testid='login-for-subs-btn']").trigger("click");
    expect(wrapper.emitted("request-login")).toHaveLength(1);

    wrapper.unmount();
  });

  it("toggles subscriptions, displays change notifications, renders D-3 degraded & ok venue navigation, and supports owner edit", async () => {
    const event1Id = "00000000-0000-4000-8000-000000000901";
    const event2Id = "00000000-0000-4000-8000-000000000902";
    const venue1Id = "00000000-0000-4000-8000-000000000951";
    const venue2Id = "00000000-0000-4000-8000-000000000952";
    const ownerId = "00000000-0000-4000-8000-000000000099";

    const called: string[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      called.push(`${method} ${url}`);

      if (url.endsWith("/api/v1/venues")) {
        return jsonResponse([
          {
            id: venue1Id,
            name: "济事楼 417",
            campus: "嘉定校区",
            address: "曹安公路4800号济事楼4楼",
            latitude: null,
            longitude: null,
          },
          {
            id: venue2Id,
            name: "衷和楼报告厅",
            campus: "四平路校区",
            address: "四平路1239号衷和楼一楼",
            latitude: 31.2831,
            longitude: 121.5015,
          },
        ]);
      }

      if (url.endsWith("/api/v1/events/subscriptions/me")) {
        return jsonResponse([
          {
            subscription_id: "sub-902",
            event_id: event2Id,
            title: "同济程序设计校赛宣讲",
            starts_at: "2026-12-30T18:30:00Z",
            location_text: "四平路校区衷和楼报告厅",
            status: "active",
            notifications: [
              {
                notification_id: "notif-1",
                trigger_reason: "event_updated",
                delivery_status: "sent",
                sent_at: "2026-12-25T10:30:00Z",
              },
            ],
          },
        ]);
      }

      if (url.endsWith(`/api/v1/events/${event1Id}/subscriptions`) && method === "POST") {
        return jsonResponse(
          {
            subscription_id: "sub-901",
            event_id: event1Id,
            status: "active",
            created_at: "2026-12-25T11:00:00Z",
          },
          201,
        );
      }

      if (url.endsWith(`/api/v1/events/${event1Id}/subscriptions`) && method === "DELETE") {
        return jsonResponse({
          subscription_id: "sub-901",
          event_id: event1Id,
          status: "cancelled",
        });
      }

      if (url.includes(`/api/v1/venues/${venue1Id}/navigation`)) {
        return jsonResponse({
          venue_id: venue1Id,
          name: "济事楼 417",
          campus: "嘉定校区",
          address: "曹安公路4800号济事楼4楼",
          latitude: null,
          longitude: null,
          map_status: "degraded",
          map_url: null,
          fallback_directions: "地铁11号线昌吉东路站换乘校内短驳车至南门，步行至济事楼417室。",
        });
      }

      if (url.includes(`/api/v1/venues/${venue2Id}/navigation`)) {
        return jsonResponse({
          venue_id: venue2Id,
          name: "衷和楼报告厅",
          campus: "四平路校区",
          address: "四平路1239号衷和楼一楼",
          latitude: 31.2831,
          longitude: 121.5015,
          map_status: "ok",
          map_url: "https://www.openstreetmap.org/?mlat=31.2831&mlon=121.5015",
          fallback_directions: "地铁10号线同济大学站5号口出站步行6分钟至衷和楼。",
        });
      }

      if (url.endsWith(`/api/v1/events/${event1Id}`) && method === "PUT") {
        return jsonResponse({
          event_id: event1Id,
          organizer_user_id: ownerId,
          venue_id: venue1Id,
          title: "同济大模型与校园知识库研讨会（改址）",
          event_type: "lecture",
          starts_at: "2026-12-28T14:00:00Z",
          valid_until: "2026-12-29T18:00:00Z",
          location_text: "嘉定校区济事楼 434",
          notified_subscribers: 3,
        });
      }

      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    const wrapper = mount(EventDiscoveryAndSubPanel, {
      props: {
        authenticated: true,
        events: sampleEvents,
        currentUserId: ownerId,
      },
    });
    await flushPromises();

    // Active subscription + change-notification badge rendered
    expect(wrapper.find("[data-testid='active-subscriptions-strip']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='change-notification-badge']").text()).toContain("活动已更新");
    expect(wrapper.find("[data-testid='event-card-change-badge']").text()).toContain("活动变更通知");

    // Toggle subscribe -> unsubscribe on event 1
    const subBtn = wrapper.find(`[data-testid='toggle-sub-btn-${event1Id}']`);
    expect(subBtn.text()).toContain("订阅变更提醒");
    await subBtn.trigger("click");
    await flushPromises();
    expect(called).toContain(`POST /api/v1/events/${event1Id}/subscriptions`);
    expect(subBtn.text()).toContain("取消订阅");

    await subBtn.trigger("click");
    await flushPromises();
    expect(called).toContain(`DELETE /api/v1/events/${event1Id}/subscriptions`);
    expect(subBtn.text()).toContain("订阅变更提醒");

    // Open D-3 degraded venue navigation for venue 1
    await wrapper.find(`[data-testid='venue-nav-btn-${event1Id}']`).trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='venue-navigation-panel']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='venue-degraded-banner']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='venue-degraded-banner']").text()).toContain(
      "地铁11号线昌吉东路站换乘校内短驳车至南门",
    );
    expect(wrapper.find("[data-testid='venue-map-link']").exists()).toBe(false);

    // Open healthy map_status === "ok" navigation for venue 2
    await wrapper.find(`[data-testid='venue-nav-btn-${event2Id}']`).trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='venue-map-ok-box']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='venue-map-link']").attributes("href")).toContain(
      "openstreetmap.org",
    );

    // Owner edit button shown only for owned event 1, not event 2
    expect(wrapper.find(`[data-testid='edit-event-btn-${event1Id}']`).exists()).toBe(true);
    expect(wrapper.find(`[data-testid='edit-event-btn-${event2Id}']`).exists()).toBe(false);

    await wrapper.find(`[data-testid='edit-event-btn-${event1Id}']`).trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='owner-edit-form']").exists()).toBe(true);

    await wrapper.find(`#edit-location-${event1Id}`).setValue("嘉定校区济事楼 434");
    await wrapper.find("[data-testid='owner-edit-form']").trigger("submit");
    await flushPromises();

    expect(called).toContain(`PUT /api/v1/events/${event1Id}`);
    expect(wrapper.emitted("event-updated")).toHaveLength(1);
    expect(wrapper.text()).toContain("向 3 位订阅师生发送变更提醒");

    wrapper.unmount();
  });
});
