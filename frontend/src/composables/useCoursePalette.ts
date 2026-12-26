/** Deterministic calm OKLCH pastel tints for timetable course blocks (Workbench + State 2 HUD). */

const WORKBENCH_COURSE_TONES: readonly string[] = [
  "bg-[var(--hud-cyan-tint)] hover:bg-[var(--hud-cyan-tint-hover)]",
  "bg-[var(--hud-purple-tint)] hover:bg-[var(--hud-purple-tint-hover)]",
  "bg-[var(--hud-teal-tint)] hover:bg-[var(--hud-teal-tint-hover)]",
  "bg-[var(--hud-amber-tint)] hover:bg-[var(--hud-amber-tint-hover)]",
  "bg-[var(--hud-rose-tint)] hover:bg-[var(--hud-rose-tint-hover)]",
  "bg-accent-soft/75 hover:bg-accent-soft",
] as const;

const HUD_MINI_COURSE_TONES: readonly string[] = [
  "bg-[#38bdf8]/16 text-[#bae6fd] hover:bg-[#38bdf8]/24",
  "bg-[#a78bfa]/16 text-[#ddd6fe] hover:bg-[#a78bfa]/24",
  "bg-[#34d399]/15 text-[#bbf7d0] hover:bg-[#34d399]/22",
  "bg-[#fbbf24]/15 text-[#fde68a] hover:bg-[#fbbf24]/22",
  "bg-[#fb7185]/15 text-[#fecdd3] hover:bg-[#fb7185]/22",
  "bg-[#60a5fa]/16 text-[#bfdbfe] hover:bg-[#60a5fa]/24",
] as const;

function hashCourseKey(name: string): number {
  let hash = 2166136261;
  for (let i = 0; i < name.length; i += 1) {
    hash ^= name.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  return Math.abs(hash);
}

export function workbenchCourseToneClass(courseName: string): string {
  const idx = hashCourseKey(courseName.trim()) % WORKBENCH_COURSE_TONES.length;
  return WORKBENCH_COURSE_TONES[idx] ?? WORKBENCH_COURSE_TONES[0] ?? "bg-surface-secondary";
}

export function hudMiniCourseToneClass(courseName: string): string {
  const idx = hashCourseKey(courseName.trim()) % HUD_MINI_COURSE_TONES.length;
  return HUD_MINI_COURSE_TONES[idx] ?? HUD_MINI_COURSE_TONES[0] ?? "bg-[#2e313c] text-[#ededf1]";
}
