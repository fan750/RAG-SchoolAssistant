import {
  type CourseExploreData,
  type CourseExploreItem,
  type CoursePkSection,
  TONGJI_CAMPUSES,
  exploreCampusCourses,
  fetchCourseReviews,
} from "../api/campus_deep";

const weekday = /(?:星期|周|礼拜)([一二三四五六日天])/;
const periods = new Map<string, [number, number]>([["上午", [1, 4]], ["下午", [5, 8]], ["晚上", [9, 12]]]);
const noWrittenExam = /(?:不要|不想要?|不需要|不用|避免|免|没有|无)(?:期末)?笔试/;
const highRating = /高分(?!子|辨)|高评分|评分高|口碑好/;

export function parseCoursePreferences(input: string) {
  const text = input.replace(/晚间/g, "晚上");
  const day = weekday.exec(text)?.[1]?.replace("天", "日");
  const period = text.match(/上午|下午|晚上/)?.[0];
  const campus = TONGJI_CAMPUSES.find(name => name !== "未知" && text.includes(name));
  const skipExam = noWrittenExam.test(text);
  const byRating = highRating.test(text);
  if (!day && !period && !campus && !skipExam && !byRating) return null;
  const keyword = text.replace(weekday, "").replace(period ?? "", "")
    .replace(/(?:四平路?|嘉定|彰武|沪西)(?:校区)?/, "")
    .replace(noWrittenExam, "").replace(highRating, "")
    .replace(/请|帮我|推荐|想选|想上|找一?门|一门|有空|优先|最好|[?？,，。\s]/g, "")
    .replace(/^[的在]+|的?课程?$|的$/g, "");
  const labels = [day && "周" + day, period, campus, byRating && "评分优先", skipExam && "不要笔试"];
  return { keyword, day, period, campus, skipExam, labels: labels.filter(Boolean).join(" · ") };
}

type Preferences = NonNullable<ReturnType<typeof parseCoursePreferences>>;
type Match = { course: CourseExploreItem; details: string; excerpt: string; pending: number };

function timeMatch(schedule: string | null, { day, period }: Preferences): boolean | null {
  if (!day && !period) return true;
  const [start, end] = periods.get(period ?? "") ?? [1, 12];
  const ranges = schedule?.replace(/星期|礼拜/g, "周").replace(/周天/g, "周日")
    .matchAll(/周([一二三四五六日])\s*第?\s*(\d{1,2})(?:\s*[-~至到—－]\s*(\d{1,2}))?\s*节/g);
  let known = false;
  for (const [, name, first, last] of ranges ?? []) {
    known = true;
    if (day && name !== day) continue;
    if (Number(first) >= start && Number(last ?? first) <= end) return true;
  }
  return known ? false : null;
}

function teacherNames(teachers: string) {
  return teachers.replace(/\s*[(（][^）)]*[）)]/g, "").split(/[、,，]/).map(name => name.trim());
}

function matchCourse(
  course: CourseExploreItem, sections: readonly CoursePkSection[], reviews: readonly string[], prefs: Preferences,
): Match | null {
  const reasons: string[] = [];
  const pending: string[] = [];
  const teachers = teacherNames(course.teacher ?? "");
  const candidates = sections.filter(section =>
    !course.teacher || !section.teacher || teacherNames(section.teacher).some(name => teachers.includes(name)),
  );
  const suitable = candidates.filter(section =>
    (!prefs.campus || !section.campuses?.length || section.campuses.includes(prefs.campus))
    && timeMatch(section.schedule, prefs) !== false,
  );
  if (candidates.length && !suitable.length) return null;
  const section = suitable.find(row => (!prefs.campus || row.campuses?.includes(prefs.campus))
    && timeMatch(row.schedule, prefs) && (!course.teacher || row.teacher)) ?? suitable[0];
  if (prefs.day || prefs.period) {
    if (section?.schedule && timeMatch(section.schedule, prefs)) reasons.push(section.schedule);
    else pending.push("课时");
    if (course.teacher && !section?.teacher) pending.push("教师");
  }
  if (prefs.campus) {
    if (section?.campuses?.includes(prefs.campus)) reasons.push(prefs.campus);
    else if (!section && course.campuses?.length && !course.campuses.includes(prefs.campus)) return null;
    else pending.push("校区");
  }
  let excerpt = "";
  if (prefs.skipExam) {
    const lines = reviews.flatMap(body => body.split(/[。！\n]/)).filter(line => line.includes("笔试"));
    const negative = /(?:不需要|没有|无需|不用|无|免)(?:期末)?笔试/g;
    const withoutExam = lines.find(line => line.match(negative));
    const withExam = lines.find(line => /(?:需要|有|安排|进行|期末)笔试/.test(line.replace(negative, "")));
    if (withExam && !withoutExam) return null;
    if (withoutExam && !withExam) reasons.push("评语提到免笔试");
    else pending.push("笔试");
    excerpt = withoutExam && withExam ? [withoutExam, withExam].join("。") : withoutExam ?? lines[0] ?? "";
  }
  if (course.rating === null) pending.push("评分");
  if (pending.length) reasons.push(pending.join("、") + "待确认");
  return { course, details: reasons.join(" · "), excerpt, pending: pending.length };
}

export async function recommendCourses(data: CourseExploreData, prefs: Preferences, signal: AbortSignal) {
  const compare = (a: CourseExploreItem, b: CourseExploreItem) =>
    (b.rating ?? -1) - (a.rating ?? -1) || (b.reviewCount ?? 0) - (a.reviewCount ?? 0);
  const courses = [...data.courses].sort(compare);
  const needsSections = prefs.day || prefs.period || prefs.campus;
  const checked = needsSections || prefs.skipExam ? courses.slice(0, 5) : courses;
  const sections = new Map<string, Promise<readonly CoursePkSection[]>>();
  for (const { code } of checked) {
    if (!needsSections || !code || sections.has(code)) continue;
    const rows = data.pkSections.filter(row => row.courseCode === code && row.schedule);
    sections.set(code, rows.length ? Promise.resolve(rows) : exploreCampusCourses(code, { sections: true, signal })
      .then(result => result.ok && ["ok", "partial"].includes(result.value.status)
        ? result.value.data?.pkSections ?? [] : []).catch(() => []));
  }
  const matches = await Promise.all(checked.map(async course => {
    const reviews = prefs.skipExam && /^\d+$/.test(course.id)
      ? await fetchCourseReviews(course.id, { signal }).catch(() => null) : null;
    const rows = course.code ? await sections.get(course.code) : undefined;
    const bodies = reviews?.ok && ["ok", "partial"].includes(reviews.value.status) ? reviews.value.data : null;
    return matchCourse(course, rows ?? [], bodies ?? [], prefs);
  }));
  const ranked = matches.filter((row): row is Match => row !== null)
    .sort((a, b) => a.pending - b.pending || compare(a.course, b.course));
  const scope = courses.length > checked.length ? `仅比较评分前 ${checked.length} 门` : "";
  return { ranked, labels: [data.query, prefs.labels, scope].filter(Boolean).join(" · ") };
}
