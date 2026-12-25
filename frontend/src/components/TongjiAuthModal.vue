<script setup lang="ts">
import { computed, ref } from "vue";
import {
  CheckCircle2,
  ChevronRight,
  ExternalLink,
  KeyRound,
  LogOut,
  RefreshCw,
  ShieldCheck,
  Terminal,
  Wrench,
} from "lucide-vue-next";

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
  infoNotice.value =
    "正在唤起同济大学官方统一身份认证窗口（iam.tongji.edu.cn），请完成登录后等待自动同步...";
  const ok = await auth.signInWithTongji("all");
  if (ok) {
    infoNotice.value = "已完成同济统一身份认证，正在自动同步课表、Canvas 与校园卡数据。";
  } else {
    infoNotice.value = null;
  }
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
          :loading="auth.actionLoading.value"
          @click="handleUnifiedLogin"
        >
          <KeyRound class="h-4 w-4" />
          一键同济统一身份认证登录
        </HButton>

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
          <span class="inline-flex items-center gap-1">
            <Terminal class="h-3.5 w-3.5" />
            tongji-cli：{{
              auth.authStatus.value?.cliInstalled ? "已检测到本地命令" : "未检测到（可使用离线演示模式）"
            }}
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
        v-if="infoNotice"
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
