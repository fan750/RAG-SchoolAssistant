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
  buildRequestInit,
  isRecord,
  pickFirstNumber,
  pickFirstString,
  readHttpErrorMessage,
} from "./guards";

function pickFirstBoolean(obj: Record<string, unknown>, keys: readonly string[]): boolean | null {
  for (const key of keys) {
    const val = obj[key];
    if (typeof val === "boolean") {
      return val;
    }
  }
  return null;
}

export type NextClassState = "in_progress" | "upcoming" | "done_today" | "auth_required";
export type TodoUrgency = "critical" | "high" | "medium" | "low";
export type EdgeDockSide = "edge-right" | "edge-left";
export type TimetableWeekMode = "this" | "next";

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
  readonly weekday: number;
  readonly startSection: number;
  readonly endSection: number;
  readonly timeRange: string;
  readonly isCurrent: boolean;
  readonly isNext: boolean;
}

export interface StudentWeekTimetable {
  readonly semesterLabel: string;
  readonly weekNumber: number;
  readonly weekMode: TimetableWeekMode;
  readonly todayWeekday: number;
  readonly courses: readonly StudentCourseSlot[];
}

export interface StudentCanvasTodoItem {
  readonly id: string;
  readonly title: string;
  readonly courseName: string;
  readonly dueAt: string | null;
  readonly dueLabel: string;
  readonly urgency: TodoUrgency;
  readonly submitted: boolean;
  readonly url: string;
}

export interface StudentCanvasTodos {
  readonly status: string;
  readonly totalPending: number;
  readonly overdueCount: number;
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

export interface StudentBoardData {
  readonly generatedAt: string;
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

function isNextClassState(value: unknown): value is NextClassState {
  return (
    value === "in_progress" ||
    value === "upcoming" ||
    value === "done_today" ||
    value === "auth_required"
  );
}

function isTodoUrgency(value: unknown): value is TodoUrgency {
  return value === "critical" || value === "high" || value === "medium" || value === "low";
}

function isEdgeDockSide(value: unknown): value is EdgeDockSide {
  return value === "edge-right" || value === "edge-left";
}

function isTimetableWeekMode(value: unknown): value is TimetableWeekMode {
  return value === "this" || value === "next";
}

function readStoredPrefs(): StudentPrefsState {
  if (typeof window === "undefined") {
    return DEFAULT_PREFS;
  }
  try {
    const raw = window.localStorage.getItem(PREFS_STORAGE_KEY);
    if (!raw) return DEFAULT_PREFS;
    const parsed: unknown = JSON.parse(raw);
    if (!isRecord(parsed)) return DEFAULT_PREFS;
    const rawEdge = parsed["edgeSide"];
    const rawGlowStyle = parsed["glowStyle"];
    const rawGlowEffect = parsed["glowEffect"];
    return {
      dormCampus: typeof parsed["dormCampus"] === "string" ? parsed["dormCampus"] : "",
      dormBuilding: typeof parsed["dormBuilding"] === "string" ? parsed["dormBuilding"] : "",
      dormFloor: typeof parsed["dormFloor"] === "string" ? parsed["dormFloor"] : "",
      dormRoom: typeof parsed["dormRoom"] === "string" ? parsed["dormRoom"] : "",
      edgeSide: isEdgeDockSide(rawEdge) ? rawEdge : "edge-right",
      demoMode: typeof parsed["demoMode"] === "boolean" ? parsed["demoMode"] : false,
      glowEnabled:
        typeof parsed["glowEnabled"] === "boolean" ? parsed["glowEnabled"] : true,
      glowStyle: isGlowStyle(rawGlowStyle)
        ? rawGlowStyle
        : AGENT_HUD_GLOW_DEFAULTS.style,
      glowEffect: isGlowEffect(rawGlowEffect)
        ? rawGlowEffect
        : AGENT_HUD_GLOW_DEFAULTS.effect,
    };
  } catch {
    return DEFAULT_PREFS;
  }
}

function persistPrefs(next: StudentPrefsState): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(PREFS_STORAGE_KEY, JSON.stringify(next));
  } catch {
    // Ignore storage quota / private-browsing errors cleanly.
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
      if (event.key === PREFS_STORAGE_KEY) {
        sharedPrefs.value = readStoredPrefs();
      }
    });
  }

  function updatePrefs(patch: Partial<StudentPrefsState>): void {
    const next: StudentPrefsState = {
      ...sharedPrefs.value,
      ...patch,
    };
    sharedPrefs.value = next;
    persistPrefs(next);
  }

  function setDormBinding(campus: string, building: string, floor: string, room: string): void {
    updatePrefs({
      dormCampus: campus.trim(),
      dormBuilding: building.trim(),
      dormFloor: floor.trim(),
      dormRoom: room.trim(),
    });
  }

  function clearDormBinding(): void {
    updatePrefs({
      dormCampus: "",
      dormBuilding: "",
      dormFloor: "",
      dormRoom: "",
    });
  }

  function setEdgeSide(side: EdgeDockSide): void {
    updatePrefs({ edgeSide: side });
  }

  function setDemoMode(enabled: boolean): void {
    updatePrefs({ demoMode: enabled });
  }

  function setGlowEnabled(enabled: boolean): void {
    updatePrefs({ glowEnabled: enabled });
  }

  function setGlowStyle(style: GlowStyle): void {
    updatePrefs({ glowStyle: style });
  }

  function setGlowEffect(effect: GlowEffect): void {
    updatePrefs({ glowEffect: effect });
  }

  return {
    prefs: sharedPrefs,
    updatePrefs,
    setDormBinding,
    clearDormBinding,
    setEdgeSide,
    setDemoMode,
    setGlowEnabled,
    setGlowStyle,
    setGlowEffect,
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
      semesterLabel: "同济大学",
      weekNumber: 1,
      weekMode: "this",
      todayWeekday: new Date().getDay() === 0 ? 7 : new Date().getDay(),
      courses: [],
    },
    canvasTodos: {
      status: "login_required",
      totalPending: 0,
      overdueCount: 0,
      officialUrl: "https://canvas.tongji.edu.cn/",
      items: [],
    },
    cardBalance: {
      status: "login_required",
      balanceText: "--",
      subtitle: "登录后同步余额",
      officialUrl: "https://yikatong.tongji.edu.cn/",
    },
    dormBalance: {
      status: "unconfigured",
      electricityText: "--",
      waterText: "--",
      roomLabel: "未绑定寝室",
      notice: "前往设置绑定寝室查水电",
    },
    yourtjHot: {
      status: "unavailable",
      officialUrl: "https://f.yourtj.de/?sort=hot",
      items: [],
    },
  };
}

function parseSitesMap(raw: unknown): Readonly<Record<string, string>> {
  const result: Record<string, string> = {};
  if (!isRecord(raw)) return result;
  for (const [key, value] of Object.entries(raw)) {
    if (typeof value === "string") {
      result[key] = value;
    }
  }
  return result;
}

function parseCourseSlot(raw: unknown, idx: number): StudentCourseSlot | null {
  if (!isRecord(raw)) return null;
  const courseName = pickFirstString(raw, ["course_name", "courseName"]);
  if (courseName === null) return null;
  const weekday = pickFirstNumber(raw, ["weekday"]) ?? 1;
  const startSection = pickFirstNumber(raw, ["start_section", "startSection"]) ?? 1;
  const endSection = pickFirstNumber(raw, ["end_section", "endSection"]) ?? startSection + 1;
  return {
    id: pickFirstString(raw, ["id"]) ?? `course-${idx}`,
    courseName,
    shortName: pickFirstString(raw, ["short_name", "shortName"]) ?? courseName.slice(0, 6),
    teacher: pickFirstString(raw, ["teacher"]) ?? "",
    room: pickFirstString(raw, ["room"]) ?? "",
    campus: pickFirstString(raw, ["campus"]) ?? "",
    weekday: Math.max(1, Math.min(7, Math.round(weekday))),
    startSection: Math.max(1, Math.min(12, Math.round(startSection))),
    endSection: Math.max(1, Math.min(12, Math.round(endSection))),
    timeRange: pickFirstString(raw, ["time_range", "timeRange"]) ?? "",
    isCurrent: pickFirstBoolean(raw, ["is_current", "isCurrent"]) ?? false,
    isNext: pickFirstBoolean(raw, ["is_next", "isNext"]) ?? false,
  };
}

function parseCanvasTodo(raw: unknown, idx: number): StudentCanvasTodoItem | null {
  if (!isRecord(raw)) return null;
  const title = pickFirstString(raw, ["title"]);
  if (title === null) return null;
  const rawUrgency = pickFirstString(raw, ["urgency"]);
  return {
    id: pickFirstString(raw, ["id"]) ?? `todo-${idx}`,
    title,
    courseName: pickFirstString(raw, ["course_name", "courseName"]) ?? "Canvas",
    dueAt: pickFirstString(raw, ["due_at", "dueAt"]),
    dueLabel: pickFirstString(raw, ["due_label", "dueLabel"]) ?? "待定",
    urgency: isTodoUrgency(rawUrgency) ? rawUrgency : "medium",
    submitted: pickFirstBoolean(raw, ["submitted"]) ?? false,
    url: pickFirstString(raw, ["url"]) ?? "https://canvas.tongji.edu.cn/",
  };
}

function parseYourtjHotItem(raw: unknown, idx: number): YourtjHotItem | null {
  if (!isRecord(raw)) return null;
  const title = pickFirstString(raw, ["title"]);
  if (title === null) return null;
  const rawId = raw["id"];
  const id =
    typeof rawId === "string"
      ? rawId
      : typeof rawId === "number" && Number.isFinite(rawId)
        ? String(rawId)
        : `hot-${idx}`;
  return {
    id,
    title,
    category: pickFirstString(raw, ["category"]) ?? "热议",
    author: pickFirstString(raw, ["author"]) ?? "",
    replyCount: Math.max(0, Math.round(pickFirstNumber(raw, ["reply_count", "replyCount"]) ?? 0)),
    viewCount: Math.max(0, Math.round(pickFirstNumber(raw, ["view_count", "viewCount"]) ?? 0)),
    likeCount: Math.max(0, Math.round(pickFirstNumber(raw, ["like_count", "likeCount"]) ?? 0)),
    url: pickFirstString(raw, ["url"]) ?? "https://f.yourtj.de/?sort=hot",
  };
}

export function parseStudentBoard(raw: unknown): ParseResult<StudentBoardData> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "学生看板响应格式无效" };
  }

  const rawAuth = isRecord(raw["auth_state"]) ? raw["auth_state"] : {};
  const rawBanner = isRecord(raw["current_or_next_class"]) ? raw["current_or_next_class"] : {};
  const rawWeek = isRecord(raw["week_timetable"]) ? raw["week_timetable"] : {};
  const rawCanvas = isRecord(raw["canvas_todos"]) ? raw["canvas_todos"] : {};
  const rawCard = isRecord(raw["card_balance"]) ? raw["card_balance"] : {};
  const rawDorm = isRecord(raw["dorm_balance"]) ? raw["dorm_balance"] : {};
  const rawHot = isRecord(raw["yourtj_hot"]) ? raw["yourtj_hot"] : {};

  const bannerState = pickFirstString(rawBanner, ["state"]);
  const weekMode = pickFirstString(rawWeek, ["week_mode", "weekMode"]);

  const coursesRaw = Array.isArray(rawWeek["courses"]) ? rawWeek["courses"] : [];
  const courses: StudentCourseSlot[] = [];
  for (let i = 0; i < coursesRaw.length; i += 1) {
    const item = parseCourseSlot(coursesRaw[i], i);
    if (item !== null) courses.push(item);
  }

  const todosRaw = Array.isArray(rawCanvas["items"]) ? rawCanvas["items"] : [];
  const todos: StudentCanvasTodoItem[] = [];
  for (let i = 0; i < todosRaw.length; i += 1) {
    const item = parseCanvasTodo(todosRaw[i], i);
    if (item !== null) todos.push(item);
  }

  const hotRaw = Array.isArray(rawHot["items"]) ? rawHot["items"] : [];
  const hotItems: YourtjHotItem[] = [];
  for (let i = 0; i < hotRaw.length; i += 1) {
    const item = parseYourtjHotItem(hotRaw[i], i);
    if (item !== null) hotItems.push(item);
  }

  return {
    ok: true,
    value: {
      generatedAt:
        pickFirstString(raw, ["generated_at", "generatedAt"]) ?? new Date().toISOString(),
      isDemoData: pickFirstBoolean(raw, ["is_demo_data", "isDemoData"]) ?? false,
      authState: {
        authenticated: pickFirstBoolean(rawAuth, ["authenticated"]) ?? false,
        tongjiConnected:
          pickFirstBoolean(rawAuth, ["tongji_connected", "tongjiConnected"]) ?? false,
        userName: pickFirstString(rawAuth, ["user_name", "userName"]),
        sites: parseSitesMap(rawAuth["sites"]),
      },
      currentOrNextClass: {
        state: isNextClassState(bannerState) ? bannerState : "auth_required",
        courseName: pickFirstString(rawBanner, ["course_name", "courseName"]) ?? "点击登录同济认证",
        statusLabel: pickFirstString(rawBanner, ["status_label", "statusLabel"]) ?? "未登录",
        timeRange: pickFirstString(rawBanner, ["time_range", "timeRange"]) ?? "",
        room: pickFirstString(rawBanner, ["room"]) ?? "",
        sectionLabel: pickFirstString(rawBanner, ["section_label", "sectionLabel"]) ?? "",
        campus: pickFirstString(rawBanner, ["campus"]) ?? "",
        progressPercent: Math.max(
          0,
          Math.min(100, Math.round(pickFirstNumber(rawBanner, ["progress_percent"]) ?? 0)),
        ),
      },
      weekTimetable: {
        semesterLabel:
          pickFirstString(rawWeek, ["semester_label", "semesterLabel"]) ?? "同济大学",
        weekNumber: Math.max(1, Math.round(pickFirstNumber(rawWeek, ["week_number"]) ?? 1)),
        weekMode: isTimetableWeekMode(weekMode) ? weekMode : "this",
        todayWeekday: Math.max(
          1,
          Math.min(7, Math.round(pickFirstNumber(rawWeek, ["today_weekday"]) ?? 1)),
        ),
        courses,
      },
      canvasTodos: {
        status: pickFirstString(rawCanvas, ["status"]) ?? "unavailable",
        totalPending: Math.max(
          0,
          Math.round(pickFirstNumber(rawCanvas, ["total_pending", "totalPending"]) ?? todos.length),
        ),
        overdueCount: Math.max(
          0,
          Math.round(pickFirstNumber(rawCanvas, ["overdue_count", "overdueCount"]) ?? 0),
        ),
        officialUrl:
          pickFirstString(rawCanvas, ["official_url", "officialUrl"]) ??
          "https://canvas.tongji.edu.cn/",
        items: todos,
      },
      cardBalance: {
        status: pickFirstString(rawCard, ["status"]) ?? "unavailable",
        balanceText: pickFirstString(rawCard, ["balance_text", "balanceText"]) ?? "--",
        subtitle: pickFirstString(rawCard, ["subtitle"]) ?? "校园一卡通",
        officialUrl:
          pickFirstString(rawCard, ["official_url", "officialUrl"]) ??
          "https://yikatong.tongji.edu.cn/",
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
        officialUrl:
          pickFirstString(rawHot, ["official_url", "officialUrl"]) ??
          "https://f.yourtj.de/?sort=hot",
        items: hotItems,
      },
    },
  };
}

export interface FetchStudentBoardParams {
  readonly week?: TimetableWeekMode;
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
  if (params.demo) qs.set("demo", "true");
  if (params.dormCampus) qs.set("dorm_campus", params.dormCampus);
  if (params.dormBuilding) qs.set("dorm_building", params.dormBuilding);
  if (params.dormFloor) qs.set("dorm_floor", params.dormFloor);
  if (params.dormRoom) qs.set("dorm_room", params.dormRoom);

  const query = qs.toString();
  const url = query.length > 0 ? `/api/v1/hud/student-board?${query}` : "/api/v1/hud/student-board";
  const fetcher = options?.fetcher ?? fetch;
  try {
    const res = await fetcher(url, buildRequestInit({ method: "GET", signal: options?.signal }));
    if (!res.ok) {
      return { ok: false, reason: await readHttpErrorMessage(res) };
    }
    const raw: unknown = await res.json();
    return parseStudentBoard(raw);
  } catch (err: unknown) {
    return { ok: false, reason: err instanceof Error ? err.message : "网络连接失败" };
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
  const url =
    query.length > 0 ? `/api/v1/hud/dorm-locations?${query}` : "/api/v1/hud/dorm-locations";
  const fetcher = options?.fetcher ?? fetch;
  try {
    const res = await fetcher(url, buildRequestInit({ method: "GET", signal: options?.signal }));
    if (!res.ok) {
      return { ok: false, reason: await readHttpErrorMessage(res) };
    }
    const raw: unknown = await res.json();
    if (!isRecord(raw)) {
      return { ok: false, reason: "宿舍目录响应格式无效" };
    }
    const readStrArray = (key: string): readonly string[] => {
      const val = raw[key];
      if (!Array.isArray(val)) return [];
      return val.filter((item): item is string => typeof item === "string" && item.length > 0);
    };
    return {
      ok: true,
      value: {
        status: pickFirstString(raw, ["status"]) ?? "unavailable",
        campuses: readStrArray("campuses"),
        buildings: readStrArray("buildings"),
        floors: readStrArray("floors"),
        rooms: readStrArray("rooms"),
        notice: pickFirstString(raw, ["notice"]),
      },
    };
  } catch (err: unknown) {
    return { ok: false, reason: err instanceof Error ? err.message : "网络连接失败" };
  }
}
