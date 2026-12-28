import { computed, getCurrentScope, onScopeDispose, ref } from "vue";

import {
  type TongjiLoginPhase,
  type TongjiLoginProgress,
  type TongjiLoginSite,
  cancelTongjiLoginSession,
  fetchTongjiAuthStatus,
  fetchTongjiLoginProgress,
  loginWithMockSso,
  loginWithTongjiIam,
  logoutSession,
  startTongjiLoginSession,
  toTongjiSiteStatuses,
} from "../api/auth";
import type { StudentWeekTimetable } from "../api/studentBoard";
import { postNativeHudMessage } from "./useHudTheme";
import type {
  TongjiAuthStatus as DomainTongjiAuthStatus,
  TongjiSiteStatuses,
} from "../types/domain";

export type StoredAuthStatus = DomainTongjiAuthStatus & {
  readonly cliBundled?: boolean | undefined;
};

const POLL_INTERVAL_MS = 250;
const MAX_POLL_ATTEMPTS = 180_000 / POLL_INTERVAL_MS;
const DEFAULT_LAUNCH_MESSAGE = "正在准备同济认证窗口…";
const DEFAULT_WAITING_MESSAGE = "请在同济认证窗口完成登录";
const DEFAULT_AUTH_DONE_MESSAGE = "已登录，正在同步课表和作业";

const authStatus = ref<StoredAuthStatus | null>(null);
const loadingStatus = ref(false);
const actionLoading = ref(false);
const authError = ref<string | null>(null);
const authModalOpen = ref(false);
const semesterWeekPill = ref<string>("同济校历");
const authVersion = ref(0);

const loginPhase = ref<TongjiLoginPhase>("idle");
const loginProgressMessage = ref<string>("");
const cliBundled = ref<boolean>(true);

let pollTimerId: ReturnType<typeof setInterval> | null = null;
let pollInFlight = false;
let pollAttemptCount = 0;
let activeLoginGeneration = 0;
let activeScopeConsumers = 0;
let inflightProbePromise: Promise<boolean> | null = null;
let inflightPassivePromise: Promise<boolean> | null = null;

const TRANSIENT_SITE_STATES: ReadonlySet<string> = new Set([
  "unverified",
  "unavailable",
  "unknown",
  "unreachable",
]);

function mergeResilientSites(
  prev: TongjiSiteStatuses | undefined,
  next: TongjiSiteStatuses,
  preserveAuthenticated: boolean,
): TongjiSiteStatuses {
  if (!preserveAuthenticated || prev === undefined) {
    return next;
  }
  const pick = (key: keyof TongjiSiteStatuses): string => {
    const incoming = next[key];
    const existing = prev[key];
    if (existing === "authenticated" && TRANSIENT_SITE_STATES.has(incoming)) {
      return existing;
    }
    return incoming;
  };
  return {
    jw: pick("jw"),
    canvas: pick("canvas"),
    space: pick("space"),
    card: pick("card"),
  };
}

function stopLoginPolling(): void {
  if (pollTimerId !== null) {
    clearInterval(pollTimerId);
    pollTimerId = null;
  }
  pollInFlight = false;
  pollAttemptCount = 0;
}

function dispatchAuthSucceededEvent(): void {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent("tongji-hud:auth-succeeded"));
    postNativeHudMessage({ action: "authSucceeded" });
  }
}

function syncAuthenticatedProgress(progress: TongjiLoginProgress): void {
  authStatus.value = {
    appAuthenticated: progress.appAuthenticated,
    user: progress.user ?? authStatus.value?.user ?? null,
    cliInstalled: progress.cliInstalled,
    cliBundled: progress.cliBundled,
    sites: toTongjiSiteStatuses(progress.sites, authStatus.value?.sites),
    checkedAt: progress.updatedAt,
  };
  cliBundled.value = progress.cliBundled;
  loginPhase.value = "authenticated";
  loginProgressMessage.value =
    progress.message.trim().length > 0 ? progress.message : DEFAULT_AUTH_DONE_MESSAGE;
  authError.value = null;
  actionLoading.value = false;
  authModalOpen.value = false;
  authVersion.value += 1;
  dispatchAuthSucceededEvent();
}

function syncPendingProgressMetadata(progress: TongjiLoginProgress): void {
  cliBundled.value = progress.cliBundled;
  if (authStatus.value !== null) {
    authStatus.value = {
      ...authStatus.value,
      cliInstalled: progress.cliInstalled,
      cliBundled: progress.cliBundled,
      sites: toTongjiSiteStatuses(progress.sites, authStatus.value.sites),
      checkedAt: progress.updatedAt,
    };
  }
}

function failLogin(message: string): false {
  stopLoginPolling();
  actionLoading.value = false;
  loginPhase.value = "failed";
  authError.value = message;
  loginProgressMessage.value = message;
  return false;
}

function applyLoginProgress(progress: TongjiLoginProgress): boolean {
  if (progress.phase === "authenticated" && progress.appAuthenticated) {
    stopLoginPolling();
    syncAuthenticatedProgress(progress);
    return true;
  }

  syncPendingProgressMetadata(progress);
  switch (progress.phase) {
    case "launching_browser":
    case "waiting_user_login":
      loginPhase.value = progress.phase;
      loginProgressMessage.value = progress.message.trim() ||
        (progress.phase === "waiting_user_login" ? DEFAULT_WAITING_MESSAGE : DEFAULT_LAUNCH_MESSAGE);
      return true;
    case "authenticated":
      // 校方窗口已确认，应用会话仍需由 /login/progress 签发。
      loginPhase.value = "waiting_user_login";
      loginProgressMessage.value = "正在确认登录状态…";
      return true;
    case "failed":
      return failLogin(progress.message.trim() || "登录未完成，请重试");
    case "cancelled":
    case "idle":
      stopLoginPolling();
      loginPhase.value = progress.phase;
      loginProgressMessage.value = "";
      authError.value = null;
      actionLoading.value = false;
      return false;
  }
}

async function pollLoginProgressTick(generation: number): Promise<void> {
  if (generation !== activeLoginGeneration || pollInFlight) return;
  if (++pollAttemptCount > MAX_POLL_ATTEMPTS) {
    failLogin("登录等待超时，请重试");
    return;
  }

  pollInFlight = true;
  try {
    const res = await fetchTongjiLoginProgress();
    if (generation === activeLoginGeneration && res.ok) applyLoginProgress(res.value);
  } catch {
    // 认证窗口独立运行。本次进度查询失败不代表登录失败。
  } finally {
    pollInFlight = false;
  }
}

function startLoginPolling(generation: number): void {
  stopLoginPolling();
  pollTimerId = setInterval(() => {
    void pollLoginProgressTick(generation);
  }, POLL_INTERVAL_MS);
}

export function useAuthStore() {
  if (getCurrentScope() !== undefined) {
    activeScopeConsumers += 1;
    onScopeDispose(() => {
      activeScopeConsumers = Math.max(0, activeScopeConsumers - 1);
      if (activeScopeConsumers === 0) {
        stopLoginPolling();
      }
    });
  }

  const isAuthenticated = computed(() => authStatus.value?.appAuthenticated === true);
  const currentUser = computed(() => authStatus.value?.user ?? null);
  const cliInstalled = computed(() => authStatus.value?.cliInstalled ?? false);
  const sites = computed<TongjiSiteStatuses>(
    () =>
      authStatus.value?.sites ?? {
        jw: "unknown",
        canvas: "unknown",
        space: "unknown",
        card: "unknown",
      },
  );
  const loggingIn = actionLoading;
  const errorMessage = authError;

  async function refreshStatus(
    probe = false,
    signal?: AbortSignal,
    autoRestore?: boolean,
  ): Promise<boolean> {
    if (signal === undefined) {
      if (probe && inflightProbePromise !== null) {
        return inflightProbePromise;
      }
      if (!probe && inflightPassivePromise !== null) {
        return inflightPassivePromise;
      }
    }

    const run = (async (): Promise<boolean> => {
      const version = authVersion.value;
      loadingStatus.value = true;
      authError.value = null;
      try {
        const shouldAutoRestore =
          autoRestore !== undefined ? autoRestore : !isAuthenticated.value;
        const options =
          signal !== undefined
            ? { probe, force: probe, autoRestore: shouldAutoRestore, signal }
            : { probe, force: probe, autoRestore: shouldAutoRestore };
        const result = await fetchTongjiAuthStatus(options);
        if (version !== authVersion.value) return isAuthenticated.value;
        if (result.ok) {
          const prev = authStatus.value;
          const wasAuthenticated = prev?.appAuthenticated === true;
          const mergedSites = mergeResilientSites(
            prev?.sites,
            result.value.sites,
            result.value.appAuthenticated,
          );
          authStatus.value = {
            ...result.value,
            sites: mergedSites,
          };
          cliBundled.value = result.value.cliBundled;
          if (wasAuthenticated !== result.value.appAuthenticated) {
            authVersion.value += 1;
          }
          return true;
        }
        // Transient error: preserve existing authenticated state instead of wiping it.
        if (!isAuthenticated.value) {
          authError.value = result.reason;
        }
        return false;
      } catch {
        if (!signal?.aborted && !isAuthenticated.value) {
          authError.value = "暂未连接后端认证服务";
        }
        return false;
      } finally {
        loadingStatus.value = false;
        if (signal === undefined) {
          if (probe) {
            inflightProbePromise = null;
          } else {
            inflightPassivePromise = null;
          }
        }
      }
    })();

    if (signal === undefined) {
      if (probe) {
        inflightProbePromise = run;
      } else {
        inflightPassivePromise = run;
      }
    }
    return run;
  }

  async function signInWithTongji(
    site: TongjiLoginSite = "all",
    displayName?: string,
  ): Promise<boolean> {
    actionLoading.value = true;
    authError.value = null;
    try {
      const result = await loginWithTongjiIam({ site, interactive: true, displayName });
      if (!result.ok) return failLogin(result.reason);
      if (!result.value.appAuthenticated) return failLogin("登录未完成，请重试");
      authStatus.value = result.value;
      cliBundled.value = result.value.cliBundled;
      authVersion.value += 1;
      loginPhase.value = "authenticated";
      loginProgressMessage.value = DEFAULT_AUTH_DONE_MESSAGE;
      authModalOpen.value = false;
      dispatchAuthSucceededEvent();
      return true;
    } catch {
      return failLogin("暂时无法连接认证服务，请重试");
    } finally {
      actionLoading.value = false;
    }
  }

  async function startInteractiveSignIn(
    site: TongjiLoginSite = "all",
    displayName?: string,
  ): Promise<boolean> {
    if (actionLoading.value) return false;
    const generation = ++activeLoginGeneration;
    loginPhase.value = "launching_browser";
    loginProgressMessage.value = DEFAULT_LAUNCH_MESSAGE;
    authError.value = null;
    actionLoading.value = true;

    try {
      const res = await startTongjiLoginSession(site, displayName);
      if (generation !== activeLoginGeneration) return false;
      if (!res.ok) {
        if (res.status === 404) return signInWithTongji(site, displayName);
        return failLogin(res.reason);
      }
      const accepted = applyLoginProgress(res.value);
      if (actionLoading.value) startLoginPolling(generation);
      return accepted;
    } catch {
      if (generation !== activeLoginGeneration) return false;
      return failLogin("暂时无法连接认证服务，请重试");
    }
  }

  async function loginOrManage(site: TongjiLoginSite = "all"): Promise<void> {
    if (!isAuthenticated.value || site !== "all") {
      authModalOpen.value = true;
      await startInteractiveSignIn(site);
      return;
    }
    openAuthModal();
  }

  async function cancelInteractiveSignIn(): Promise<void> {
    activeLoginGeneration += 1;
    stopLoginPolling();
    loginPhase.value = "idle";
    loginProgressMessage.value = "";
    errorMessage.value = null;
    try {
      await cancelTongjiLoginSession();
    } catch {
      // Ignore cancel transport error; local polling and state are already stopped.
    }
    actionLoading.value = false;
  }

  async function signInWithMock(code: string): Promise<boolean> {
    activeLoginGeneration += 1;
    stopLoginPolling();
    loginPhase.value = "idle";
    loginProgressMessage.value = "";
    actionLoading.value = true;
    authError.value = null;
    try {
      const result = await loginWithMockSso(code);
      if (result.ok) {
        authStatus.value = result.value;
        cliBundled.value = result.value.cliBundled;
        authVersion.value += 1;
        authModalOpen.value = false;
        return true;
      }
      authError.value = result.reason;
      return false;
    } catch {
      authError.value = "Mock SSO 登录失败，请确认后端运行在 mock 认证模式";
      return false;
    } finally {
      actionLoading.value = false;
    }
  }

  async function signOut(): Promise<void> {
    activeLoginGeneration += 1;
    stopLoginPolling();
    loginPhase.value = "idle";
    loginProgressMessage.value = "";
    actionLoading.value = true;
    authError.value = null;
    try {
      await logoutSession();
      semesterWeekPill.value = "同济校历";
      await refreshStatus(false, undefined, false);
      authVersion.value += 1;
    } finally {
      actionLoading.value = false;
    }
  }

  function openAuthModal(): void {
    authError.value = null;
    authModalOpen.value = true;
    if (isAuthenticated.value && !actionLoading.value && !loadingStatus.value) {
      void refreshStatus(false);
    }
  }

  function closeAuthModal(): void {
    authModalOpen.value = false;
  }

  function syncSitesFromBoard(
    boardSites: Readonly<Record<string, string>>,
    boardAuthenticated?: boolean,
  ): void {
    if (authStatus.value === null) {
      return;
    }
    const normalized = toTongjiSiteStatuses(boardSites, authStatus.value.sites);
    const merged = mergeResilientSites(
      authStatus.value.sites,
      normalized,
      boardAuthenticated === true || authStatus.value.appAuthenticated,
    );
    const prev = authStatus.value.sites;
    if (
      prev.jw === merged.jw &&
      prev.canvas === merged.canvas &&
      prev.card === merged.card &&
      prev.space === merged.space
    ) {
      return;
    }
    authStatus.value = {
      ...authStatus.value,
      sites: merged,
    };
  }

  function setTimetableWeek({ weekMode, weekNumber, semesterLabel }: StudentWeekTimetable): void {
    if (weekMode !== "this") return;
    semesterWeekPill.value = weekNumber === null
      ? "同济校历"
      : [semesterLabel, `第 ${weekNumber} 教学周`].filter(Boolean).join(" · ");
  }

  function setSemesterWeekPill(label: string): void {
    if (label.trim().length > 0) {
      semesterWeekPill.value = label.trim();
    }
  }

  function resetForTests(): void {
    activeLoginGeneration += 1;
    stopLoginPolling();
    inflightProbePromise = null;
    inflightPassivePromise = null;
    authStatus.value = null;
    loadingStatus.value = false;
    actionLoading.value = false;
    authError.value = null;
    authModalOpen.value = false;
    semesterWeekPill.value = "同济校历";
    authVersion.value = 0;
    loginPhase.value = "idle";
    loginProgressMessage.value = "";
    cliBundled.value = true;
  }

  return {
    authStatus,
    loadingStatus,
    actionLoading,
    loggingIn,
    authError,
    errorMessage,
    authModalOpen,
    semesterWeekPill,
    authVersion,
    loginPhase,
    loginProgressMessage,
    cliBundled,
    cliInstalled,
    sites,
    isAuthenticated,
    currentUser,
    refreshStatus,
    signInWithTongji,
    loginOrManage,
    startInteractiveSignIn,
    cancelInteractiveSignIn,
    signInWithMock,
    signOut,
    openAuthModal,
    closeAuthModal,
    syncSitesFromBoard,
    setTimetableWeek,
    setSemesterWeekPill,
    resetForTests,
  };
}
