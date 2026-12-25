import { readonly, ref } from "vue";

const MAX_RECENT_QUERIES = 6;
const DEFAULT_QUICK_ASK_CONTEXT = "来自校园驾驶舱快捷提问";

const isPaletteOpen = ref(false);
const isQuickAskOpen = ref(false);
const quickAskDraft = ref("");
const quickAskContextLabel = ref(DEFAULT_QUICK_ASK_CONTEXT);
const recentQueries = ref<readonly string[]>([]);

let shortcutRefCount = 0;
let installedListener: ((event: KeyboardEvent) => void) | null = null;

function openPalette(): void {
  isPaletteOpen.value = true;
}

function closePalette(): void {
  isPaletteOpen.value = false;
}

function togglePalette(): void {
  isPaletteOpen.value = !isPaletteOpen.value;
}

function openQuickAsk(prefillQuestion?: string, contextLabel?: string): void {
  isPaletteOpen.value = false;
  if (prefillQuestion !== undefined) {
    quickAskDraft.value = prefillQuestion.trim();
  }
  quickAskContextLabel.value =
    contextLabel !== undefined && contextLabel.trim().length > 0
      ? contextLabel.trim()
      : DEFAULT_QUICK_ASK_CONTEXT;
  isQuickAskOpen.value = true;
}

function closeQuickAsk(): void {
  isQuickAskOpen.value = false;
}

function recordQuery(query: string): void {
  const trimmed = query.trim();
  if (trimmed.length === 0) {
    return;
  }
  const deduplicated = recentQueries.value.filter((item) => item !== trimmed);
  recentQueries.value = [trimmed, ...deduplicated].slice(0, MAX_RECENT_QUERIES);
}

function clearRecentQueries(): void {
  recentQueries.value = [];
}

function handleGlobalKeydown(event: KeyboardEvent): void {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
    event.preventDefault();
    togglePalette();
    return;
  }

  if (event.key === "Escape") {
    if (isPaletteOpen.value) {
      event.preventDefault();
      closePalette();
    } else if (isQuickAskOpen.value) {
      event.preventDefault();
      closeQuickAsk();
    }
  }
}

function installGlobalShortcut(): () => void {
  if (typeof window === "undefined") {
    return () => {};
  }

  let cleanedUp = false;
  if (shortcutRefCount === 0) {
    installedListener = handleGlobalKeydown;
    window.addEventListener("keydown", installedListener);
  }
  shortcutRefCount += 1;

  return () => {
    if (cleanedUp) {
      return;
    }
    cleanedUp = true;
    shortcutRefCount = Math.max(0, shortcutRefCount - 1);
    if (shortcutRefCount === 0 && installedListener !== null) {
      window.removeEventListener("keydown", installedListener);
      installedListener = null;
    }
  };
}

function resetForTests(): void {
  isPaletteOpen.value = false;
  isQuickAskOpen.value = false;
  quickAskDraft.value = "";
  quickAskContextLabel.value = DEFAULT_QUICK_ASK_CONTEXT;
  recentQueries.value = [];
  if (typeof window !== "undefined" && installedListener !== null) {
    window.removeEventListener("keydown", installedListener);
  }
  installedListener = null;
  shortcutRefCount = 0;
}

export function useCommandPalette() {
  return {
    isPaletteOpen,
    openPalette,
    closePalette,
    togglePalette,
    isQuickAskOpen,
    quickAskDraft,
    quickAskContextLabel,
    openQuickAsk,
    closeQuickAsk,
    recentQueries: readonly(recentQueries),
    recordQuery,
    clearRecentQueries,
    installGlobalShortcut,
    resetForTests,
  };
}
