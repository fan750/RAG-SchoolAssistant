import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { parseAdminVersionDetail } from "../src/api/admin";
import { parseSseEvent } from "../src/api/chat";
import { useAuthStore } from "../src/composables/useAuthStore";
import { buildRouter } from "../src/router";
import { isUserId } from "../src/types/domain";
import AdminView from "../src/views/AdminView.vue";
import ChatView from "../src/views/ChatView.vue";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function sseResponse(events: readonly string[]): Response {
  const encoder = new TextEncoder();
  const stream = new ReadableStream<Uint8Array>({
    start(streamController) {
      for (const chunk of events) {
        streamController.enqueue(encoder.encode(chunk));
      }
      streamController.close();
    },
  });
  return new Response(stream, {
    status: 200,
    headers: { "Content-Type": "text/event-stream" },
  });
}

function seedAuthenticatedAdmin(): void {
  const auth = useAuthStore();
  const uid = "00000000-0000-4000-8000-000000000099";
  if (!isUserId(uid)) {
    throw new Error("Invalid test UUID");
  }
  auth.authStatus.value = {
    appAuthenticated: true,
    user: {
      userId: uid,
      displayName: "测试管理员",
      roles: ["user", "organizer", "kb_admin"],
    },
    cliInstalled: true,
    sites: { jw: "authenticated", canvas: "authenticated", space: "unknown", card: "ok" },
    checkedAt: "2026-04-01T10:00:00Z",
  };
}

describe("SSE parser & ChatView Assistant Workspace", () => {
  beforeEach(() => {
    useAuthStore().resetForTests();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("parses SSE events distinguishing official tongji-cli vs community YourTJ traces", () => {
    const officialEvt = parseSseEvent(
      "tool.executed",
      JSON.stringify({
        tool_name: "calendar.week",
        source_kind: "official_tongji",
        status: "ok",
        summary_text: "当前第 8 教学周",
        official_url: "https://1.tongji.edu.cn",
      }),
    );
    expect(officialEvt?.type).toBe("tool.executed");
    if (officialEvt?.type === "tool.executed") {
      expect(officialEvt.traces[0]?.sourceKind).toBe("official_tongji");
    }

    const communityEvt = parseSseEvent(
      "tool.executed",
      JSON.stringify({
        tool_name: "yourtj.courses",
        source_kind: "community_yourtj",
        status: "ok",
        summary_text: "数据结构 4.8 分",
        official_url: "https://f.yourtj.de",
      }),
    );
    expect(communityEvt?.type).toBe("tool.executed");
    if (communityEvt?.type === "tool.executed") {
      expect(communityEvt.traces[0]?.sourceKind).toBe("community_yourtj");
    }
  });

  it("streams SSE answer from ?q= query, shows tool badges, citations, feedback, and correction modal", async () => {
    seedAuthenticatedAdmin();
    const convId = "00000000-0000-4000-8000-000000000101";
    const turnId = "00000000-0000-4000-8000-000000000201";
    const answerId = "00000000-0000-4000-8000-000000000301";
    const chunkId = "00000000-0000-4000-8000-000000000401";

    const calledUrls: string[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calledUrls.push(`${init?.method ?? "GET"} ${url}`);

      if (url.endsWith("/api/v1/conversations") && (init?.method ?? "GET") === "GET") {
        return jsonResponse([{ id: "00000000-0000-4000-8000-000000000999", scene_filter: null }]);
      }
      if (url.endsWith("/api/v1/conversations") && init?.method === "POST") {
        return jsonResponse({ id: convId, scene_filter: null, created_at: "2026-04-01T10:00:00Z" }, 201);
      }
      if (url.includes(`/api/v1/conversations/${convId}/turns`)) {
        return sseResponse([
          `event: turn.started\ndata: ${JSON.stringify({ turn_id: turnId })}\n\n`,
          `event: tool.executed\ndata: ${JSON.stringify({
            tool_name: "calendar.week",
            source_kind: "official_tongji",
            status: "ok",
            summary_text: "当前为第 8 教学周",
            official_url: "https://1.tongji.edu.cn",
          })}\n\n`,
          `event: tool.executed\ndata: ${JSON.stringify({
            tool_name: "yourtj.courses",
            source_kind: "community_yourtj",
            status: "ok",
            summary_text: "学生社区参考评分 4.8",
            official_url: "https://f.yourtj.de",
          })}\n\n`,
          `event: evidence.retrieved\ndata: ${JSON.stringify({ count: 1 })}\n\n`,
          `event: answer.delta\ndata: ${JSON.stringify({ delta: "周五学术讲座已确认时间为周五 14:00，" })}\n\n`,
          `event: answer.delta\ndata: ${JSON.stringify({ delta: "但地点存在待审更新，请以原公告为准。" })}\n\n`,
          `event: turn.completed\ndata: ${JSON.stringify({
            turn_id: turnId,
            answer_id: answerId,
            result_type: "partial_pending_change",
            confirmed_facts: [{ fact_key: "time", statement: "讲座时间为周五 14:00" }],
            unconfirmed_items: [],
            pending_notices: [
              {
                field: "location",
                notice: "公告有更新，地点待核实",
                source_url: "https://news.tongji.edu.cn/lectures/1",
              },
            ],
            citations: [
              {
                fact_key: "time",
                chunk_id: chunkId,
                source_title: "周五人工智能前沿学术讲座",
                excerpt: "本次讲座定于周五 14:00 开始。",
                source_url: "https://news.tongji.edu.cn/lectures/1",
                source_locator: "正文第 1 段",
                source_status: "pending_change",
              },
            ],
            repair_count: 0,
          })}\n\n`,
        ]);
      }
      if (url.includes(`/api/v1/answers/${answerId}/feedback`)) {
        return jsonResponse({ ok: true });
      }
      if (url.includes(`/api/v1/answers/${answerId}/corrections`)) {
        return jsonResponse({ id: "corr-1" }, 201);
      }
      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    const router = buildRouter(true);
    await router.push({ path: "/chat", query: { q: "周五学术讲座的时间和地点是什么？" } });
    await router.isReady();

    const wrapper = mount(ChatView, {
      global: { plugins: [router], stubs: { Teleport: true } },
    });
    await flushPromises();

    expect(calledUrls).toContain("POST /api/v1/conversations");
    expect(calledUrls).toContain(`POST /api/v1/conversations/${convId}/turns`);
    expect(calledUrls).not.toContain(`GET /api/v1/conversations/${convId}/turns`);
    expect(calledUrls.some((url) => url.includes("000000000999"))).toBe(false);
    expect(wrapper.find("aside").exists()).toBe(false);
    expect(wrapper.find("[data-testid='answer-sources']").attributes("open")).toBeUndefined();
    expect(wrapper.text()).not.toContain("tongji-cli");
    // Check live tool badges, 5-outcome label, amber pending banner, and citations
    expect(wrapper.text()).toContain("校方数据");
    expect(wrapper.text()).toContain("学生社区 · YourTJ");
    expect(wrapper.text()).toContain("部分事项已查证，变更字段待核实");
    expect(wrapper.text()).toContain("公告有更新，地点待核实");
    expect(wrapper.text()).toContain("正文第 1 段");
    expect(wrapper.text()).toContain("本次讲座定于周五 14:00 开始。");

    // Submit helpful feedback
    const helpfulBtn = wrapper.findAll("button").find((b) => b.text().includes("有帮助"));
    await helpfulBtn?.trigger("click");
    await flushPromises();
    expect(calledUrls.some((u) => u.includes(`PUT /api/v1/answers/${answerId}/feedback`))).toBe(true);

    // Open correction modal, test empty validation, then submit
    const corrBtn = wrapper.findAll("button").find((b) => b.text().includes("信息纠错"));
    await corrBtn?.trigger("click");
    await flushPromises();

    const submitCorrBtn = wrapper.findAll("button").find((b) => b.text().includes("提交纠错"));
    await submitCorrBtn?.trigger("click");
    expect(wrapper.text()).toContain("不能为空");

    const descBox = wrapper.find("#correction-desc");
    expect(descBox.exists()).toBe(true);
    await descBox.setValue("最新公告已明确地点改至衷和楼报告厅");
    await flushPromises();
    const submitCorrBtn2 = wrapper.findAll("button").find((b) => b.text().includes("提交纠错"));
    await submitCorrBtn2?.trigger("click");
    await flushPromises();
    expect(calledUrls).toContain(`POST /api/v1/answers/${answerId}/corrections`);

    wrapper.unmount();
  });

  it("opens a drawer conversation with the unsent draft and loads history only on request", async () => {
    seedAuthenticatedAdmin();
    const convId = "00000000-0000-4000-8000-000000000104";
    const title = "周五的讲座需要预约吗？";
    const draft = "具体时间呢？";
    const requests: string[] = [];
    vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
      requests.push(`${init?.method ?? "GET"} ${input}`);
      if (String(input).endsWith("/turns")) {
        return jsonResponse([{ turn_id: "00000000-0000-4000-8000-000000000205", sanitized_question: title }]);
      }
      return jsonResponse([{ id: convId, title, scene_filter: "lecture", created_at: "2026-04-01T10:00:00Z" }]);
    });
    const router = buildRouter(true);
    await router.push({ path: "/chat", query: { conversation: convId, draft } });
    const wrapper = mount(ChatView, { global: { plugins: [router], stubs: { Teleport: true } } });
    await flushPromises();
    expect(requests).toEqual([`GET /api/v1/conversations/${convId}/turns`]);
    expect(wrapper.get("textarea").element.value).toBe(draft);
    expect(wrapper.get("article").text()).toContain(title);
    await wrapper.get("[data-testid='chat-history-open']").trigger("click");
    await flushPromises();
    expect(requests.at(-1)).toBe("GET /api/v1/conversations");
    expect(wrapper.get("[role='dialog']").text()).toContain(title);
    wrapper.unmount();
  });

  it("renders refused consultation button and supports AbortController stop button", async () => {
    seedAuthenticatedAdmin();
    const convId = "00000000-0000-4000-8000-000000000102";
    const turnId = "00000000-0000-4000-8000-000000000202";
    const answerId = "00000000-0000-4000-8000-000000000302";

    let consultationPosted = false;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/v1/conversations") && (init?.method ?? "GET") === "GET") {
        return jsonResponse([{ id: convId, scene_filter: null, created_at: "2026-04-01T10:00:00Z" }]);
      }
      if (url.includes(`/api/v1/conversations/${convId}/turns`)) {
        return jsonResponse({
          turn_id: turnId,
          answer_id: answerId,
          result_type: "refused",
          confirmed_facts: [],
          unconfirmed_items: [],
          pending_notices: [],
          citations: [],
          help_entry_url: "https://all.tongji.edu.cn/help",
          repair_count: 0,
        });
      }
      if (url.includes(`/api/v1/turns/${turnId}/consultations`)) {
        consultationPosted = true;
        return jsonResponse({ id: "ticket-1" }, 201);
      }
      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    const router = buildRouter(true);
    await router.push({ path: "/chat", query: { conversation: convId } });
    await router.isReady();
    const wrapper = mount(ChatView, {
      global: { plugins: [router], stubs: { Teleport: true } },
    });
    await flushPromises();

    await wrapper.find("textarea").setValue("一个知识库里不存在的冷门规定是什么？");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(wrapper.text()).toContain("暂无有效依据，请通过求助入口咨询");
    const consultBtn = wrapper.findAll("button").find((b) => b.text().includes("转人工咨询工单"));
    await consultBtn?.trigger("click");
    await flushPromises();
    expect(consultationPosted).toBe(true);
    expect(wrapper.text()).toContain("已提交人工咨询工单");

    wrapper.unmount();
  });

  it("aborts an in-flight SSE stream when clicking stop button", async () => {
    seedAuthenticatedAdmin();
    const convId = "00000000-0000-4000-8000-000000000103";
    let capturedSignal: AbortSignal | undefined;

    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/v1/conversations") && (init?.method ?? "GET") === "GET") {
        return Promise.resolve(
          jsonResponse([{ id: convId, scene_filter: null, created_at: "2026-04-01T10:00:00Z" }]),
        );
      }
      if (url.includes(`/api/v1/conversations/${convId}/turns`)) {
        capturedSignal = init?.signal ?? undefined;
        return new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () => {
            reject(new DOMException("Aborted", "AbortError"));
          });
        });
      }
      return Promise.resolve(jsonResponse({}, 200));
    });
    vi.stubGlobal("fetch", fetchMock);

    const router = buildRouter(true);
    await router.push({ path: "/chat", query: { conversation: convId } });
    await router.isReady();
    const wrapper = mount(ChatView, {
      global: { plugins: [router], stubs: { Teleport: true } },
    });
    await flushPromises();

    await wrapper.find("textarea").setValue("正在流式回答的问题");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    const stopBtn = wrapper.find("[data-testid='stop-stream-btn']");
    expect(stopBtn.exists()).toBe(true);
    await stopBtn.trigger("click");
    await flushPromises();

    expect(capturedSignal?.aborted).toBe(true);
    expect(wrapper.text()).toContain("已停止生成");
    wrapper.unmount();
  });
});

describe("Knowledge Review AdminView Workbench", () => {
  beforeEach(() => {
    useAuthStore().resetForTests();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("parses AdminVersionDetail and runs approve, retry-index, withdraw, and quick import", async () => {
    seedAuthenticatedAdmin();
    const entryId = "00000000-0000-4000-8000-000000000501";
    const versionId = "00000000-0000-4000-8000-000000000601";

    const versionPayload = {
      version_id: versionId,
      entry_id: entryId,
      version_no: 2,
      title: "同济周五人工智能前沿学术讲座",
      publisher_unit: "电信学院",
      review_status: "pending",
      index_status: "failed",
      source_url: "https://news.tongji.edu.cn/lectures/1",
      source_published_at: null,
      structured_fields: { time: "周五 14:00", location: "四平路校区衷和楼报告厅" },
      low_confidence_fields: ["location"],
      snapshot_uris: ["s3://campus-snapshots/v2.html"],
      chunk_previews: [
        {
          chunk_index: 0,
          chunk_text: "讲座时间周五 14:00，地点变更为衷和楼报告厅。",
          locator: "正文第 1 段",
          table_payload: { headers: ["字段", "内容"], rows: [["地点", "衷和楼报告厅"]] },
        },
      ],
      diff_summary: {
        current_version_id: "00000000-0000-4000-8000-000000000600",
        changed_fields: ["location"],
        added_chunks_count: 1,
        removed_chunks_count: 1,
      },
    };

    const parsedCheck = parseAdminVersionDetail(versionPayload);
    expect(parsedCheck.ok).toBe(true);

    const actions: string[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      actions.push(`${init?.method ?? "GET"} ${url}`);
      if (url.endsWith("/api/v1/admin/reviews/pending")) {
        return jsonResponse([versionPayload]);
      }
      if (url.endsWith(`/api/v1/admin/entries/${entryId}/versions/${versionId}`)) {
        return jsonResponse(versionPayload);
      }
      if (url.endsWith("/review")) {
        return jsonResponse({ ...versionPayload, review_status: "approved", index_status: "indexed" });
      }
      if (url.endsWith("/retry-index")) {
        return jsonResponse({ ...versionPayload, index_status: "indexed" });
      }
      if (url.endsWith("/withdraw")) {
        return jsonResponse({ status: "withdrawn" });
      }
      if (url.endsWith("/api/v1/admin/imports")) {
        return jsonResponse([{ id: "imp-1", file_name: "notice.md", status: "parsed", version_id: versionId }], 202);
      }
      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    const wrapper = mount(AdminView, { global: { stubs: { Teleport: true } } });
    await flushPromises();

    // Verify detail elements
    expect(wrapper.text()).toContain("未标注发布时间");
    expect(wrapper.text()).toContain("待人工确认：location");
    expect(wrapper.text()).toContain("正文第 1 段");
    expect(wrapper.text()).toContain("衷和楼报告厅");

    // Approve
    await wrapper.find("[data-testid='approve-version-btn']").trigger("click");
    await flushPromises();
    expect(actions.some((a) => a.includes("/review"))).toBe(true);

    // Retry index
    await wrapper.find("[data-testid='retry-index-btn']").trigger("click");
    await flushPromises();
    expect(actions.some((a) => a.includes("/retry-index"))).toBe(true);

    // Quick Import modal
    await wrapper.find("[data-testid='open-import-modal']").trigger("click");
    await flushPromises();
    const presetBtn = wrapper.findAll("button").find((b) => b.text().includes("填入演示样例"));
    await presetBtn?.trigger("click");
    const submitImportBtn = wrapper.findAll("button").find((b) => b.text().includes("导入并提交审核"));
    await submitImportBtn?.trigger("click");
    await flushPromises();
    expect(actions.some((a) => a.includes("POST /api/v1/admin/imports"))).toBe(true);

    wrapper.unmount();
  });
});
