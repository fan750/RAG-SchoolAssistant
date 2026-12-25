<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  CheckCircle2,
  ChevronRight,
  Circle,
  ExternalLink,
  KeyRound,
  Loader2,
  LogOut,
  RefreshCw,
  ShieldCheck,
  Terminal,
  Wrench,
  X,
} from "lucide-vue-next";

import "../style.css";
import { useAuthStore } from "../composables/useAuthStore";
import { ROLE_LABELS } from "../types/domain";
import HBadge, { type BadgeColor } from "./ui/HBadge.vue";
import HButton from "./ui/HButton.vue";
import HModal from "./ui/HModal.vue";

const auth = useAuthStore();
const infoNotice = ref<string | null>(null);

interface SiteStatusRow {
  readonly key: "jw" | "canvas" | "card" | "space";
  readonly label: string;
  readonly sourceLabel: string;
  readonly state: string;
}

const isInteractiveLoginActive = computed<boolean>(
  () =>
    auth.loginPhase.value === "launching_browser" ||
    auth.loginPhase.value === "waiting_user_login",
);

const isStage1Complete = computed<boolean>(
  () => auth.loginPhase.value === "waiting_user_login",
);

const hasBuiltInCliEngine = computed<boolean>(
  () => auth.cliBundled.value || auth.cliInstalled.value,
);

const siteStatusRows = computed<readonly SiteStatusRow[]>(() => {
  const sites = auth.authStatus.value?.sites;
  return [
    { key: "jw", label: "1系统课表", sourceLabel: "1系统教务", state: sites?.jw ?? "unknown" },
    {
      key: "canvas",
      label: "Canvas 待办",
      sourceLabel: "Canvas 课程",
      state: sites?.canvas ?? "unknown",
    },
    { key: "card", label: "一卡通", sourceLabel: "余额同步", state: sites?.card ?? "unknown" },
    {
      key: "space",
      label: "图书馆空间",
      sourceLabel: "空间预约",
      state: sites?.space ?? "unknown",
    },
  ];
});

watch(
  () => auth.loginPhase.value,
  (phase) => {
    if (phase === "authenticated") {
      infoNotice.value = "已完成同济统一身份认证，正在自动同步课表、Canvas 与校园卡数据。";
    } else if (phase === "idle" || phase === "cancelled" || phase === "failed") {
      infoNotice.value = null;
    }
  },
);

function badgeColorForSiteState(state: string): BadgeColor {
  if (state === "authenticated" || state === "ok") return "success";
  if (state === "login_required" || state === "not_logged_in" || state === "expired") {
    return "warning";
  }
  if (state === "unavailable" || state === "error") return "danger";
  return "default";
}

function labelForSiteState(state: string): string {
  switch (state) {
    case "authenticated":
    case "ok":
      return "已连接";
    case "login_required":
    case "not_logged_in":
      return "未登录";
    case "expired":
      return "已过期";
    case "unavailable":
      return "不可用";
    default:
      return "待检测";
  }
}

async function handleUnifiedLogin(): Promise<void> {
  infoNotice.value = null;
  await auth.startInteractiveSignIn("all");
}

async function handleCancelLogin(): Promise<void> {
  infoNotice.value = null;
  await auth.cancelInteractiveSignIn();
}

async function handleProbeRefresh(): Promise<void> {
  infoNotice.value = "正在探测各校园站点实时登录态...";
  const ok = await auth.refreshStatus(true);
  infoNotice.value = ok ? "已刷新各站点实时连接状态。" : null;
}

async function handleMockLogin(rolePreset: "student" | "admin"): Promise<void> {
  infoNotice.value = null;
  const code =
    rolePreset === "admin"
      ? "mock:demo-admin:同济演示管理员:user,organizer,kb_admin"
      : "mock:demo-student:同济演示同学:user";
  const ok = await auth.signInWithMock(code);
  if (ok) {
    infoNotice.value =
      rolePreset === "admin"
        ? "已进入离线演示模式（同济演示管理员），仅用于本地预览。"
        : "已进入离线演示模式（同济演示同学），仅用于本地预览。";
  }
}

async function handleLogout(): Promise<void> {
  infoNotice.value = null;
  await auth.signOut();
  infoNotice.value = "已退出当前应用会话。";
}
</script>

<template>
  <HModal
    :open="auth.authModalOpen.value"
    title="同济统一身份认证"
    subtitle="一次官方认证即可自动同步全校核心数据，密码与 Cookie 仅保留在本机官方认证配置中。"
    max-width-class="max-w-lg"
    @close="auth.closeAuthModal()"
  >
    <div class="space-y-4 text-[var(--hud-ink)]">
      <!-- Primary One-Click Unified SSO Hero -->
      <div
        class="rounded-[12px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-4 space-y-3.5"
      >
        <div class="flex items-start justify-between gap-3">
          <div class="flex items-center gap-3 min-w-0">
            <div
              :class="[
                'flex h-10 w-10 shrink-0 items-center justify-center rounded-[10px]',
                auth.isAuthenticated.value
                  ? 'bg-[var(--hud-ok)]/15 text-[var(--hud-ok)]'
                  : 'bg-[var(--hud-blue)]/15 text-[var(--hud-blue)]',
              ]"
            >
              <CheckCircle2 v-if="auth.isAuthenticated.value" class="h-5 w-5" />
              <ShieldCheck v-else class="h-5 w-5" />
            </div>
            <div class="min-w-0">
              <div class="flex flex-wrap items-center gap-1.5">
                <p class="text-[14px] font-semibold text-[var(--hud-ink)] truncate">
                  {{
                    auth.currentUser.value
                      ? auth.currentUser.value.displayName
                      : "一键连接同济校园账号"
                  }}
                </p>
                <template v-if="auth.currentUser.value">
                  <HBadge
                    v-for="role in auth.currentUser.value.roles"
                    :key="role"
                    color="primary"
                    size="sm"
                  >
                    {{ ROLE_LABELS[role] }}
                  </HBadge>
                </template>
              </div>
              <p class="mt-1 text-[12px] leading-[1.5] text-[var(--hud-dim)]">
                在官方 iam.tongji.edu.cn 登录一次，自动同步 1系统课表、Canvas 待办、一卡通与图书馆。
              </p>
            </div>
          </div>

          <HButton
            data-testid="tongji-probe-btn"
            class="shrink-0 whitespace-nowrap"
            variant="bordered"
            color="default"
            size="sm"
            :loading="auth.loadingStatus.value"
            @click="handleProbeRefresh"
          >
            <RefreshCw class="h-3.5 w-3.5" />
            探测状态
          </HButton>
        </div>

        <HButton
          data-testid="tongji-oneclick-login-btn"
          variant="solid"
          color="primary"
          size="lg"
          full-width
          :loading="isInteractiveLoginActive || auth.actionLoading.value"
          @click="handleUnifiedLogin"
        >
          <KeyRound class="h-4 w-4" />
          一键同济统一身份认证登录
        </HButton>

        <!-- Zero-Stutter 3-Stage Live AgentHUD SSO Progress Card -->
        <div
          v-if="isInteractiveLoginActive"
          data-testid="tongji-login-progress-card"
          :data-login-phase="auth.loginPhase.value"
          class="hud-glow-card-upcoming rounded-[10px] border border-[#0a84ff]/38 bg-[#0a84ff]/[0.07] p-3 space-y-2.5"
        >
          <div class="flex items-center justify-between gap-2.5">
            <div class="flex min-w-0 items-center gap-2">
              <Loader2 class="h-3.5 w-3.5 shrink-0 animate-spin text-[#0a84ff]" aria-hidden="true" />
              <p class="truncate text-[12px] font-medium text-[var(--hud-ink)]">
                {{ auth.loginProgressMessage.value || "正在等待官方统一身份认证完成..." }}
              </p>
            </div>

            <button
              type="button"
              data-testid="tongji-login-cancel-btn"
              class="shrink-0 whitespace-nowrap inline-flex items-center gap-1 rounded-[6px] border border-[var(--hud-border-strong)] bg-[var(--hud-card)] px-2.5 py-1 text-[11.5px] font-medium text-[var(--hud-ink)] transition-colors hover:bg-[var(--hud-card-hover)] cursor-pointer"
              @click="handleCancelLogin"
            >
              <X class="h-3 w-3" aria-hidden="true" />
              <span>取消等待</span>
            </button>
          </div>

          <ol class="space-y-1.5 text-[12px]">
            <!-- Stage 1 -->
            <li
              data-testid="tongji-login-stage-1"
              :data-stage-state="isStage1Complete ? 'done' : 'active'"
              class="flex items-center gap-2"
            >
              <CheckCircle2
                v-if="isStage1Complete"
                class="h-3.5 w-3.5 shrink-0 text-[#3ddc84]"
                aria-hidden="true"
              />
              <span
                v-else
                class="relative flex h-3.5 w-3.5 shrink-0 items-center justify-center"
                aria-hidden="true"
              >
                <span class="hud-auth-beacon absolute h-2.5 w-2.5 rounded-full bg-[#0a84ff]/45" />
                <span class="relative h-2 w-2 rounded-full bg-[#0a84ff]" />
              </span>
              <span
                :class="
                  isStage1Complete
                    ? 'font-medium text-[#3ddc84]'
                    : 'font-medium text-[var(--hud-ink)]'
                "
              >
                内置引擎唤起官方认证窗口
              </span>
            </li>

            <!-- Stage 2 -->
            <li
              data-testid="tongji-login-stage-2"
              :data-stage-state="isStage1Complete ? 'active' : 'pending'"
              class="flex items-center gap-2"
            >
              <span
                v-if="isStage1Complete"
                class="relative flex h-3.5 w-3.5 shrink-0 items-center justify-center"
                aria-hidden="true"
              >
                <span class="hud-auth-beacon absolute h-2.5 w-2.5 rounded-full bg-[#0a84ff]/45" />
                <span class="relative h-2 w-2 rounded-full bg-[#0a84ff]" />
              </span>
              <Circle
                v-else
                class="h-3.5 w-3.5 shrink-0 text-[var(--hud-muted)]"
                aria-hidden="true"
              />
              <span
                :class="
                  isStage1Complete
                    ? 'font-semibold text-[var(--hud-ink)]'
                    : 'text-[var(--hud-dim)]'
                "
              >
                在弹出的 iam.tongji.edu.cn 窗口登录一次
              </span>
            </li>

            <!-- Stage 3 -->
            <li
              data-testid="tongji-login-stage-3"
              data-stage-state="pending"
              class="flex items-center gap-2 text-[var(--hud-dim)]"
            >
              <Circle class="h-3.5 w-3.5 shrink-0 text-[var(--hud-muted)]" aria-hidden="true" />
              <span>自动同步课表、Canvas 与一卡通</span>
            </li>
          </ol>
        </div>

        <!-- Compact 4 live service status pills -->
        <div class="grid grid-cols-2 gap-2">
          <div
            v-for="row in siteStatusRows"
            :key="row.key"
            :data-testid="`tongji-site-pill-${row.key}`"
            class="flex items-center justify-between gap-2 rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-card)] px-2.5 py-2"
          >
            <div class="min-w-0">
              <p class="text-[12px] font-medium text-[var(--hud-ink)] truncate">
                {{ row.label }}
              </p>
              <p class="text-[10.5px] text-[var(--hud-muted)] truncate">
                {{ row.sourceLabel }}
              </p>
            </div>
            <HBadge :color="badgeColorForSiteState(row.state)" size="sm" dot>
              {{ labelForSiteState(row.state) }}
            </HBadge>
          </div>
        </div>

        <div class="flex flex-wrap items-center justify-between gap-2 pt-0.5 text-[11px] text-[var(--hud-dim)]">
          <span
            v-if="hasBuiltInCliEngine"
            data-testid="tongji-cli-builtin-badge"
            class="inline-flex items-center gap-1.5 rounded-full border border-[#3ddc84]/30 bg-[#3ddc84]/12 px-2.5 py-0.5 text-[11px] font-medium text-[#3ddc84]"
          >
            <span class="h-1.5 w-1.5 shrink-0 rounded-full bg-[#3ddc84]" aria-hidden="true" />
            <span>内置 tongji-cli 引擎 · 开箱即用</span>
          </span>
          <span
            v-else
            data-testid="tongji-cli-builtin-badge"
            class="inline-flex items-center gap-1.5 rounded-full border border-[var(--hud-border)] bg-[var(--hud-card)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--hud-dim)]"
          >
            <Terminal class="h-3 w-3 shrink-0" aria-hidden="true" />
            <span>离线演示引擎就绪 · 支持本地预览</span>
          </span>

          <a
            href="https://iam.tongji.edu.cn"
            target="_blank"
            rel="noopener noreferrer"
            class="inline-flex items-center gap-1 text-[var(--hud-blue-text)] hover:underline"
          >
            iam.tongji.edu.cn
            <ExternalLink class="h-3 w-3" />
          </a>
        </div>
      </div>

      <!-- Alerts -->
      <div
        v-if="auth.authError.value"
        role="alert"
        class="rounded-[8px] border border-[var(--hud-crit-ring)] bg-[var(--hud-crit-tint)] px-3.5 py-2.5 text-xs text-[var(--hud-crit-text)]"
      >
        {{ auth.authError.value }}
      </div>
      <div
        v-if="infoNotice && !isInteractiveLoginActive"
        class="rounded-[8px] border border-[var(--hud-blue-ring)] bg-[var(--hud-blue-tint)] px-3.5 py-2.5 text-xs text-[var(--hud-ink)]"
      >
        {{ infoNotice }}
      </div>

      <!-- Collapsible Offline Demo Mode Disclosure -->
      <details
        data-testid="offline-demo-disclosure"
        class="group rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-card-subtle)]"
      >
        <summary
          class="flex list-none items-center justify-between gap-2 px-3.5 py-2.5 text-[12px] font-medium text-[var(--hud-dim)] hover:text-[var(--hud-ink)] cursor-pointer select-none"
        >
          <span class="inline-flex items-center gap-1.5">
            <Wrench class="h-3.5 w-3.5" aria-hidden="true" />
            <span>离线演示模式</span>
          </span>
          <ChevronRight
            class="h-3.5 w-3.5 transition-transform duration-150 group-open:rotate-90"
            aria-hidden="true"
          />
        </summary>
        <div class="border-t border-[var(--hud-hairline)] px-3.5 py-3 space-y-2.5">
          <p class="text-[11.5px] leading-[1.5] text-[var(--hud-dim)]">
            无校网或暂未登录官方认证时，可使用本地演示账号快速体验课表、Canvas 与 AI 助手。
          </p>
          <div class="flex flex-wrap gap-2">
            <HButton
              data-testid="mock-login-student"
              variant="bordered"
              color="default"
              size="sm"
              :disabled="auth.actionLoading.value"
              @click="handleMockLogin('student')"
            >
              同济演示同学
            </HButton>
            <HButton
              data-testid="mock-login-admin"
              variant="flat"
              color="default"
              size="sm"
              :disabled="auth.actionLoading.value"
              @click="handleMockLogin('admin')"
            >
              Mock 演示登录（管理员）
            </HButton>
          </div>
        </div>
      </details>
    </div>

    <template #footer>
      <HButton
        v-if="auth.isAuthenticated.value"
        data-testid="tongji-logout-btn"
        variant="flat"
        color="danger"
        size="sm"
        :loading="auth.actionLoading.value"
        @click="handleLogout"
      >
        <LogOut class="h-3.5 w-3.5" />
        退出登录
      </HButton>
      <HButton variant="bordered" color="default" size="sm" @click="auth.closeAuthModal()">
        完成
      </HButton>
    </template>
  </HModal>
</template>
