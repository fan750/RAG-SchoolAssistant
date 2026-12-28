import { onMounted, onUnmounted, ref, watch, type Ref } from "vue";

import { fail, isRecord, ok, requestJson } from "../api/guards";
import type { StudentBoardData, StudentBoardRefresh } from "../api/studentBoard";

export const DEFAULT_STUDENT_BOARD_POLL_MS = 45_000;

interface BoardRefreshOptions {
  readonly board: Readonly<Ref<StudentBoardData>>;
  readonly load: (source?: StudentBoardRefresh) => Promise<void>;
  readonly enabled?: Readonly<Ref<boolean>>;
  readonly pollIntervalMs?: number;
}

function parseVersion(raw: unknown) {
  const version = isRecord(raw) ? raw["version"] : null;
  return typeof version === "number" && Number.isSafeInteger(version) && version >= 1
    ? ok(version)
    : fail("无效的看板版本");
}

export function useStudentBoardRefresh({
  board,
  load,
  enabled,
  pollIntervalMs = DEFAULT_STUDENT_BOARD_POLL_MS,
}: BoardRefreshOptions) {
  const now = ref(new Date());
  const visible = ref(false);
  const pending = new Set<StudentBoardRefresh | undefined>();
  let loading: Promise<void> | null = null;
  let active: StudentBoardRefresh | undefined;
  let clock: ReturnType<typeof setTimeout>;
  let poll: ReturnType<typeof setTimeout>;
  let lastReadAt = 0;
  let disposed = false;

  function refresh(source?: StudentBoardRefresh): Promise<void> {
    if (disposed) return Promise.resolve();
    if (loading && (!source || source === active || active === "all")) return loading;
    if (source === "all") pending.clear();
    if (!pending.has("all")) pending.add(source);
    return runPending();
  }

  // A newer version or changed query arriving during a read must be picked up afterwards.
  function invalidate(): Promise<void> {
    if (!pending.size) pending.add(undefined);
    return runPending();
  }

  function runPending(): Promise<void> {
    if (loading) return loading;
    loading = (async () => {
      for (const source of pending) {
        pending.delete(source);
        active = source;
        await load(source);
        lastReadAt = Date.now();
        now.value = new Date();
      }
    })().finally(() => {
      loading = null;
      active = undefined;
      schedulePoll();
    });
    return loading;
  }

  function schedulePoll(): void {
    clearTimeout(poll);
    if (!visible.value || pollIntervalMs <= 0 || enabled?.value === false) return;
    const syncing = board.value.canvasTodos.status === "syncing" ||
      board.value.currentOrNextClass.state === "syncing" ||
      Object.values(board.value.sources ?? {}).some((source) => source.refreshing);
    poll = setTimeout(() => void refresh(), syncing ? Math.min(2_000, pollIntervalMs) : pollIntervalMs);
  }

  watch(
    () => visible.value && enabled?.value !== false && pollIntervalMs > 0 &&
      !board.value.isDemoData && Object.keys(board.value.sources ?? {}).length > 0,
    (subscribed, _, onCleanup) => {
      if (!subscribed) return;
      const controller = new AbortController();
      const { signal } = controller;
      let version = 0;
      let retry: ReturnType<typeof setTimeout>;

      async function listen(): Promise<void> {
        const result = await requestJson(`/api/v1/hud/updates?since=${version}`, parseVersion, { signal })
          .catch(() => null);
        if (signal.aborted) return;
        if (!result?.ok) {
          retry = setTimeout(listen, 15_000);
          return;
        }
        if (result.value !== version) {
          version = result.value;
          await invalidate();
        }
        if (!signal.aborted) retry = setTimeout(listen, 100);
      }

      onCleanup(() => {
        controller.abort();
        clearTimeout(retry);
      });
      void listen();
    },
  );

  function tick(): void {
    now.value = new Date();
    clock = setTimeout(tick, 60_000 - (Date.now() % 60_000));
  }

  function wake(): void {
    const wasVisible = visible.value;
    visible.value = !document.hidden;
    clearTimeout(clock);
    clearTimeout(poll);
    if (!visible.value) return;
    tick();
    if (!wasVisible || Date.now() - lastReadAt >= 1_000) void refresh();
    else schedulePoll();
  }

  if (enabled) watch(enabled, (on) => on ? void refresh() : clearTimeout(poll));

  onMounted(() => {
    document.addEventListener("visibilitychange", wake);
    window.addEventListener("focus", wake);
    window.addEventListener("online", wake);
    window.addEventListener("pageshow", wake);
    wake();
  });

  onUnmounted(() => {
    disposed = true;
    visible.value = false;
    pending.clear();
    clearTimeout(clock);
    clearTimeout(poll);
    document.removeEventListener("visibilitychange", wake);
    window.removeEventListener("focus", wake);
    window.removeEventListener("online", wake);
    window.removeEventListener("pageshow", wake);
  });

  return { refresh, invalidate, now };
}
