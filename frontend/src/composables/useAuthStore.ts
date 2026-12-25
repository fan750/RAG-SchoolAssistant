import { computed, ref } from "vue";

import {
  type TongjiLoginSite,
  fetchTongjiAuthStatus,
  loginWithMockSso,
  loginWithTongjiIam,
  logoutSession,
} from "../api/auth";
import type { TongjiAuthStatus } from "../types/domain";

const authStatus = ref<TongjiAuthStatus | null>(null);
const loadingStatus = ref(false);
const actionLoading = ref(false);
const authError = ref<string | null>(null);
const authModalOpen = ref(false);
const semesterWeekPill = ref<string>("同济校历加载中");
const authVersion = ref(0);

export function useAuthStore() {
  const isAuthenticated = computed(() => authStatus.value?.appAuthenticated === true);
  const currentUser = computed(() => authStatus.value?.user ?? null);

  async function refreshStatus(
    probe = false,
    signal?: AbortSignal,
    autoRestore?: boolean,
  ): Promise<boolean> {
    loadingStatus.value = true;
    authError.value = null;
    try {
      const shouldAutoRestore =
        autoRestore !== undefined ? autoRestore : !isAuthenticated.value;
      const options =
        signal !== undefined
          ? { probe, autoRestore: shouldAutoRestore, signal }
          : { probe, autoRestore: shouldAutoRestore };
      const result = await fetchTongjiAuthStatus(options);
      if (result.ok) {
        const wasAuthenticated = authStatus.value?.appAuthenticated === true;
        authStatus.value = result.value;
        if (wasAuthenticated !== result.value.appAuthenticated) {
          authVersion.value += 1;
        }
        return true;
      }
      authError.value = result.reason;
      return false;
    } catch {
      if (!signal?.aborted) {
        authError.value = "暂未连接后端认证服务";
      }
      return false;
    } finally {
      loadingStatus.value = false;
    }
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
        authVersion.value += 1;
        return true;
      }
      authError.value = result.reason;
      return false;
    } catch {
      authError.value = "统一身份认证请求失败，请确认本地后端服务已启动";
      return false;
    } finally {
      actionLoading.value = false;
    }
  }

  async function signInWithMock(code: string): Promise<boolean> {
    actionLoading.value = true;
    authError.value = null;
    try {
      const result = await loginWithMockSso(code);
      if (result.ok) {
        authStatus.value = result.value;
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
  }

  function closeAuthModal(): void {
    authModalOpen.value = false;
  }

  function setSemesterWeekPill(label: string): void {
    if (label.trim().length > 0) {
      semesterWeekPill.value = label.trim();
    }
  }

  function resetForTests(): void {
    authStatus.value = null;
    loadingStatus.value = false;
    actionLoading.value = false;
    authError.value = null;
    authModalOpen.value = false;
    semesterWeekPill.value = "同济校历加载中";
    authVersion.value = 0;
  }

  return {
    authStatus,
    loadingStatus,
    actionLoading,
    authError,
    authModalOpen,
    semesterWeekPill,
    authVersion,
    isAuthenticated,
    currentUser,
    refreshStatus,
    signInWithTongji,
    signInWithMock,
    signOut,
    openAuthModal,
    closeAuthModal,
    setSemesterWeekPill,
    resetForTests,
  };
}
