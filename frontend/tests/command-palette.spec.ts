import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent } from "vue";

import CommandPalette from "../src/components/CommandPalette.vue";
import QuickAskDrawer from "../src/components/QuickAskDrawer.vue";
import { useAuthStore } from "../src/composables/useAuthStore";
import { commandShortcutLabel } from "../src/composables/useHudTheme";
import { useCommandPalette } from "../src/composables/useCommandPalette";
import { buildRouter } from "../src/router";
import { isUserId } from "../src/types/domain";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function createControlledSseResponse(): {
  readonly response: Response;
  readonly push: (chunk: string) => void;
  readonly close: () => void;
} {
  const encoder = new TextEncoder();
  let streamController: ReadableStreamDefaultController<Uint8Array> | null = null;
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      streamController = controller;
    },
  });

  return {
    response: new Response(stream, {
      status: 200,
      headers: { "Content-Type": "text/event-stream" },
    }),
    push(chunk: string) {
      streamController?.enqueue(encoder.encode(chunk));
    },
    close() {
      streamController?.close();
    },
  };
}

function seedAuthenticatedUser(): void {
  const rawUserId = "00000000-0000-4000-8000-000000000088";
  if (!isUserId(rawUserId)) {
    throw new Error("Invalid test UUID");
  }
  const auth = useAuthStore();
  auth.authStatus.value = {
    appAuthenticated: true,
    user: {
      userId: rawUserId,
      displayName: "嘉定同学",
      roles: ["user"],
    },
    cliInstalled: true,
    sites: { jw: "authenticated", canvas: "authenticated", space: "ok", card: "ok" },
    checkedAt: "2026-04-01T10:00:00Z",
  };
}

function createPaletteHost(onNavigate: (path: string) => void) {
  return defineComponent({
    components: { CommandPalette, QuickAskDrawer },
    setup() {
      return { onNavigate };
    },
    template: `
      <div>
        <CommandPalette :on-navigate="onNavigate" />
        <QuickAskDrawer :on-navigate="onNavigate" />
      </div>
    `,
  });
}

describe("useCommandPalette & CommandPalette Spotlight", () => {
  beforeEach(() => {
    useCommandPalette().resetForTests();
    useAuthStore().resetForTests();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    useCommandPalette().resetForTests();
    useAuthStore().resetForTests();
  });

  it("toggles CommandPalette with Cmd+K / Ctrl+K, closes active overlay on Escape or backdrop click, and caps recentQueries at 6 unique items", async () => {
    const palette = useCommandPalette();
    const wrapper = mount(CommandPalette, {
      global: { stubs: { Teleport: true } },
    });

    expect(palette.isPaletteOpen.value).toBe(false);
    expect(wrapper.find("[data-testid='command-palette-dialog']").exists()).toBe(false);

    // Cmd+K opens palette and prevents default
    const metaK = new KeyboardEvent("keydown", { key: "k", metaKey: true, cancelable: true });
    window.dispatchEvent(metaK);
    await flushPromises();

    expect(metaK.defaultPrevented).toBe(true);
    expect(palette.isPaletteOpen.value).toBe(true);
    const dialog = wrapper.find("[data-testid='command-palette-dialog']");
    expect(dialog.exists()).toBe(true);
    expect(dialog.attributes("role")).toBe("dialog");
    expect(dialog.attributes("aria-modal")).toBe("true");
    expect(dialog.attributes("aria-label")).toBeTruthy();

    // Backdrop click closes palette
    await wrapper.find("[data-testid='command-palette-backdrop']").trigger("click");
    await flushPromises();
    expect(palette.isPaletteOpen.value).toBe(false);

    // Ctrl+K opens palette, Escape closes it
    const ctrlK = new KeyboardEvent("keydown", { key: "K", ctrlKey: true, cancelable: true });
    window.dispatchEvent(ctrlK);
    await flushPromises();
    expect(ctrlK.defaultPrevented).toBe(true);
    expect(palette.isPaletteOpen.value).toBe(true);

    const escEvent = new KeyboardEvent("keydown", { key: "Escape", cancelable: true });
    window.dispatchEvent(escEvent);
    await flushPromises();
    expect(escEvent.defaultPrevented).toBe(true);
    expect(palette.isPaletteOpen.value).toBe(false);

    // Second Ctrl+K opens then toggles closed
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "k", ctrlKey: true, cancelable: true }));
    await flushPromises();
    expect(palette.isPaletteOpen.value).toBe(true);
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "k", ctrlKey: true, cancelable: true }));
    await flushPromises();
    expect(palette.isPaletteOpen.value).toBe(false);

    // Escape closes QuickAskDrawer when palette is closed
    palette.openQuickAsk("测试问题", "来自校园驾驶舱快捷提问");
    expect(palette.isQuickAskOpen.value).toBe(true);
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", cancelable: true }));
    await flushPromises();
    expect(palette.isQuickAskOpen.value).toBe(false);

    // Recent queries cap at 6 unique entries with newest first
    const inputs = ["问题1", "问题2", "问题3", "问题4", "问题5", "问题6", "问题2", "问题7"];
    for (const q of inputs) {
      palette.recordQuery(q);
    }
    expect(palette.recentQueries.value).toEqual([
      "问题7",
      "问题2",
      "问题6",
      "问题5",
      "问题4",
      "问题3",
    ]);

    wrapper.unmount();

    // After unmount, shortcut listener is cleaned up
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "k", metaKey: true }));
    expect(palette.isPaletteOpen.value).toBe(false);
  });

  it("filters grouped commands, navigates via keyboard, and launches QuickAskDrawer from preset queries and free-text fallback", async () => {
    const palette = useCommandPalette();
    const navigatedPaths: string[] = [];
    const Host = createPaletteHost((path) => {
      navigatedPaths.push(path);
    });
    const wrapper = mount(Host, {
      global: { stubs: { Teleport: true } },
    });

    // Open via Cmd+K
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "k", metaKey: true, cancelable: true }));
    await flushPromises();

    // All three groups exist by default
    expect(wrapper.text()).toContain("页面");
    expect(wrapper.text()).toContain("常用查询");
    expect(wrapper.text()).toContain("快捷提问");

    // Clicking a preset campus query launches QuickAskDrawer with exact prefilled question
    await wrapper.find("[data-testid='palette-item-query-campus-shuttle']").trigger("click");
    await flushPromises();
    expect(palette.isPaletteOpen.value).toBe(false);
    expect(palette.isQuickAskOpen.value).toBe(true);
    expect(palette.quickAskDraft.value).toBe("嘉定到四平下一班校车几点？");
    expect(wrapper.find("[data-testid='quick-ask-context-banner']").text()).toContain("跨校区校车");

    // Close drawer via backdrop and open palette again
    await wrapper.find("[data-testid='quick-ask-backdrop']").trigger("click");
    await flushPromises();
    expect(palette.isQuickAskOpen.value).toBe(false);

    palette.openPalette();
    await flushPromises();

    expect(wrapper.text()).toContain(commandShortcutLabel);
    expect(wrapper.find("[data-testid='palette-item-nav-chat']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='palette-item-nav-admin']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='palette-item-nav-organizer']").exists()).toBe(false);
    seedAuthenticatedUser();
    const user = useAuthStore().authStatus.value?.user;
    if (!user) throw new Error("expected signed in user");
    const authStatus = useAuthStore().authStatus;
    if (!authStatus.value) throw new Error("expected authentication state");
    authStatus.value = { ...authStatus.value, user: { ...user, roles: ["organizer"] } };
    const searchInput = wrapper.find("[data-testid='command-palette-input']");
    await searchInput.setValue("活动发布");
    await flushPromises();

    // Free-text fallback sits at index 0, matched navigation item at index 1
    expect(wrapper.text()).toContain("问「活动发布」");
    expect(wrapper.find("[data-testid='palette-item-nav-organizer']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='palette-item-nav-portal']").exists()).toBe(false);

    await searchInput.trigger("keydown", { key: "ArrowDown" });
    await searchInput.trigger("keydown", { key: "Enter" });
    await flushPromises();

    expect(navigatedPaths).toEqual(["/organizer"]);
    expect(palette.isPaletteOpen.value).toBe(false);

    // Re-open and run custom free-text query with Enter -> launches QuickAskDrawer prefilled
    palette.openPalette();
    await flushPromises();

    const searchInput2 = wrapper.find("[data-testid='command-palette-input']");
    const customQuestion = "四平校区校医院周末几点开诊？";
    await searchInput2.setValue(customQuestion);
    await flushPromises();

    const freeTextOption = wrapper.find("[data-testid='palette-item-free-text-ask-ai']");
    expect(freeTextOption.exists()).toBe(true);
    expect(freeTextOption.text()).toContain(`问「${customQuestion}」`);

    await searchInput2.trigger("keydown", { key: "Enter" });
    await flushPromises();

    expect(palette.isPaletteOpen.value).toBe(false);
    expect(palette.isQuickAskOpen.value).toBe(true);
    expect(palette.quickAskDraft.value).toBe(customQuestion);
    expect(palette.recentQueries.value[0]).toBe(customQuestion);

    const drawer = wrapper.find("[data-testid='quick-ask-drawer']");
    expect(drawer.exists()).toBe(true);
    expect(wrapper.find("[data-testid='quick-ask-context-banner']").text()).toContain(
      "校园速查",
    );
    const drawerInputEl = wrapper.find("[data-testid='quick-ask-input']").element;
    expect(drawerInputEl instanceof HTMLTextAreaElement ? drawerInputEl.value : "").toBe(
      customQuestion,
    );

    wrapper.unmount();
  });
});

describe("QuickAskDrawer authentication guard & SSE streaming", () => {
  beforeEach(() => {
    useCommandPalette().resetForTests();
    useAuthStore().resetForTests();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    useCommandPalette().resetForTests();
    useAuthStore().resetForTests();
  });

  it("starts IAM on demand without sending the question while signed out", async () => {
    const fetchMock = vi.fn(() => Promise.resolve(jsonResponse({}, 401)));
    vi.stubGlobal("fetch", fetchMock);

    const palette = useCommandPalette();
    const auth = useAuthStore();
    palette.openQuickAsk("今天有什么课和截止作业？", "来自校园驾驶舱快捷提问");

    const wrapper = mount(QuickAskDrawer, {
      global: { stubs: { Teleport: true } },
    });
    await flushPromises();

    expect(wrapper.find("[data-testid='quick-ask-drawer']").attributes("role")).toBe("dialog");
    expect(wrapper.find("[data-testid='quick-ask-drawer']").attributes("aria-modal")).toBe("true");
    expect(wrapper.find("[data-testid='quick-ask-context-banner']").text()).toContain(
      "来自校园驾驶舱快捷提问",
    );
    expect(fetchMock).not.toHaveBeenCalled();

    // The sign-in action must not issue a conversation request.
    await wrapper.find("[data-testid='quick-ask-form']").trigger("submit");
    await flushPromises();
    expect(auth.authModalOpen.value).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/auth/tongji/login/start", expect.objectContaining({ method: "POST" }));
    auth.closeAuthModal();
    await wrapper.find("[data-testid='quick-ask-signin-btn']").trigger("click");
    await flushPromises();
    expect(auth.authModalOpen.value).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(palette.quickAskDraft.value).toBe("今天有什么课和截止作业？");

    // A draft can move to the full chat without auto-sending it.
    const fullChatLink = wrapper.find("[data-testid='quick-ask-full-chat-link']");
    expect(fullChatLink.text()).toContain("完整对话");
    expect(fullChatLink.attributes("href")).toContain("/chat");

    wrapper.unmount();
  });

  it("streams SSE stages and renders AssistantMessageCard answer when authenticated", async () => {
    seedAuthenticatedUser();
    const convId = "00000000-0000-4000-8000-000000000901";
    const turnId = "00000000-0000-4000-8000-000000000902";
    const answerId = "00000000-0000-4000-8000-000000000903";
    const chunkId = "00000000-0000-4000-8000-000000000904";

    const controlled = createControlledSseResponse();
    let capturedUseTongjiCli: unknown = null;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/v1/conversations") && init?.method === "POST") {
        return jsonResponse(
          { id: convId, scene_filter: null, created_at: "2026-04-01T10:00:00Z" },
          201,
        );
      }
      if (url.includes(`/api/v1/conversations/${convId}/turns`) && init?.method === "POST") {
        if (typeof init.body === "string") {
          const parsed: unknown = JSON.parse(init.body);
          if (typeof parsed === "object" && parsed !== null && "use_tongji_cli" in parsed) {
            capturedUseTongjiCli = parsed.use_tongji_cli;
          }
        }
        return controlled.response;
      }
      return jsonResponse({}, 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    const router = buildRouter(true);
    await router.push("/portal");
    await router.isReady();

    const palette = useCommandPalette();
    palette.openQuickAsk("嘉定到四平下一班校车几点？", "来自校园驾驶舱快捷提问");

    const wrapper = mount(QuickAskDrawer, {
      global: { plugins: [router], stubs: { Teleport: true } },
    });
    await flushPromises();

    // use_tongji_cli toggle defaults to true
    const cliToggle = wrapper.find("[data-testid='quick-ask-tongji-cli-toggle']");
    expect(cliToggle.attributes("role")).toBe("switch");
    expect(cliToggle.attributes("aria-checked")).toBe("true");

    // Trigger submit and step through live SSE stages
    await wrapper.find("[data-testid='quick-ask-form']").trigger("submit");
    await flushPromises();

    expect(capturedUseTongjiCli).toBe(true);

    controlled.push(`event: turn.started\ndata: ${JSON.stringify({ turn_id: turnId })}\n\n`);
    controlled.push(
      `event: tool.executed\ndata: ${JSON.stringify({
        tool_name: "life.shuttle",
        source_kind: "official_tongji",
        status: "ok",
        summary_text: "嘉定校区下一班发往四平的班车为 15:30",
        official_url: "https://1.tongji.edu.cn",
      })}\n\n`,
    );
    await flushPromises();
    expect(wrapper.find("[data-testid='quick-ask-stage-pill']").text()).toContain(
      "查询校园数据…",
    );

    controlled.push(`event: evidence.retrieved\ndata: ${JSON.stringify({ count: 2 })}\n\n`);
    await flushPromises();
    expect(wrapper.find("[data-testid='quick-ask-stage-pill']").text()).toContain(
      "核对校内资料…",
    );

    controlled.push(
      `event: answer.delta\ndata: ${JSON.stringify({ delta: "嘉定到四平下一班校车将于 15:30 发车。" })}\n\n`,
    );
    await flushPromises();
    expect(wrapper.find("[data-testid='quick-ask-stage-pill']").text()).toContain("整理回答…");

    controlled.push(
      `event: turn.completed\ndata: ${JSON.stringify({
        turn_id: turnId,
        answer_id: answerId,
        result_type: "complete",
        confirmed_facts: [
          { fact_key: "shuttle_time", statement: "嘉定校区发往四平路校区下一班校车为 15:30" },
        ],
        unconfirmed_items: [],
        pending_notices: [],
        citations: [
          {
            fact_key: "shuttle_time",
            chunk_id: chunkId,
            source_title: "同济大学两校区班车时刻表",
            excerpt: "工作日 15:30 由嘉定校区发往四平路校区。",
            source_url: "https://hq.tongji.edu.cn/shuttle",
            source_locator: "班车表第 4 行",
            source_status: "published",
          },
        ],
        repair_count: 0,
      })}\n\n`,
    );
    controlled.close();
    await flushPromises();

    // AssistantMessageCard rendered tool trace, answer text, confirmed fact, and citation
    expect(wrapper.text()).toContain("校方数据");
    expect(wrapper.text()).toContain("嘉定到四平下一班校车将于 15:30 发车。");
    expect(wrapper.text()).toContain("嘉定校区发往四平路校区下一班校车为 15:30");
    expect(wrapper.text()).toContain("同济大学两校区班车时刻表");
    expect(wrapper.text()).toContain("班车表第 4 行");

    // Clicking "完整对话" navigates to /chat and closes drawer
    await wrapper.find("[data-testid='quick-ask-full-chat-link']").trigger("click");
    await vi.waitFor(() => {
      expect(router.currentRoute.value.path).toBe("/chat");
    });
    expect(palette.isQuickAskOpen.value).toBe(false);
    expect(router.currentRoute.value.query.conversation).toBe(convId);

    wrapper.unmount();
  });

  it("supports toggling use_tongji_cli off and aborting an in-flight stream", async () => {
    seedAuthenticatedUser();
    const convId = "00000000-0000-4000-8000-000000000911";
    let capturedUseTongjiCli: unknown = null;
    let capturedSignal: AbortSignal | undefined;

    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/v1/conversations") && init?.method === "POST") {
        return Promise.resolve(
          jsonResponse(
            { id: convId, scene_filter: null, created_at: "2026-04-01T10:00:00Z" },
            201,
          ),
        );
      }
      if (url.includes(`/api/v1/conversations/${convId}/turns`) && init?.method === "POST") {
        capturedSignal = init.signal ?? undefined;
        if (typeof init.body === "string") {
          const parsed: unknown = JSON.parse(init.body);
          if (typeof parsed === "object" && parsed !== null && "use_tongji_cli" in parsed) {
            capturedUseTongjiCli = parsed.use_tongji_cli;
          }
        }
        return new Promise<Response>((_resolve, reject) => {
          init.signal?.addEventListener("abort", () => {
            reject(new DOMException("Aborted", "AbortError"));
          });
        });
      }
      return Promise.resolve(jsonResponse({}, 200));
    });
    vi.stubGlobal("fetch", fetchMock);

    const palette = useCommandPalette();
    palette.openQuickAsk("这周有哪些校园公告？", "来自校园驾驶舱快捷提问");

    const wrapper = mount(QuickAskDrawer, {
      global: { stubs: { Teleport: true } },
    });
    await flushPromises();

    const cliToggle = wrapper.find("[data-testid='quick-ask-tongji-cli-toggle']");
    await cliToggle.trigger("click");
    expect(
      wrapper.find("[data-testid='quick-ask-tongji-cli-toggle']").attributes("aria-checked"),
    ).toBe("false");

    await wrapper.find("[data-testid='quick-ask-form']").trigger("submit");
    await flushPromises();

    expect(capturedUseTongjiCli).toBe(false);
    expect(wrapper.find("[data-testid='quick-ask-stage-pill']").text()).toContain(
      "核对校内资料…",
    );

    await wrapper.find("[data-testid='quick-ask-stop-btn']").trigger("click");
    await flushPromises();

    expect(capturedSignal?.aborted).toBe(true);
    expect(wrapper.find("[data-testid='quick-ask-stage-pill']").text()).toContain("已停止生成");

    wrapper.unmount();
  });
});
