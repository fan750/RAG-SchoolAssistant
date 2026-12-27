import { ref, type Ref } from "vue";

import {
  AGENT_HUD_GLOW_DEFAULTS,
  type GlowEffect,
  type GlowStyle,
  isGlowEffect,
  isGlowStyle,
} from "../components/hud/glow/glow-motion";
import {
  type FetchOptions,
  type ParseResult,
  clampInt,
  fail,
  isRecord,
  lenientList,
  ok,
  pickFirstBoolean,
  pickFirstNumber,
  pickFirstString,
  requestJson,
} from "./guards";

const NEXT_CLASS_STATES = [
  "in_progress", "upcoming", "done_today", "auth_required", "syncing", "unavailable",
] as const;
export type NextClassState = (typeof NEXT_CLASS_STATES)[number];
export type TodoUrgency = "critical" | "high" | "medium" | "low";
export type EdgeDockSide = "edge-right" | "edge-left";
export type TimetableWeekMode = "this" | "next";
export type StudentBoardRefresh = "all" | "jw" | "canvas" | "card" | "dorm" | "yourtj";

export interface StudentAuthState {
  readonly authenticated: boolean;
  readonly tongjiConnected: boolean;
  readonly userName: string | null;
  readonly sites: Readonly<Record<string, string>>;
}

export interface StudentClassBanner {
  readonly state: NextClassState;
  readonly courseName: string;
  readonly statusLabel: string;
  readonly timeRange: string;
  readonly room: string;
  readonly sectionLabel: string;
  readonly campus: string;
  readonly progressPercent: number;
}

export interface StudentCourseSlot {
  readonly id: string;
  readonly courseName: string;
  readonly shortName: string;
  readonly teacher: string;
  readonly room: string;
  readonly campus: string;
  readonly date?: string | null;
  readonly weekday: number;
  readonly startSection: number;
  readonly endSection: number;
  readonly timeRange: string;
  readonly isCurrent: boolean;
  readonly isNext: boolean;
}

export interface StudentWeekTimetable {
  readonly semesterLabel: string;
  readonly weekNumber: number | null;
  readonly weekMode: TimetableWeekMode;
  readonly todayWeekday: number;
  readonly courses: readonly StudentCourseSlot[];
}

export interface StudentCanvasTodoItem {
  readonly id: string;
  readonly title: string;
  readonly courseId?: string;
  readonly courseName: string;
  readonly dueAt: string | null;
  readonly dueLabel: string;
  readonly urgency: TodoUrgency;
  readonly submitted: boolean;
  readonly submissionKnown?: boolean;
  readonly url: string;
}

export interface StudentCanvasTodos {
  readonly status: string;
  readonly totalPending: number;
  readonly overdueCount: number;
  readonly overdueKnown?: boolean;
  readonly officialUrl: string;
  readonly items: readonly StudentCanvasTodoItem[];
}

export interface StudentCardBalance {
  readonly status: string;
  readonly balanceText: string;
  readonly subtitle: string;
  readonly officialUrl: string;
}

export interface StudentDormBalance {
  readonly status: string;
  readonly electricityText: string;
  readonly waterText: string;
  readonly roomLabel: string;
  readonly notice: string | null;
}

export interface YourtjHotItem {
  readonly id: string;
  readonly title: string;
  readonly category: string;
  readonly author: string;
  readonly replyCount: number;
  readonly viewCount: number;
  readonly likeCount: number;
  readonly url: string;
}

export interface StudentYourtjHot {
  readonly status: string;
  readonly officialUrl: string;
  readonly items: readonly YourtjHotItem[];
}

export interface StudentBoardSource {
  readonly status: string;
  readonly fetchedAt: string | null;
  readonly refreshing: boolean;
}

export interface StudentBoardData {
  readonly generatedAt: string;
  readonly sources?: Readonly<Record<string, StudentBoardSource>>;
  readonly isDemoData: boolean;
  readonly authState: StudentAuthState;
  readonly currentOrNextClass: StudentClassBanner;
  readonly weekTimetable: StudentWeekTimetable;
  readonly canvasTodos: StudentCanvasTodos;
  readonly cardBalance: StudentCardBalance;
  readonly dormBalance: StudentDormBalance;
  readonly yourtjHot: StudentYourtjHot;
}

export interface DormLocationsData {
  readonly status: string;
  readonly campuses: readonly string[];
  readonly buildings: readonly string[];
  readonly floors: readonly string[];
  readonly rooms: readonly string[];
  readonly notice: string | null;
}

export interface StudentPrefsState {
  readonly dormCampus: string;
  readonly dormBuilding: string;
  readonly dormFloor: string;
  readonly dormRoom: string;
  readonly edgeSide: EdgeDockSide;
  readonly demoMode: boolean;
  readonly glowEnabled: boolean;
  readonly glowStyle: GlowStyle;
  readonly glowEffect: GlowEffect;
}

const PREFS_STORAGE_KEY = "tongji_hud_student_prefs_v1";
const TODO_URGENCIES = ["critical", "high", "medium", "low"] as const;

const DEFAULT_PREFS: StudentPrefsState = {
  dormCampus: "",
  dormBuilding: "",
  dormFloor: "",
  dormRoom: "",
  edgeSide: "edge-right",
  demoMode: false,
  glowEnabled: true,
  glowStyle: AGENT_HUD_GLOW_DEFAULTS.style,
  glowEffect: AGENT_HUD_GLOW_DEFAULTS.effect,
};

function readStoredPrefs(): StudentPrefsState {
  if (typeof window === "undefined") return DEFAULT_PREFS;
  try {
    const raw = window.localStorage.getItem(PREFS_STORAGE_KEY);
    if (!raw) return DEFAULT_PREFS;
    const parsed: unknown = JSON.parse(raw);
    if (!isRecord(parsed)) return DEFAULT_PREFS;
    const rawEdge = parsed["edgeSide"];
    return {
      dormCampus: typeof parsed["dormCampus"] === "string" ? parsed["dormCampus"] : "",
      dormBuilding: typeof parsed["dormBuilding"] === "string" ? parsed["dormBuilding"] : "",
      dormFloor: typeof parsed["dormFloor"] === "string" ? parsed["dormFloor"] : "",
      dormRoom: typeof parsed["dormRoom"] === "string" ? parsed["dormRoom"] : "",
      edgeSide: rawEdge === "edge-left" || rawEdge === "edge-right" ? rawEdge : "edge-right",
      demoMode: typeof parsed["demoMode"] === "boolean" ? parsed["demoMode"] : false,
      glowEnabled: typeof parsed["glowEnabled"] === "boolean" ? parsed["glowEnabled"] : DEFAULT_PREFS.glowEnabled,
      glowStyle: isGlowStyle(parsed["glowStyle"]) ? parsed["glowStyle"] : AGENT_HUD_GLOW_DEFAULTS.style,
      glowEffect: isGlowEffect(parsed["glowEffect"]) ? parsed["glowEffect"] : AGENT_HUD_GLOW_DEFAULTS.effect,
    };
  } catch {
    return DEFAULT_PREFS;
  }
}

const sharedPrefs: Ref<StudentPrefsState> = ref<StudentPrefsState>(readStoredPrefs());
let storageListenerBound = false;

export interface StudentPrefsStore {
  readonly prefs: Ref<StudentPrefsState>;
  updatePrefs: (patch: Partial<StudentPrefsState>) => void;
  setDormBinding: (campus: string, building: string, floor: string, room: string) => void;
  clearDormBinding: () => void;
  setEdgeSide: (side: EdgeDockSide) => void;
  setDemoMode: (enabled: boolean) => void;
  setGlowEnabled: (enabled: boolean) => void;
  setGlowStyle: (style: GlowStyle) => void;
  setGlowEffect: (effect: GlowEffect) => void;
}

export function useStudentPrefs(): StudentPrefsStore {
  if (typeof window !== "undefined" && !storageListenerBound) {
    storageListenerBound = true;
    window.addEventListener("storage", (event: StorageEvent) => {
      if (event.key === PREFS_STORAGE_KEY) sharedPrefs.value = readStoredPrefs();
    });
  }
  const updatePrefs = (patch: Partial<StudentPrefsState>): void => {
    const next: StudentPrefsState = { ...sharedPrefs.value, ...patch };
    sharedPrefs.value = next;
    try {
      if (typeof window !== "undefined") window.localStorage.setItem(PREFS_STORAGE_KEY, JSON.stringify(next));
    } catch {
      // Ignore storage quota errors cleanly.
    }
  };
  return {
    prefs: sharedPrefs,
    updatePrefs,
    setDormBinding: (c, b, f, r) =>
      updatePrefs({ dormCampus: c.trim(), dormBuilding: b.trim(), dormFloor: f.trim(), dormRoom: r.trim() }),
    clearDormBinding: () => updatePrefs({ dormCampus: "", dormBuilding: "", dormFloor: "", dormRoom: "" }),
    setEdgeSide: (edgeSide) => updatePrefs({ edgeSide }),
    setDemoMode: (demoMode) => updatePrefs({ demoMode }),
    setGlowEnabled: (glowEnabled) => updatePrefs({ glowEnabled }),
    setGlowStyle: (glowStyle) => updatePrefs({ glowStyle }),
    setGlowEffect: (glowEffect) => updatePrefs({ glowEffect }),
  };
}

export function createFallbackStudentBoard(): StudentBoardData {
  return {
    generatedAt: new Date().toISOString(),
    isDemoData: false,
    authState: {
      authenticated: false,
      tongjiConnected: false,
      userName: null,
      sites: { jw: "unverified", canvas: "unverified", card: "unverified", space: "unverified" },
    },
    currentOrNextClass: {
      state: "auth_required",
      courseName: "点击登录同济认证",
      statusLabel: "未登录",
      timeRange: "同步课表与 Canvas",
      room: "",
      sectionLabel: "",
      campus: "",
      progressPercent: 0,
    },
    weekTimetable: {
      semesterLabel: "",
      weekNumber: null,
      weekMode: "this",
      todayWeekday: new Date().getDay() === 0 ? 7 : new Date().getDay(),
      courses: [],
    },
    canvasTodos: { status: "login_required", totalPending: 0, overdueCount: 0, officialUrl: "https://canvas.tongji.edu.cn/", items: [] },
    cardBalance: { status: "login_required", balanceText: "--", subtitle: "登录后同步余额", officialUrl: "https://yikatong.tongji.edu.cn/" },
    dormBalance: { status: "unconfigured", electricityText: "--", waterText: "--", roomLabel: "未绑定寝室", notice: "前往设置绑定寝室查水电" },
    yourtjHot: { status: "unavailable", officialUrl: "https://f.yourtj.de/?sort=hot", items: [] },
  };
}

function rec(value: unknown): Record<string, unknown> {
  return isRecord(value) ? value : {};
}

function isoDate(value: string | null): string | null {
  if (!value || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const date = new Date(value);
  // Date 会把不存在的日期（如 2 月 30 日）自动进位到下个月。
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === value ? value : null;
}

export function parseStudentBoard(raw: unknown): ParseResult<StudentBoardData> {
  if (!isRecord(raw)) return fail("学生看板响应格式无效");
  const rawAuth = rec(raw["auth_state"]);
  const rawBanner = rec(raw["current_or_next_class"]);
  const rawWeek = rec(raw["week_timetable"]);
  const rawCanvas = rec(raw["canvas_todos"]);
  const rawCard = rec(raw["card_balance"]);
  const rawDorm = rec(raw["dorm_balance"]);
  const rawHot = rec(raw["yourtj_hot"]);

  const sources: Record<string, StudentBoardSource> = {};
  for (const [name, value] of Object.entries(rec(raw["sources"]))) {
    if (!isRecord(value)) continue;
    sources[name] = {
      status: pickFirstString(value, ["status"]) ?? "unavailable",
      fetchedAt: pickFirstString(value, ["fetched_at", "fetchedAt"]),
      refreshing: pickFirstBoolean(value, ["refreshing"]) ?? false,
    };
  }

  const sites: Record<string, string> = {};
  if (isRecord(rawAuth["sites"])) {
    for (const [k, v] of Object.entries(rawAuth["sites"])) {
      if (typeof v === "string") sites[k] = v;
    }
  }

  const courses: readonly StudentCourseSlot[] = lenientList(rawWeek["courses"], [], (r, idx) => {
    const courseName = pickFirstString(r, ["course_name", "courseName"]);
    if (courseName === null) return null;
    const start = pickFirstNumber(r, ["start_section", "startSection"]) ?? 1;
    const end = pickFirstNumber(r, ["end_section", "endSection"]) ?? start + 1;
    return {
      id: pickFirstString(r, ["id"]) ?? `course-${idx}`,
      courseName,
      shortName: pickFirstString(r, ["short_name", "shortName"]) ?? courseName.slice(0, 6),
      teacher: pickFirstString(r, ["teacher"]) ?? "",
      room: pickFirstString(r, ["room"]) ?? "",
      campus: pickFirstString(r, ["campus"]) ?? "",
      date: isoDate(pickFirstString(r, ["date"])),
      weekday: clampInt(pickFirstNumber(r, ["weekday"]) ?? 1, 1, 7),
      startSection: clampInt(start, 1, 12),
      endSection: clampInt(end, 1, 12),
      timeRange: pickFirstString(r, ["time_range", "timeRange"]) ?? "",
      isCurrent: pickFirstBoolean(r, ["is_current", "isCurrent"]) ?? false,
      isNext: pickFirstBoolean(r, ["is_next", "isNext"]) ?? false,
    };
  });

  const todos: readonly StudentCanvasTodoItem[] = lenientList(rawCanvas["items"], [], (r, idx) => {
    const title = pickFirstString(r, ["title"]);
    if (title === null) return null;
    const courseId = pickFirstString(r, ["course_id", "courseId"]);
    const submitted = pickFirstBoolean(r, ["submitted"]);
    const u = pickFirstString(r, ["urgency"]);
    const urgency: TodoUrgency = u !== null && (TODO_URGENCIES as readonly string[]).includes(u) ? (u as TodoUrgency) : "medium";
    return {
      id: pickFirstString(r, ["id"]) ?? `todo-${idx}`,
      title,
      ...(courseId === null ? {} : { courseId }),
      courseName: pickFirstString(r, ["course_name", "courseName"]) ?? "Canvas",
      dueAt: pickFirstString(r, ["due_at", "dueAt"]),
      dueLabel: pickFirstString(r, ["due_label", "dueLabel"]) ?? "待定",
      urgency,
      submitted: submitted ?? false,
      submissionKnown: submitted !== null && (pickFirstBoolean(r, ["submission_known", "submissionKnown"]) ?? true),
      url: pickFirstString(r, ["url"]) ?? "https://canvas.tongji.edu.cn/",
    };
  });

  const hotItems: readonly YourtjHotItem[] = lenientList(rawHot["items"], [], (r, idx) => {
    const title = pickFirstString(r, ["title"]);
    if (title === null) return null;
    return {
      id: pickFirstString(r, ["id"]) ?? `hot-${idx}`,
      title,
      category: pickFirstString(r, ["category"]) ?? "热议",
      author: pickFirstString(r, ["author"]) ?? "",
      replyCount: Math.max(0, Math.round(pickFirstNumber(r, ["reply_count", "replyCount"]) ?? 0)),
      viewCount: Math.max(0, Math.round(pickFirstNumber(r, ["view_count", "viewCount"]) ?? 0)),
      likeCount: Math.max(0, Math.round(pickFirstNumber(r, ["like_count", "likeCount"]) ?? 0)),
      url: pickFirstString(r, ["url"]) ?? "https://f.yourtj.de/?sort=hot",
    };
  });

  const bannerState = NEXT_CLASS_STATES.find((state) => state === rawBanner["state"]) ?? "unavailable";
  const bannerPlaceholder =
    bannerState === "syncing" ? "正在同步课表" :
    bannerState === "auth_required" ? "请登录同济认证" : "课表暂不可用";
  const wMode = pickFirstString(rawWeek, ["week_mode", "weekMode"]);
  const weekNumber = pickFirstNumber(rawWeek, ["week_number", "weekNumber"]);
  const generatedAt = pickFirstString(raw, ["generated_at", "generatedAt"]);
  return ok({
    generatedAt: generatedAt && isoDate(generatedAt.slice(0, 10)) && Number.isFinite(Date.parse(generatedAt))
      ? generatedAt : new Date().toISOString(),
    sources,
    isDemoData: pickFirstBoolean(raw, ["is_demo_data", "isDemoData"]) ?? false,
    authState: {
      authenticated: pickFirstBoolean(rawAuth, ["authenticated"]) ?? false,
      tongjiConnected: pickFirstBoolean(rawAuth, ["tongji_connected", "tongjiConnected"]) ?? false,
      userName: pickFirstString(rawAuth, ["user_name", "userName"]),
      sites,
    },
    currentOrNextClass: {
      state: bannerState,
      courseName: pickFirstString(rawBanner, ["course_name", "courseName"]) ?? bannerPlaceholder,
      statusLabel: pickFirstString(rawBanner, ["status_label", "statusLabel"]) ?? "",
      timeRange: pickFirstString(rawBanner, ["time_range", "timeRange"]) ?? "",
      room: pickFirstString(rawBanner, ["room"]) ?? "",
      sectionLabel: pickFirstString(rawBanner, ["section_label", "sectionLabel"]) ?? "",
      campus: pickFirstString(rawBanner, ["campus"]) ?? "",
      progressPercent: clampInt(pickFirstNumber(rawBanner, ["progress_percent"]) ?? 0, 0, 100),
    },
    weekTimetable: {
      semesterLabel: pickFirstString(rawWeek, ["semester_label", "semesterLabel"]) ?? "",
      weekNumber: weekNumber !== null && Number.isInteger(weekNumber) && weekNumber > 0 ? weekNumber : null,
      weekMode: wMode === "next" ? "next" : "this",
      todayWeekday: clampInt(pickFirstNumber(rawWeek, ["today_weekday"]) ?? 1, 1, 7),
      courses,
    },
    canvasTodos: {
      status: pickFirstString(rawCanvas, ["status"]) ?? "unavailable",
      totalPending: Math.max(0, Math.round(
        pickFirstNumber(rawCanvas, ["total_pending", "totalPending"]) ??
          todos.filter((item) => item.submissionKnown && !item.submitted).length,
      )),
      overdueCount: Math.max(0, Math.round(pickFirstNumber(rawCanvas, ["overdue_count", "overdueCount"]) ?? 0)),
      overdueKnown: pickFirstBoolean(rawCanvas, ["overdue_known", "overdueKnown"]) ?? false,
      officialUrl: pickFirstString(rawCanvas, ["official_url", "officialUrl"]) ?? "https://canvas.tongji.edu.cn/",
      items: todos,
    },
    cardBalance: {
      status: pickFirstString(rawCard, ["status"]) ?? "unavailable",
      balanceText: pickFirstString(rawCard, ["balance_text", "balanceText"]) ?? "--",
      subtitle: pickFirstString(rawCard, ["subtitle"]) ?? "校园一卡通",
      officialUrl: pickFirstString(rawCard, ["official_url", "officialUrl"]) ?? "https://yikatong.tongji.edu.cn/",
    },
    dormBalance: {
      status: pickFirstString(rawDorm, ["status"]) ?? "unconfigured",
      electricityText: pickFirstString(rawDorm, ["electricity_text", "electricityText"]) ?? "--",
      waterText: pickFirstString(rawDorm, ["water_text", "waterText"]) ?? "--",
      roomLabel: pickFirstString(rawDorm, ["room_label", "roomLabel"]) ?? "未绑定寝室",
      notice: pickFirstString(rawDorm, ["notice"]),
    },
    yourtjHot: {
      status: pickFirstString(rawHot, ["status"]) ?? "unavailable",
      officialUrl: pickFirstString(rawHot, ["official_url", "officialUrl"]) ?? "https://f.yourtj.de/?sort=hot",
      items: hotItems,
    },
  });
}

export interface FetchStudentBoardParams {
  readonly week?: TimetableWeekMode;
  readonly refresh?: StudentBoardRefresh;
  readonly demo?: boolean;
  readonly dormCampus?: string;
  readonly dormBuilding?: string;
  readonly dormFloor?: string;
  readonly dormRoom?: string;
}

export async function fetchStudentBoard(
  params: FetchStudentBoardParams = {},
  options?: FetchOptions,
): Promise<ParseResult<StudentBoardData>> {
  const qs = new URLSearchParams();
  if (params.week) qs.set("week", params.week);
  if (params.refresh) qs.set("refresh", params.refresh);
  if (params.demo) qs.set("demo", "true");
  if (params.dormCampus) qs.set("dorm_campus", params.dormCampus);
  if (params.dormBuilding) qs.set("dorm_building", params.dormBuilding);
  if (params.dormFloor) qs.set("dorm_floor", params.dormFloor);
  if (params.dormRoom) qs.set("dorm_room", params.dormRoom);
  const query = qs.toString();
  try {
    return await requestJson(
      query.length > 0 ? `/api/v1/hud/student-board?${query}` : "/api/v1/hud/student-board",
      parseStudentBoard,
      options,
    );
  } catch (err: unknown) {
    return fail(err instanceof Error ? err.message : "网络连接失败");
  }
}

export async function fetchDormLocations(
  params: { readonly campus?: string; readonly building?: string; readonly floor?: string } = {},
  options?: FetchOptions,
): Promise<ParseResult<DormLocationsData>> {
  const qs = new URLSearchParams();
  if (params.campus) qs.set("campus", params.campus);
  if (params.building) qs.set("building", params.building);
  if (params.floor) qs.set("floor", params.floor);
  const query = qs.toString();
  const readStrs = (obj: Record<string, unknown>, key: string): readonly string[] =>
    Array.isArray(obj[key]) ? obj[key].filter((x): x is string => typeof x === "string" && x.length > 0) : [];
  try {
    return await requestJson(
      query.length > 0 ? `/api/v1/hud/dorm-locations?${query}` : "/api/v1/hud/dorm-locations",
      (raw) =>
        isRecord(raw)
          ? ok({
              status: pickFirstString(raw, ["status"]) ?? "unavailable",
              campuses: readStrs(raw, "campuses"),
              buildings: readStrs(raw, "buildings"),
              floors: readStrs(raw, "floors"),
              rooms: readStrs(raw, "rooms"),
              notice: pickFirstString(raw, ["notice"]),
            })
          : fail("宿舍目录响应格式无效"),
      options,
    );
  } catch (err: unknown) {
    return fail(err instanceof Error ? err.message : "网络连接失败");
  }
}
