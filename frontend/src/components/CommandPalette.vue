<script setup lang="ts">
import { computed, inject, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { routerKey } from "vue-router";

import { useCommandPalette } from "../composables/useCommandPalette";
import { captureActiveElement, restoreFocusSafely } from "../composables/useSlidingIndicator";
import HBadge from "./ui/HBadge.vue";
import MagpieIcon from "./ui/MagpieIcon.vue";

type CommandGroupId = "quick_ai" | "navigation" | "campus_queries";

type CommandIconId =
  | "sparkles"
  | "history"
  | "compass"
  | "chat"
  | "megaphone"
  | "shield"
  | "calendar"
  | "bus"
  | "hospital"
  | "graduation";

type CommandAction =
  | {
      readonly kind: "navigate";
      readonly path: string;
    }
  | {
      readonly kind: "quick_ask";
      readonly question: string;
      readonly contextLabel: string;
      readonly recordInHistory: boolean;
    };

interface PaletteCommandItem {
  readonly id: string;
  readonly group: CommandGroupId;
  readonly title: string;
  readonly subtitle: string;
  readonly badge: string;
  readonly icon: CommandIconId;
  readonly keywords: readonly string[];
  readonly action: CommandAction;
}

interface PaletteCommandGroup {
  readonly id: CommandGroupId;
  readonly label: string;
  readonly items: readonly (PaletteCommandItem & { readonly flatIndex: number })[];
}

const props = defineProps<{
  onNavigate?: ((path: string) => void) | undefined;
}>();

const palette = useCommandPalette();
const router = inject(routerKey, null);

const searchQuery = ref("");
const activeIndex = ref(0);
const searchInputRef = ref<HTMLInputElement | null>(null);
let teardownShortcut: (() => void) | null = null;
let previousFocusedEl: HTMLElement | null = null;

const GROUP_LABELS: Readonly<Record<CommandGroupId, string>> = {
  navigation: "校园页面导航",
  campus_queries: "高频校园查询",
  quick_ai: "AI 助手快捷提问",
};

const NAVIGATION_COMMANDS: readonly PaletteCommandItem[] = [
  {
    id: "nav-workbench",
    group: "navigation",
    title: "今日与课表",
    subtitle: "周课表、Canvas 待办、一卡通、水电、图书馆余座与空教室",
    badge: "/workbench",
    icon: "calendar",
    keywords: ["workbench", "首页", "主页", "课表", "作业", "座位", "空教室"],
    action: { kind: "navigate", path: "/workbench" },
  },
  {
    id: "nav-chat",
    group: "navigation",
    title: "AI 助手",
    subtitle: "多轮校园问答与 tongji-cli 实时查数",
    badge: "/chat",
    icon: "chat",
    keywords: ["chat", "ai", "助手", "问答", "对话", "rag"],
    action: { kind: "navigate", path: "/chat" },
  },
  {
    id: "nav-portal",
    group: "navigation",
    title: "校园百宝箱",
    subtitle: "1系统公告、培养方案与成绩、班车场馆、馆藏与办事",
    badge: "/portal",
    icon: "compass",
    keywords: ["portal", "百宝箱", "公告", "培养方案", "成绩", "馆藏", "办事"],
    action: { kind: "navigate", path: "/portal" },
  },
  {
    id: "nav-stats",
    group: "navigation",
    title: "统计",
    subtitle: "校历活跃热力图、每日负载与检索评测对比",
    badge: "/stats",
    icon: "graduation",
    keywords: ["stats", "统计", "热力图", "评测"],
    action: { kind: "navigate", path: "/stats" },
  },
  {
    id: "nav-settings",
    group: "navigation",
    title: "设置",
    subtitle: "统一身份认证、宿舍水电绑定、边栏浮窗与外观",
    badge: "/settings",
    icon: "compass",
    keywords: ["settings", "设置", "登录", "宿舍", "水电", "主题", "光效"],
    action: { kind: "navigate", path: "/settings" },
  },
  {
    id: "nav-organizer",
    group: "navigation",
    title: "活动与讲座",
    subtitle: "发布校内讲座、竞赛与社团活动",
    badge: "/organizer",
    icon: "megaphone",
    keywords: ["organizer", "活动发布", "活动", "发布", "讲座", "社团", "组织者"],
    action: { kind: "navigate", path: "/organizer" },
  },
  {
    id: "nav-admin",
    group: "navigation",
    title: "知识库治理",
    subtitle: "知识审核切版、检索评测与质量看板",
    badge: "/admin",
    icon: "shield",
    keywords: ["admin", "管理", "运营", "审核", "知识库", "评测"],
    action: { kind: "navigate", path: "/admin" },
  },
] as const;

const CAMPUS_QUERY_COMMANDS: readonly PaletteCommandItem[] = [
  {
    id: "query-today-agenda",
    group: "campus_queries",
    title: "今天有什么课和截止作业？",
    subtitle: "联动 1系统课表与 Canvas 待办",
    badge: "日程 · 作业",
    icon: "calendar",
    keywords: ["课表", "课程", "作业", "canvas", "ddl", "今天", "截止"],
    action: {
      kind: "quick_ask",
      question: "今天有什么课和截止作业？",
      contextLabel: "今日课表与作业",
      recordInHistory: true,
    },
  },
  {
    id: "query-study-space",
    group: "campus_queries",
    title: "现在图书馆余座和空教室有哪些？",
    subtitle: "查询四平与嘉定图书馆余座及空闲自习教室",
    badge: "座位 · 空教室",
    icon: "graduation",
    keywords: ["图书馆", "余座", "座位", "空教室", "自习", "博楼", "南楼"],
    action: {
      kind: "quick_ask",
      question: "帮我查询同济四平与嘉定图书馆今日余座以及当前空闲自习教室",
      contextLabel: "图书馆余座与空教室",
      recordInHistory: true,
    },
  },
  {
    id: "query-campus-shuttle",
    group: "campus_queries",
    title: "嘉定到四平下一班校车几点？",
    subtitle: "查询跨校区班车时刻与短驳提醒",
    badge: "跨校区校车",
    icon: "bus",
    keywords: ["校车", "班车", "嘉定", "四平", "短驳", "交通", "shuttle"],
    action: {
      kind: "quick_ask",
      question: "嘉定到四平下一班校车几点？",
      contextLabel: "跨校区校车",
      recordInHistory: true,
    },
  },
  {
    id: "query-library-clinic",
    group: "campus_queries",
    title: "现在图书馆和校医院开放时间？",
    subtitle: "核对馆舍开放时段与校医院门诊指南",
    badge: "馆舍 · 医疗",
    icon: "hospital",
    keywords: ["图书馆", "校医院", "开放时间", "关门", "门诊", "四平", "嘉定"],
    action: {
      kind: "quick_ask",
      question: "现在图书馆和校医院开放时间？",
      contextLabel: "馆舍与医疗",
      recordInHistory: true,
    },
  },
  {
    id: "query-course-recommend",
    group: "campus_queries",
    title: "帮我查一下高分通识选课推荐",
    subtitle: "检索 YourTJ 课程口碑与选课参考",
    badge: "选课 · 评课",
    icon: "graduation",
    keywords: ["选课", "通识", "评课", "推荐", "yourtj", "高分", "给分"],
    action: {
      kind: "quick_ask",
      question: "帮我查一下高分通识选课推荐",
      contextLabel: "选课与评课",
      recordInHistory: true,
    },
  },
] as const;

function matchesQuery(item: PaletteCommandItem, normalizedQuery: string): boolean {
  if (normalizedQuery.length === 0) {
    return true;
  }
  if (item.title.toLowerCase().includes(normalizedQuery)) {
    return true;
  }
  if (item.subtitle.toLowerCase().includes(normalizedQuery)) {
    return true;
  }
  if (item.badge.toLowerCase().includes(normalizedQuery)) {
    return true;
  }
  return item.keywords.some((kw) => kw.toLowerCase().includes(normalizedQuery));
}

const groupedCommands = computed<readonly PaletteCommandGroup[]>(() => {
  const trimmed = searchQuery.value.trim();
  const normalized = trimmed.toLowerCase();

  const quickAiItems: PaletteCommandItem[] = [];
  if (trimmed.length > 0) {
    quickAiItems.push({
      id: "free-text-ask-ai",
      group: "quick_ai",
      title: `直接问 AI 助手：${trimmed}`,
      subtitle: "按回车立即打开右侧快捷抽屉，结合知识库与 tongji-cli 实时作答",
      badge: "快捷提问",
      icon: "sparkles",
      keywords: [],
      action: {
        kind: "quick_ask",
        question: trimmed,
        contextLabel: "来自指令面板快捷提问",
        recordInHistory: true,
      },
    });
  } else {
    for (const [idx, recent] of palette.recentQueries.value.entries()) {
      quickAiItems.push({
        id: `recent-query-${idx}`,
        group: "quick_ai",
        title: recent,
        subtitle: "最近提问记录 · 点击再次在快捷抽屉中发问",
        badge: "最近查询",
        icon: "history",
        keywords: [],
        action: {
          kind: "quick_ask",
          question: recent,
          contextLabel: "来自最近快捷提问记录",
          recordInHistory: true,
        },
      });
    }
    quickAiItems.push({
      id: "quick-ai-open-drawer",
      group: "quick_ai",
      title: "打开 AI 助手快捷抽屉",
      subtitle: "不离开当前页面，随时查课表、查公告并核验原文引用",
      badge: "随时发问",
      icon: "sparkles",
      keywords: ["ai", "抽屉", "快捷提问", "助手"],
      action: {
        kind: "quick_ask",
        question: "",
        contextLabel: "来自校园驾驶舱快捷提问",
        recordInHistory: false,
      },
    });
  }

  const matchedNav = NAVIGATION_COMMANDS.filter((item) => matchesQuery(item, normalized));
  const matchedQueries = CAMPUS_QUERY_COMMANDS.filter((item) => matchesQuery(item, normalized));

  const orderedSections: readonly {
    readonly id: CommandGroupId;
    readonly items: readonly PaletteCommandItem[];
  }[] =
    trimmed.length > 0
      ? [
          { id: "quick_ai", items: quickAiItems },
          { id: "navigation", items: matchedNav },
          { id: "campus_queries", items: matchedQueries },
        ]
      : [
          { id: "navigation", items: matchedNav },
          { id: "campus_queries", items: matchedQueries },
          { id: "quick_ai", items: quickAiItems },
        ];

  const groups: PaletteCommandGroup[] = [];
  let cursor = 0;

  for (const section of orderedSections) {
    if (section.items.length === 0) {
      continue;
    }
    const indexedItems = section.items.map((item) => {
      const flatIndex = cursor;
      cursor += 1;
      return { ...item, flatIndex };
    });
    groups.push({
      id: section.id,
      label: GROUP_LABELS[section.id],
      items: indexedItems,
    });
  }

  return groups;
});

const flatCommands = computed<readonly PaletteCommandItem[]>(() =>
  groupedCommands.value.flatMap((group) => group.items),
);

const activeOptionId = computed<string | undefined>(() => {
  const current = flatCommands.value[activeIndex.value];
  return current !== undefined ? `palette-option-${current.id}` : undefined;
});

watch(searchQuery, () => {
  activeIndex.value = 0;
});

watch(
  () => palette.isPaletteOpen.value,
  async (open, wasOpen) => {
    if (open) {
      previousFocusedEl = captureActiveElement();
      searchQuery.value = "";
      activeIndex.value = 0;
      await nextTick();
      searchInputRef.value?.focus();
    } else if (wasOpen && !palette.isQuickAskOpen.value) {
      restoreFocusSafely(previousFocusedEl);
      previousFocusedEl = null;
    }
  },
);

function navigateTo(path: string): void {
  palette.closePalette();
  palette.closeQuickAsk();
  if (props.onNavigate !== undefined) {
    props.onNavigate(path);
    return;
  }
  if (router !== null) {
    void router.push(path);
  }
}

function executeCommand(item: PaletteCommandItem): void {
  switch (item.action.kind) {
    case "navigate":
      navigateTo(item.action.path);
      return;
    case "quick_ask":
      if (item.action.recordInHistory && item.action.question.trim().length > 0) {
        palette.recordQuery(item.action.question);
      }
      palette.openQuickAsk(item.action.question, item.action.contextLabel);
      return;
    default: {
      const _exhaustive: never = item.action;
      return _exhaustive;
    }
  }
}

function handlePaletteKeydown(event: KeyboardEvent): void {
  const total = flatCommands.value.length;
  switch (event.key) {
    case "ArrowDown":
      event.preventDefault();
      if (total > 0) {
        activeIndex.value = (activeIndex.value + 1) % total;
      }
      return;
    case "ArrowUp":
      event.preventDefault();
      if (total > 0) {
        activeIndex.value = (activeIndex.value - 1 + total) % total;
      }
      return;
    case "Enter": {
      event.preventDefault();
      const target = flatCommands.value[activeIndex.value];
      if (target !== undefined) {
        executeCommand(target);
      }
      return;
    }
    case "Escape":
      event.preventDefault();
      palette.closePalette();
      return;
    default:
      return;
  }
}

onMounted(() => {
  teardownShortcut = palette.installGlobalShortcut();
  if (palette.isPaletteOpen.value) {
    void nextTick(() => {
      searchInputRef.value?.focus();
    });
  }
});

onUnmounted(() => {
  if (teardownShortcut !== null) {
    teardownShortcut();
    teardownShortcut = null;
  }
});
</script>

<template>
  <Teleport to="body">
    <Transition name="hud-palette">
      <div
        v-if="palette.isPaletteOpen.value"
        class="fixed inset-0 z-[60] flex items-start justify-center px-4 pt-[11vh] sm:pt-[14vh]"
        role="dialog"
        aria-modal="true"
        aria-label="同济校园全局指令面板"
        data-testid="command-palette-dialog"
      >
        <!-- Backdrop -->
        <div
          class="fixed inset-0 bg-black/50 backdrop-blur-xs"
          aria-hidden="true"
          data-testid="command-palette-backdrop"
          @click="palette.closePalette()"
        />

        <!-- Spotlight / Raycast Panel -->
        <div
          data-hud-palette-panel
          class="relative z-10 flex w-full max-w-2xl flex-col overflow-hidden rounded-[12px] bg-[var(--hud-panel)]/95 text-[var(--hud-ink)] shadow-[var(--hud-shadow-panel)] backdrop-blur-xl"
          @keydown="handlePaletteKeydown"
        >
        <!-- Search Bar -->
        <div class="flex items-center gap-2.5 border-b border-[var(--hud-hairline)] px-4 py-3">
          <MagpieIcon name="search" :size="15" class="text-muted" />
          <input
            ref="searchInputRef"
            v-model="searchQuery"
            type="text"
            role="combobox"
            aria-expanded="true"
            aria-autocomplete="list"
            aria-controls="command-palette-listbox"
            :aria-activedescendant="activeOptionId"
            aria-label="搜索校园页面、高频查询或直接向 AI 助手提问"
            data-testid="command-palette-input"
            placeholder="搜索页面导航、校园高频查询，或直接输入问题问 AI 助手..."
            class="w-full bg-transparent text-[13.5px] text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:outline-none"
          />
          <button
            v-if="searchQuery.length > 0"
            type="button"
            aria-label="清空搜索词"
            class="rounded-full p-1 text-muted transition-colors hover:bg-default hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 cursor-pointer"
            @click="searchQuery = ''"
          >
            <MagpieIcon name="close" :size="13" />
          </button>
          <kbd
            class="hidden shrink-0 rounded-[5px] bg-[var(--hud-card)] px-1.5 py-0.5 font-mono text-[10px] font-medium text-[var(--hud-dim)] sm:inline-block"
          >
            Esc
          </kbd>
        </div>

        <!-- Grouped Results -->
        <div
          id="command-palette-listbox"
          role="listbox"
          aria-label="指令列表"
          class="max-h-[56vh] overflow-y-auto bg-[var(--hud-sidebar)]/60 p-2 space-y-2.5"
        >
          <div
            v-for="group in groupedCommands"
            :key="group.id"
            role="group"
            :aria-label="group.label"
            class="space-y-0.5"
          >
            <p class="px-2.5 py-1 text-[10.5px] font-semibold tracking-wide text-[var(--hud-muted)]">
              {{ group.label }}
            </p>
            <button
              v-for="item in group.items"
              :id="`palette-option-${item.id}`"
              :key="item.id"
              type="button"
              role="option"
              :aria-selected="activeIndex === item.flatIndex"
              :data-testid="`palette-item-${item.id}`"
              :class="[
                'flex w-full min-h-[32px] items-center justify-between gap-2.5 rounded-[7px] px-2.5 py-1 text-left transition-colors cursor-pointer',
                'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]/40',
                activeIndex === item.flatIndex
                  ?'bg-[var(--hud-blue)]/14 text-[var(--hud-ink)]'
                  :'bg-transparent hover:bg-[var(--hud-card-hover)]',
              ]"
              @mouseenter="activeIndex = item.flatIndex"
              @click="executeCommand(item)"
            >
              <div class="flex min-w-0 flex-1 items-baseline gap-2">
                <span class="shrink-0 truncate max-w-[60%] text-[12.5px] font-medium text-foreground">
                  {{ item.title }}
                </span>
                <span class="min-w-0 truncate text-[11px] text-muted">
                  {{ item.subtitle }}
                </span>
              </div>

              <div class="flex shrink-0 items-center gap-1.5">
                <HBadge
                  :color="item.group === 'quick_ai' ? 'primary' : 'default'"
                  size="sm"
                >
                  {{ item.badge }}
                </HBadge>
                <MagpieIcon
                  name="chev-right"
                  :size="12"
                  :class="activeIndex === item.flatIndex ? 'text-accent' : 'text-muted'"
                />
              </div>
            </button>
          </div>
        </div>

        <!-- Keyboard Hints Footer -->
        <div
          class="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--hud-hairline)] bg-[var(--hud-panel)]/85 px-3.5 py-2 text-[11px] text-[var(--hud-dim)]"
        >
          <div class="flex flex-wrap items-center gap-3">
            <span class="inline-flex items-center gap-1">
              <kbd
                class="rounded-[5px] bg-[var(--hud-card)] px-1.5 py-0.5 font-mono text-[10px] font-medium text-[var(--hud-ink)]"
              >
                ↑↓
              </kbd>
              <span>切换选项</span>
            </span>
            <span class="inline-flex items-center gap-1">
              <kbd
                class="rounded-[5px] bg-[var(--hud-card)] px-1.5 py-0.5 font-mono text-[10px] font-medium text-[var(--hud-ink)]"
              >
                ↵
              </kbd>
              <span>执行指令</span>
            </span>
            <span class="inline-flex items-center gap-1">
              <kbd
                class="rounded-[5px] bg-[var(--hud-card)] px-1.5 py-0.5 font-mono text-[10px] font-medium text-[var(--hud-ink)]"
              >
                Esc
              </kbd>
              <span>关闭面板</span>
            </span>
          </div>
          <span class="inline-flex items-center gap-1.5 text-muted">
            <span>全局快捷键</span>
            <kbd
              class="rounded-[5px] bg-[var(--hud-card)] px-1.5 py-0.5 font-mono text-[10px] font-medium text-[var(--hud-ink)]"
            >
              ⌘K
            </kbd>
          </span>
        </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>
