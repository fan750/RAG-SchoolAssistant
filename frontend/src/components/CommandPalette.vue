<script setup lang="ts">
import { computed, inject, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { routerKey } from "vue-router";

import { useBoardSearch } from "../composables/useBoardSearch";
import { useCommandPalette } from "../composables/useCommandPalette";
import { captureActiveElement, restoreFocusSafely } from "../composables/useSlidingIndicator";
import { commandShortcutLabel } from "../composables/useHudTheme";
import { useAuthStore } from "../composables/useAuthStore";
import MagpieIcon, { type MagpieIconName } from "./ui/MagpieIcon.vue";

interface PaletteCommandItem {
  readonly id: string;
  readonly title: string;
  readonly subtitle: string;
  readonly path: string;
  readonly icon: MagpieIconName;
  readonly keywords: readonly string[];
}

const props = defineProps<{
  onNavigate?: ((path: string) => void) | undefined;
}>();

const palette = useCommandPalette();
const auth = useAuthStore();
const router = inject(routerKey, null);

const searchQuery = ref("");
const answer = useBoardSearch(searchQuery, palette.isPaletteOpen, auth.authVersion);
const activeIndex = ref(0);
const searchInputRef = ref<HTMLInputElement | null>(null);
let teardownShortcut: (() => void) | null = null;
let previousFocusedEl: HTMLElement | null = null;

const pages: readonly PaletteCommandItem[] = [
  {
    id: "nav-workbench", path: "/workbench", icon: "grid",
    title: "今日与课表", subtitle: "本周课程与 Canvas 作业",
    keywords: ["首页", "主页", "今天", "周课表", "待办", "截止", "ddl"],
  },
  {
    id: "nav-stats", path: "/stats", icon: "usage",
    title: "校园统计", subtitle: "学期课业、课表变化与社区趋势",
    keywords: ["学习统计", "学业统计", "课程统计", "作业统计", "考试周", "课表对比", "讨论热度", "升温", "课业压力", "YourTJ", "近期空档", "作业空档", "校历"],
  },
  {
    id: "nav-settings", path: "/settings", icon: "settings",
    title: "设置", subtitle: "账号、外观与浮窗",
    keywords: ["登录", "认证", "绑定", "主题", "边栏"],
  },
  {
    id: "nav-organizer", path: "/organizer", icon: "doc",
    title: "活动发布", subtitle: "讲座、竞赛与社团活动",
    keywords: ["组织者", "发布活动"],
  },
  {
    id: "nav-admin", path: "/admin", icon: "shield",
    title: "知识库治理", subtitle: "公告审核与内容维护",
    keywords: ["管理", "运营", "评测"],
  },
  {
    id: "nav-chat", path: "/chat", icon: "sessions",
    title: "问答与历史", subtitle: "",
    keywords: ["问答", "聊天", "助手", "提问", "对话", "历史", "聊天记录", "历史记录", "问答历史", "快捷提问", "ai 助手", "ai助手", "ai", "chat", "rag"],
  },
];

const campus: readonly PaletteCommandItem[] = [
  {
    id: "nav-portal", path: "/portal", icon: "doc",
    title: "通知与社区", subtitle: "教务公告、讲座与部门通知",
    keywords: ["校园百宝箱", "1系统", "教务通知", "校内活动"],
  },
  {
    id: "nav-curriculum", path: "/portal?tab=curriculum", icon: "clock",
    title: "考试与学业", subtitle: "考试安排、成绩与培养方案",
    keywords: ["考场", "学分", "绩点", "gpa"],
  },
  {
    id: "nav-courses", path: "/portal?tab=courses", icon: "rules",
    title: "选课", subtitle: "YourTJ 评课与排课",
    keywords: ["课程口碑", "教学班", "课号", "教师", "通识", "给分"],
  },
  {
    id: "nav-guides", path: "/portal?tab=guides", icon: "context",
    title: "办事指南", subtitle: "证明、一卡通与宿舍水电",
    keywords: ["校园卡", "在读证明", "成绩单", "校医院", "门诊", "校园百科"],
  },
  {
    id: "nav-library", path: "/portal?tab=library", icon: "library",
    title: "图书馆", subtitle: "余座、馆藏与借阅",
    keywords: ["图书", "座位", "自习", "开放时间", "还书"],
  },
  {
    id: "nav-life", path: "/portal?tab=life", icon: "discover",
    title: "出行与场馆", subtitle: "校车、空教室与体育场馆",
    keywords: ["班车", "嘉定", "四平", "短驳", "交通", "shuttle", "教室查询"],
  },
];

const groupedCommands = computed(() => {
  const query = searchQuery.value.trim().toLowerCase();
  const roles = auth.currentUser.value?.roles ?? [];
  function matches(item: PaletteCommandItem): boolean {
    if (item.id === "nav-organizer" && !roles.includes("organizer")) return false;
    if (item.id === "nav-admin" && !roles.includes("kb_admin")) return false;
    if (item.id === "nav-chat") return [item.title, item.path, ...item.keywords].includes(query);
    return [item.title, item.subtitle, item.path, ...item.keywords].some(text => text.toLowerCase().includes(query));
  }

  const groups = [
    { label: "页面", items: pages },
    { label: "校园百宝箱", items: campus },
  ].map(group => ({ label: group.label, items: group.items.filter(matches) }))
    .filter(group => group.items.length > 0);
  if (answer.value?.items.length) {
    groups.push({
      label: answer.value.label,
      items: answer.value.items.map((item, index) => ({
        ...item, id: `board-${index}`, icon: item.path.includes("canvas=") || item.path.includes("assignment=") ? "doc" : "clock", keywords: [],
      })),
    });
  }
  let flatIndex = 0;
  return groups.map(group => ({
    label: group.label,
    items: group.items.map(item => ({ ...item, flatIndex: flatIndex++ })),
  }));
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

watch(activeOptionId, (id) => {
  if (id && palette.isPaletteOpen.value) {
    document.getElementById(id)?.scrollIntoView({ block: "nearest" });
  }
}, { flush: "post" });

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

function handlePaletteKeydown(event: KeyboardEvent): void {
  if (event.isComposing || event.keyCode === 229) return;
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
      if (event.metaKey || event.ctrlKey) {
        const query = searchQuery.value.trim();
        if (query) palette.openQuickAsk(query, "快捷提问");
        else navigateTo("/chat");
        return;
      }
      const target = flatCommands.value[activeIndex.value];
      if (target !== undefined) {
        navigateTo(target.path);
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
        class="fixed inset-0 z-[60] flex items-start justify-center px-4 pt-[11vh] sm:pt-[10vh]"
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
          class="relative z-10 flex w-full max-w-2xl flex-col overflow-hidden rounded-[18px] bg-[var(--hud-panel)] text-[var(--hud-ink)] shadow-[var(--hud-shadow-panel)] backdrop-blur-xl"
          @keydown="handlePaletteKeydown"
        >
        <!-- Search Bar -->
        <div class="flex items-center gap-2.5 px-4 py-3">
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
            aria-label="搜索页面与校园服务"
            data-testid="command-palette-input"
            placeholder="搜索页面、校园服务，或问「明天有什么课」"
            class="w-full bg-transparent text-[15px] text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:outline-none"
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

        <p v-if="!groupedCommands.length" role="status" class="px-5 py-4 text-sm text-muted">{{ answer?.label ?? "未找到匹配的功能" }}</p>
        <div
          id="command-palette-listbox"
          role="listbox"
          aria-label="指令列表"
          class="hud-bare-scroll max-h-[65vh] overflow-y-auto px-2.5 pb-2 space-y-2"
        >
          <div
            v-for="group in groupedCommands"
            :key="group.label"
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
                'flex w-full min-h-[32px] items-center justify-between gap-2.5 rounded-[10px] px-2.5 py-1.5 text-left transition-colors cursor-pointer',
                'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]/40',
                activeIndex === item.flatIndex
                  ?'bg-[var(--hud-blue)]/14 text-[var(--hud-ink)]'
                  :'bg-transparent hover:bg-[var(--hud-card-hover)]',
              ]"
              @mouseenter="activeIndex = item.flatIndex"
              @click="navigateTo(item.path)"
            >
              <MagpieIcon :name="item.icon" :size="14" class="shrink-0 text-muted" />
              <span class="min-w-0 flex-1 truncate text-[13px] font-medium text-foreground">
                {{ item.title }}
              </span>
              <span v-if="item.subtitle" class="max-w-[62%] truncate text-xs text-muted" :class="{ 'hidden sm:block': item.id.startsWith('nav-') }">
                {{ item.subtitle }}
              </span>
              <MagpieIcon v-if="activeIndex === item.flatIndex" name="chev-right" :size="12" class="text-accent" />
            </button>
          </div>
        </div>

        <div class="flex items-center justify-between px-5 py-2.5 text-[11px] text-muted">
          <span>↑ ↓ 选择　↵ 打开</span>
          <kbd>{{ commandShortcutLabel }}</kbd>
        </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>
