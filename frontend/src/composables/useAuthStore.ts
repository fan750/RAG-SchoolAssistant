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
import { postNativeHudMessage } from "./useHudTheme";
import type {
  TongjiAuthStatus as DomainTongjiAuthStatus,
  TongjiSiteStatuses,
} from "../types/domain";

export type StoredAuthStatus = DomainTongjiAuthStatus & {
  readonly cliBundled?: boolean | undefined;
};

const POLL_INTERVAL_MS = 600;
const MAX_POLL_ATTEMPTS = 300;
const DEFAULT_LAUNCH_MESSAGE = "内置认证引擎已启动，正在唤起同济统一身份认证窗口...";
const DEFAULT_WAITING_MESSAGE = "请在弹出的 iam.tongji.edu.cn 窗口登录一次，完成后自动同步...";
const DEFAULT_AUTH_DONE_MESSAGE = "已完成同济统一身份认证，正在自动同步课表与 Canvas 数据。";

const authStatus = ref<StoredAuthStatus | null>(null);
const loadingStatus = ref(false);
const actionLoading = ref(false);
const authError = ref<string | null>(null);
const authModalOpen = ref(false);
const semesterWeekPill = ref<string>("同济校历加载中");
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

async function pollLoginProgressTick(generation: number): Promise<void> {
  if (generation !== activeLoginGeneration || pollInFlight) {
    return;
  }
  pollAttemptCount += 1;
  if (pollAttemptCount > MAX_POLL_ATTEMPTS) {
    stopLoginPolling();
    actionLoading.value = false;
    loginPhase.value = "failed";
    const timeoutMsg = "登录等待超时，请重新点击一键统一身份认证。";
    authError.value = timeoutMsg;
    loginProgressMessage.value = timeoutMsg;
    return;
  }

  pollInFlight = true;
  try {
    const res = await fetchTongjiLoginProgress();
    if (generation !== activeLoginGeneration) {
      return;
    }
    if (!res.ok) {
      return;
    }

    const progress = res.value;
    switch (progress.phase) {
      case "launching_browser":
      case "waiting_user_login": {
        syncPendingProgressMetadata(progress);
        loginPhase.value = progress.phase;
        loginProgressMessage.value =
          progress.message.trim().length > 0
            ? progress.message
            : progress.phase === "waiting_user_login"
              ? DEFAULT_WAITING_MESSAGE
              : DEFAULT_LAUNCH_MESSAGE;
        break;
      }
      case "authenticated": {
        stopLoginPolling();
        syncAuthenticatedProgress({
          ...progress,
          appAuthenticated: progress.appAuthenticated || progress.user !== null || true,
        });
        break;
      }
      case "failed": {
        stopLoginPolling();
        syncPendingProgressMetadata(progress);
        loginPhase.value = "failed";
        const errMsg =
          progress.message.trim().length > 0
            ? progress.message
            : "同济统一身份认证未完成，请重试。";
        authError.value = errMsg;
        loginProgressMessage.value = errMsg;
        actionLoading.value = false;
        break;
      }
      case "cancelled":
      case "idle": {
        stopLoginPolling();
        syncPendingProgressMetadata(progress);
        loginPhase.value = progress.phase;
        loginProgressMessage.value = "";
        authError.value = null;
        actionLoading.value = false;
        break;
      }
      default: {
        const _exhaustive: never = progress.phase;
        return _exhaustive;
      }
    }
  } catch {
    // Transient polling failure; retry on next interval up to MAX_POLL_ATTEMPTS.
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
      if (result.ok) {
        authStatus.value = result.value;
        cliBundled.value = result.value.cliBundled;
        authVersion.value += 1;
        if (result.value.appAuthenticated) {
          loginPhase.value = "authenticated";
          loginProgressMessage.value = DEFAULT_AUTH_DONE_MESSAGE;
          dispatchAuthSucceededEvent();
        }
        return true;
      }
      authError.value = result.reason;
      loginPhase.value = "failed";
      return false;
    } catch {
      authError.value = "统一身份认证请求失败，请确认本地后端服务已启动";
      loginPhase.value = "failed";
      return false;
    } finally {
      actionLoading.value = false;
    }
  }

  async function startInteractiveSignIn(
    site: TongjiLoginSite = "all",
    displayName?: string,
  ): Promise<boolean> {
    stopLoginPolling();
    const generation = ++activeLoginGeneration;

    // Frame 0 (0 ms) synchronous optimistic feedback — zero UI stutter!
    loginPhase.value = "launching_browser";
    loginProgressMessage.value = DEFAULT_LAUNCH_MESSAGE;
    errorMessage.value = null;
    loggingIn.value = true;

    try {
      const startRes = await startTongjiLoginSession(site, displayName);
      if (generation !== activeLoginGeneration) {
        return false;
      }

      if (!startRes.ok) {
        if (startRes.status === 404 || startRes.reason.includes("HTTP 404")) {
          return await signInWithTongji(site, displayName);
        }
        stopLoginPolling();
        loggingIn.value = false;
        loginPhase.value = "failed";
        errorMessage.value = startRes.reason;
        loginProgressMessage.value = startRes.reason;
        return false;
      }

      const progress = startRes.value;
      if (progress.phase === "authenticated" && progress.appAuthenticated) {
        stopLoginPolling();
        syncAuthenticatedProgress(progress);
        return true;
      }

      if (
        progress.phase === "launching_browser" ||
        progress.phase === "waiting_user_login" ||
        progress.phase === "authenticated"
      ) {
        syncPendingProgressMetadata(progress);
        loginPhase.value =
          progress.phase === "authenticated" ? "waiting_user_login" : progress.phase;
        if (progress.message.trim().length > 0) {
          loginProgressMessage.value = progress.message;
        } else if (progress.phase === "waiting_user_login") {
          loginProgressMessage.value = DEFAULT_WAITING_MESSAGE;
        }
        startLoginPolling(generation);
        return true;
      }

      if (progress.phase === "failed") {
        stopLoginPolling();
        syncPendingProgressMetadata(progress);
        loggingIn.value = false;
        loginPhase.value = "failed";
        const errMsg =
          progress.message.trim().length > 0
            ? progress.message
            : "同济统一身份认证启动失败，请重试。";
        errorMessage.value = errMsg;
        loginProgressMessage.value = errMsg;
        return false;
      }

      stopLoginPolling();
      syncPendingProgressMetadata(progress);
      loggingIn.value = false;
      loginPhase.value = progress.phase;
      loginProgressMessage.value = "";
      return false;
    } catch {
      if (generation === activeLoginGeneration) {
        stopLoginPolling();
        loggingIn.value = false;
        loginPhase.value = "failed";
        const errMsg = "统一身份认证请求失败，请确认本地后端服务已启动";
        errorMessage.value = errMsg;
        loginProgressMessage.value = errMsg;
      }
      return false;
    }
  }

  async function cancelInteractiveSignIn(): Promise<void> {
    activeLoginGeneration += 1;
    stopLoginPolling();
    loginPhase.value = "idle";
    loginProgressMessage.value = "";
    errorMessage.value = null;
    loggingIn.value = false;
    try {
      await cancelTongjiLoginSession();
    } catch {
      // Ignore cancel transport error; local polling and state are already stopped.
    }
    loginPhase.value = "idle";
    loggingIn.value = false;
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
      await refreshStatus(false, undefined, false);
      authVersion.value += 1;
    } finally {
      actionLoading.value = false;
    }
  }

  function openAuthModal(): void {
    authError.value = null;
    authModalOpen.value = true;
    // Pull latest non-blocking backend cache immediately so site pills reflect warm board-sync.
    if (authStatus.value !== null && !loadingStatus.value) {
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
    semesterWeekPill.value = "同济校历加载中";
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
    startInteractiveSignIn,
    cancelInteractiveSignIn,
    signInWithMock,
    signOut,
    openAuthModal,
    closeAuthModal,
    syncSitesFromBoard,
    setSemesterWeekPill,
    resetForTests,
  };
}
