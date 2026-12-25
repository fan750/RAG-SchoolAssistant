<script setup lang="ts">
import { computed, ref } from "vue";
import {
  CheckCircle2,
  ExternalLink,
  KeyRound,
  LogOut,
  RefreshCw,
  ShieldCheck,
  Terminal,
  Wrench,
} from "lucide-vue-next";

import type { TongjiLoginSite } from "../api/auth";
import { useAuthStore } from "../composables/useAuthStore";
import { ROLE_LABELS } from "../types/domain";
import HBadge, { type BadgeColor } from "./ui/HBadge.vue";
import HButton from "./ui/HButton.vue";
import HModal from "./ui/HModal.vue";

const auth = useAuthStore();

const selectedSite = ref<TongjiLoginSite>("jw");
const displayNameInput = ref("");
const infoNotice = ref<string | null>(null);

const siteOptions: readonly { readonly id: TongjiLoginSite; readonly label: string; readonly hint: string }[] = [
  { id: "jw", label: "1系统教务", hint: "课表、成绩、学分与教务通知" },
  { id: "canvas", label: "Canvas 作业", hint: "近期作业、逾期提醒与课程" },
  { id: "all", label: "全部站点", hint: "同时连接教务与 Canvas" },
];

const siteStatusRows = computed(() => {
  const sites = auth.authStatus.value?.sites;
  return [
    { key: "jw", label: "1系统教务", state: sites?.jw ?? "unknown" },
    { key: "canvas", label: "Canvas 课程", state: sites?.canvas ?? "unknown" },
    { key: "space", label: "空间预约", state: sites?.space ?? "unknown" },
    { key: "card", label: "一卡通", state: sites?.card ?? "unknown" },
  ];
});

function badgeColorForSiteState(state: string): BadgeColor {
  if (state === "authenticated" || state === "ok") return "success";
  if (state === "login_required" || state === "not_logged_in" || state === "expired") return "warning";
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

async function handleTongjiLogin(): Promise<void> {
  infoNotice.value =
    "正在唤起同济大学官方统一身份认证窗口（iam.tongji.edu.cn），请在浏览器中完成登录后等待自动同步...";
  const ok = await auth.signInWithTongji(
    selectedSite.value,
    displayNameInput.value.trim() || undefined,
  );
  if (ok) {
    infoNotice.value = "已完成同济统一身份认证并建立本地安全会话。";
  } else {
    infoNotice.value = null;
  }
}

async function handleProbeRefresh(): Promise<void> {
  infoNotice.value = "正在通过 tongji-cli 探测各校园站点登录态...";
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
    infoNotice.value = "已通过开发模式 Mock SSO 登录，当前会话仅用于离线调试。";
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
    subtitle="密码与 Cookie 仅保留在官方认证浏览器配置中，系统仅以只读方式查询校务数据。"
    max-width-class="max-w-xl"
    @close="auth.closeAuthModal()"
  >
    <div class="space-y-4 text-[var(--hud-ink)]">
      <!-- Current session card -->
      <div class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-4">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div class="flex items-center gap-3">
            <div
              :class="[
                'flex h-9 w-9 items-center justify-center rounded-[8px]',
                auth.isAuthenticated.value
                  ? 'bg-[var(--hud-ok)]/15 text-[var(--hud-ok)]'
                  : 'bg-[var(--hud-blue)]/15 text-[var(--hud-blue)]',
              ]"
            >
              <CheckCircle2 v-if="auth.isAuthenticated.value" class="h-4.5 w-4.5" />
              <ShieldCheck v-else class="h-4.5 w-4.5" />
            </div>
            <div>
              <p class="text-[13.5px] font-semibold text-[var(--hud-ink)]">
                {{
                  auth.currentUser.value
                    ? auth.currentUser.value.displayName
                    : "尚未登录校园应用会话"
                }}
              </p>
              <div class="mt-1 flex flex-wrap items-center gap-1.5">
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
                <span v-else class="text-xs text-[var(--hud-dim)]">
                  登录后可查看个人课表、作业、成绩与多轮 AI 问答
                </span>
              </div>
            </div>
          </div>

          <HButton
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

        <!-- 4 official site badges -->
        <div class="mt-3.5 grid grid-cols-2 gap-2 sm:grid-cols-4">
          <div
            v-for="row in siteStatusRows"
            :key="row.key"
            class="flex items-center justify-between rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-card)] px-2.5 py-2"
          >
            <span class="text-xs font-medium text-[var(--hud-ink)]">{{ row.label }}</span>
            <HBadge :color="badgeColorForSiteState(row.state)" size="sm" dot>
              {{ labelForSiteState(row.state) }}
            </HBadge>
          </div>
        </div>

        <div class="mt-3 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--hud-dim)]">
          <span class="inline-flex items-center gap-1">
            <Terminal class="h-3.5 w-3.5" />
            tongji-cli：{{
              auth.authStatus.value?.cliInstalled ? "已检测到本地命令" : "未检测到（可使用 Mock SSO 调试）"
            }}
          </span>
          <a
            href="https://1.tongji.edu.cn"
            target="_blank"
            rel="noopener noreferrer"
            class="inline-flex items-center gap-1 text-[var(--hud-blue)] hover:underline"
          >
            前往 1.tongji.edu.cn
            <ExternalLink class="h-3 w-3" />
          </a>
        </div>
      </div>

      <!-- Alerts -->
      <div
        v-if="auth.authError.value"
        role="alert"
        class="rounded-[8px] border border-[var(--hud-crit)]/35 bg-[var(--hud-crit)]/12 px-3.5 py-2.5 text-xs text-[var(--hud-crit)]"
      >
        {{ auth.authError.value }}
      </div>
      <div
        v-if="infoNotice"
        class="rounded-[8px] border border-[var(--hud-blue)]/35 bg-[var(--hud-blue)]/12 px-3.5 py-2.5 text-xs text-[var(--hud-ink)]"
      >
        {{ infoNotice }}
      </div>

      <!-- Primary Tongji IAM login -->
      <div class="space-y-3">
        <div class="flex items-center justify-between">
          <h3 class="text-[11px] font-semibold uppercase tracking-wider text-[var(--hud-muted)]">
            官方同济统一身份认证
          </h3>
          <span class="font-mono text-[11px] text-[var(--hud-muted)]">iam.tongji.edu.cn</span>
        </div>

        <div class="grid grid-cols-1 gap-2 sm:grid-cols-3">
          <button
            v-for="opt in siteOptions"
            :key="opt.id"
            type="button"
            :class="[
              'rounded-[8px] border p-3 text-left transition-colors cursor-pointer',
              selectedSite === opt.id
                ? 'border-[var(--hud-blue)] bg-[var(--hud-blue)]/12 ring-1 ring-[var(--hud-blue)]/30'
                : 'border-[var(--hud-border)] bg-[var(--hud-card)] hover:bg-[var(--hud-card-hover)]',
            ]"
            @click="selectedSite = opt.id"
          >
            <p class="text-xs font-semibold text-[var(--hud-ink)]">{{ opt.label }}</p>
            <p class="mt-0.5 text-[11px] text-[var(--hud-dim)]">{{ opt.hint }}</p>
          </button>
        </div>

        <div>
          <label for="tongji-display-name" class="block text-xs font-medium text-[var(--hud-dim)]">
            显示昵称（可选，默认使用系统昵称，不存储学号明文）
          </label>
          <input
            id="tongji-display-name"
            v-model="displayNameInput"
            type="text"
            maxlength="32"
            placeholder="例如：嘉定同学"
            class="mt-1.5 w-full rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-3 py-2 text-[13px] text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:border-[var(--hud-blue)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue)]/25"
          />
        </div>

        <HButton
          variant="solid"
          color="primary"
          size="lg"
          full-width
          :loading="auth.actionLoading.value"
          @click="handleTongjiLogin"
        >
          <KeyRound class="h-4 w-4" />
          同济统一身份认证登录
        </HButton>
      </div>

      <!-- Secondary Dev-Mode Mock SSO -->
      <div class="rounded-[10px] border border-dashed border-[var(--hud-border)] bg-[var(--hud-sidebar)]/70 p-4">
        <div class="flex items-center justify-between gap-2">
          <div class="flex items-center gap-2">
            <Wrench class="h-4 w-4 text-[var(--hud-dim)]" />
            <span class="text-xs font-semibold text-[var(--hud-ink)]">开发模式 · Mock SSO 离线调试登录</span>
          </div>
          <HBadge color="default" size="sm">仅本地开发 / 演示</HBadge>
        </div>
        <p class="mt-1.5 text-xs text-[var(--hud-dim)]">
          无校网或未登录官方浏览器时，可通过本地 Mock 回调建立会话体验 AI 助手与知识审核流程。
        </p>
        <div class="mt-3 flex flex-wrap gap-2">
          <HButton
            variant="flat"
            color="default"
            size="sm"
            :disabled="auth.actionLoading.value"
            @click="handleMockLogin('admin')"
          >
            Mock 演示登录（含知识管理员权限）
          </HButton>
          <HButton
            variant="bordered"
            color="default"
            size="sm"
            :disabled="auth.actionLoading.value"
            @click="handleMockLogin('student')"
          >
            Mock 普通学生登录
          </HButton>
        </div>
      </div>
    </div>

    <template #footer>
      <HButton
        v-if="auth.isAuthenticated.value"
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
