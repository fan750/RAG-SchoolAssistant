import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import AssistantProse from "../src/components/AssistantProse.vue";
import { useAuthStore } from "../src/composables/useAuthStore";
import { isUserId } from "../src/types/domain";
import { parseInlineMarkdown, parseMarkdownBlocks } from "../src/utils/markdownLite";
import ChatView from "../src/views/ChatView.vue";
import HudWorkbenchView from "../src/views/HudWorkbenchView.vue";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function seedSignedInUser(): void {
  const uid = "00000000-0000-4000-8000-000000000099";
  if (!isUserId(uid)) throw new Error("Invalid test user ID");
  useAuthStore().authStatus.value = {
    appAuthenticated: true,
    user: { userId: uid, displayName: "同济测试同学", roles: ["user"] },
    cliInstalled: true,
    sites: { jw: "authenticated", canvas: "authenticated", space: "ok", card: "authenticated" },
    checkedAt: "2026-04-09T09:00:00Z",
  };
}

describe("Markdown AST parser, AssistantProse & IME Enter composition guard", () => {
  beforeEach(() => {
    useAuthStore().resetForTests();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    useAuthStore().resetForTests();
  });

  it("parses headings, bold, inline code, safe links, lists, blockquotes, and fenced code while rejecting javascript: links", () => {
    const sample = [
      "## 今日安排",
      "",
      "请查看 **图书馆** 官网 [同济图书馆](https://lib.tongji.edu.cn) 或使用 `tongji jw timetable`。",
      "忽略危险链接 [点我](javascript:alert(1))。",
      "",
      "- 08:00 操作系统",
      "- 13:30 软件工程",
      "",
      "1. 先提交 Canvas 作业",
      "2. 再核对一卡通余额",
      "",
      "> 嘉定班车请提前 10 分钟候车",
      "",
      "```bash",
      "tongji canvas todo --json",
      "```",
    ].join("\n");

    const blocks = parseMarkdownBlocks(sample);
    expect(blocks.map((b) => b.kind)).toEqual([
      "heading",
      "paragraph",
      "ul",
      "ol",
      "blockquote",
      "code",
    ]);

    const unsafeSpans = parseInlineMarkdown("[bad](javascript:alert(1))");
    expect(unsafeSpans.some((s) => s.kind === "link")).toBe(false);

    const wrapper = mount(AssistantProse, { props: { content: sample } });
    expect(wrapper.find("h3").text()).toBe("今日安排");
    expect(wrapper.find("strong").text()).toBe("图书馆");
    expect(wrapper.find("a").attributes("href")).toBe("https://lib.tongji.edu.cn");
    expect(wrapper.findAll("ul li")).toHaveLength(2);
    expect(wrapper.findAll("ol li")).toHaveLength(2);
    expect(wrapper.find("blockquote").text()).toContain("嘉定班车");
    expect(wrapper.find("pre code").text()).toContain("tongji canvas todo --json");
    wrapper.unmount();
  });

  it("blocks Enter submission during Chinese IME composition in both ChatView and HudWorkbenchView", async () => {
    seedSignedInUser();

    let createConversationCalls = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.includes("/api/v1/hud/student-board")) {
        return jsonResponse({
          generated_at: "2026-04-09T09:00:00Z",
          is_demo_data: false,
          auth_state: {
            authenticated: true,
            tongji_connected: true,
            user_name: "同济测试同学",
            sites: { jw: "authenticated", canvas: "authenticated", card: "authenticated", space: "ok" },
          },
          current_or_next_class: {
            state: "done_today",
            course_name: "今日无课",
            status_label: "今日无课",
            time_range: "",
            room: "",
            section_label: "",
            campus: "",
            progress_percent: 0,
          },
          week_timetable: {
            semester_label: "2025-2026学年第二学期",
            week_number: 15,
            week_mode: "this",
            today_weekday: 3,
            courses: [],
          },
          canvas_todos: {
            status: "ok",
            total_pending: 0,
            overdue_count: 0,
            official_url: "https://canvas.tongji.edu.cn/",
            items: [],
          },
          card_balance: {
            status: "ok",
            balance_text: "¥ 60.00",
            subtitle: "正常",
            official_url: "https://yikatong.tongji.edu.cn/",
          },
          dorm_balance: {
            status: "unconfigured",
            electricity_text: "--",
            water_text: "--",
            room_label: "未绑定寝室",
            notice: null,
          },
          yourtj_hot: {
            status: "ok",
            official_url: "https://f.yourtj.de/?sort=hot",
            items: [],
          },
        });
      }
      if (url.endsWith("/api/v1/conversations") && method === "GET") {
        return jsonResponse({ items: [] });
      }
      if (url.endsWith("/api/v1/conversations") && method === "POST") {
        createConversationCalls += 1;
        return jsonResponse({
          conversation_id: "00000000-0000-4000-8000-000000000801",
          scene_filter: null,
          created_at: "2026-04-09T09:00:00Z",
          turn_count: 0,
        });
      }
      return jsonResponse({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    // 1. Standalone ChatView composer ignores Enter when isComposing === true
    const chatRouter = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: "/chat", component: ChatView }],
    });
    await chatRouter.push("/chat");
    await chatRouter.isReady();

    const chatWrapper = mount(ChatView, {
      global: { plugins: [chatRouter], stubs: { Teleport: true } },
    });
    await flushPromises();

    const chatInput = chatWrapper.find("textarea");
    await chatInput.setValue("tongji");
    const composingEvt = new KeyboardEvent("keydown", {
      key: "Enter",
      isComposing: true,
      bubbles: true,
      cancelable: true,
    });
    chatInput.element.dispatchEvent(composingEvt);
    await flushPromises();
    expect(createConversationCalls).toBe(0);
    chatWrapper.unmount();

    // 2. Docked HudWorkbenchView composer ignores Enter when isComposing === true and jumps to /chat
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: "/workbench", component: HudWorkbenchView },
        { path: "/chat", component: { template: "<div data-testid='chat-route'>chat</div>" } },
        { path: "/settings", component: { template: "<div>settings</div>" } },
      ],
    });
    await router.push("/workbench");
    await router.isReady();

    const wbWrapper = mount(HudWorkbenchView, {
      global: { plugins: [router], stubs: { Teleport: true } },
    });
    await flushPromises();

    const wbInput = wbWrapper.find("[data-testid='workbench-composer-input']");
    await wbInput.setValue("ke'biao");
    wbInput.element.dispatchEvent(
      new KeyboardEvent("keydown", {
        key: "Enter",
        isComposing: true,
        bubbles: true,
        cancelable: true,
      }),
    );
    await flushPromises();
    expect(createConversationCalls).toBe(0);

    await wbWrapper.find("[data-testid='ai-open-fullscreen-btn']").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/chat");

    wbWrapper.unmount();
  });
});
