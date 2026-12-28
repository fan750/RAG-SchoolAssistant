import type { TongjiCampus } from "../api/campus_deep";
import type { BadgeColor } from "../components/ui/HBadge.vue";

export type EvalModeKey = "keyword" | "vector" | "hybrid";

export interface EvalModeMeta {
  readonly label: string;
  readonly fullLabel: string;
  readonly shortLabel: string;
  readonly color: string;
  readonly barClass: string;
  readonly badgeColor: "default" | "secondary" | "primary";
}

export const EVAL_MODE_META: Readonly<Record<EvalModeKey, EvalModeMeta>> = {
  keyword: {
    label: "Keyword",
    fullLabel: "Keyword 关键词",
    shortLabel: "Keyword",
    color: "#98989d",
    barClass: "bg-[var(--hud-dim)]",
    badgeColor: "default",
  },
  vector: {
    label: "Vector",
    fullLabel: "Vector 向量语义",
    shortLabel: "Vector",
    color: "#b699eb",
    barClass: "bg-[var(--hud-purple,#b699eb)]",
    badgeColor: "secondary",
  },
  hybrid: {
    label: "Hybrid RRF",
    fullLabel: "Hybrid RRF 融合",
    shortLabel: "Hybrid",
    color: "#3ddc84",
    barClass: "bg-[var(--hud-blue,#0a84ff)]",
    badgeColor: "primary",
  },
};

const CAMPUS_BADGE_COLORS: Readonly<Record<TongjiCampus, BadgeColor>> = {
  四平: "primary",
  嘉定: "secondary",
  彰武: "success",
  沪西: "warning",
  未知: "default",
};

export function campusBadgeColor(campus: TongjiCampus): BadgeColor {
  return CAMPUS_BADGE_COLORS[campus];
}

export function siteStateBadgeColor(state: string): BadgeColor {
  if (state === "authenticated" || state === "ok") return "success";
  if (state === "login_required" || state === "not_logged_in" || state === "expired") {
    return "warning";
  }
  if (state === "unavailable" || state === "error") return "danger";
  return "default";
}

export function siteStateLabel(
  state: string,
  options?: { readonly key?: string; readonly coreAuthenticated?: boolean },
): string {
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
      return options?.key === "space" && options.coreAuthenticated === true
        ? "按需连接"
        : "待检测";
  }
}

export function toPercentValue(rate: number): number {
  const normalized = rate <= 1 ? rate * 100 : rate;
  return Math.max(0, Math.min(100, normalized));
}

export function formatPercent(rate: number): string {
  return `${toPercentValue(rate).toFixed(1)}%`;
}

export function isSafeExternalUrl(url: string): boolean {
  return url.startsWith("https://") || url.startsWith("http://");
}
