<script setup lang="ts">
import { computed } from "vue";
import { useAuthStore } from "../composables/useAuthStore";
import { siteStateBadgeColor, siteStateLabel } from "../utils/campusFormat";
import TongjiLoginProgressCard from "./TongjiLoginProgressCard.vue";
import HBadge from "./ui/HBadge.vue";
import HButton from "./ui/HButton.vue";
import HModal from "./ui/HModal.vue";
import MagpieIcon from "./ui/MagpieIcon.vue";

const auth = useAuthStore();
const loginActive = computed(() =>
  auth.loginPhase.value === "launching_browser" || auth.loginPhase.value === "waiting_user_login",
);
const services = [
  { key: "jw", icon: "clock", label: "1系统教务" },
  { key: "canvas", icon: "rules", label: "Canvas 课程" },
  { key: "card", icon: "gauge", label: "一卡通" },
  { key: "space", icon: "library", label: "空间预约" },
] as const;

const dialogTitle = computed(() => {
  if (loginActive.value) return "同济统一身份认证";
  return auth.currentUser.value?.displayName ?? "登录同济";
});
</script>

<template>
  <HModal
    :open="auth.authModalOpen.value"
    :title="dialogTitle"
    max-width-class="max-w-md"
    @close="auth.closeAuthModal()"
  >
    <div class="space-y-4 pb-2">
      <TongjiLoginProgressCard
        v-if="loginActive"
        :login-phase="auth.loginPhase.value"
        :progress-message="auth.loginProgressMessage.value"
        @cancel="auth.cancelInteractiveSignIn()"
      />
      <template v-else>
        <p v-if="auth.authError.value" role="alert" class="text-sm text-danger-soft-foreground">
          {{ auth.authError.value }}
        </p>
        <HButton
          data-testid="tongji-oneclick-login-btn"
          :variant="auth.isAuthenticated.value ? 'flat' : 'solid'"
          size="lg"
          full-width
          :loading="auth.actionLoading.value"
          @click="auth.startInteractiveSignIn()"
        >
          {{ auth.isAuthenticated.value ? "重新认证" : "同济统一身份认证登录" }}
        </HButton>
        <div class="space-y-1">
          <div
            v-for="row in services"
            :key="row.key"
            :data-testid="`tongji-site-pill-${row.key}`"
            class="flex items-center justify-between gap-3 py-1.5 text-[13px]"
          >
            <span class="inline-flex items-center gap-2">
              <MagpieIcon :name="row.icon" :size="14" class="text-muted" />
              {{ row.label }}
            </span>
            <HBadge :color="siteStateBadgeColor(auth.sites.value[row.key])" size="sm" dot>
              {{ siteStateLabel(auth.sites.value[row.key], { key: row.key, coreAuthenticated: auth.isAuthenticated.value }) }}
            </HBadge>
          </div>
        </div>
        <div class="flex flex-wrap items-center justify-between gap-2">
          <details data-testid="offline-demo-disclosure" class="group text-xs">
            <summary class="flex cursor-pointer list-none items-center gap-1 py-1.5 text-muted hover:text-foreground">
              离线演示
              <MagpieIcon name="chev-right" :size="11" class="group-open:rotate-90" />
            </summary>
            <div class="flex gap-2 py-1.5">
              <HButton
                data-testid="mock-login-student"
                variant="flat"
                color="default"
                size="sm"
                :disabled="auth.actionLoading.value"
                @click="auth.signInWithMock('mock:demo-student:同济演示同学:user')"
              >
                学生
              </HButton>
              <HButton
                data-testid="mock-login-admin"
                variant="flat"
                color="default"
                size="sm"
                :disabled="auth.actionLoading.value"
                @click="auth.signInWithMock('mock:demo-admin:同济演示管理员:user,organizer,kb_admin')"
              >
                管理员
              </HButton>
            </div>
          </details>
          <HButton
            v-if="auth.isAuthenticated.value"
            data-testid="tongji-logout-btn"
            variant="ghost"
            color="danger"
            size="sm"
            :disabled="auth.actionLoading.value"
            @click="auth.signOut()"
          >
            退出登录
          </HButton>
        </div>
      </template>
    </div>
  </HModal>
</template>
