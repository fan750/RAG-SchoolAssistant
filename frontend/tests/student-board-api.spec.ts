import { describe, expect, it } from "vitest";

import { createFallbackStudentBoard, fetchStudentBoard, parseStudentBoard } from "../src/api/studentBoard";

describe("Student board transport", () => {
  it("does not invent a teaching week before the timetable is available", () => {
    expect(createFallbackStudentBoard().weekTimetable.weekNumber).toBeNull();
    for (const week_number of [null, undefined, 0, -1, 2.5]) {
      expect(parseStudentBoard({ week_timetable: { week_number } })).toMatchObject({
        ok: true, value: { weekTimetable: { weekNumber: null, semesterLabel: "" } },
      });
    }
  });

  it.each(["syncing", "unavailable"])("keeps %s separate from an empty timetable", (state) => {
    const result = parseStudentBoard({
      generated_at: "2026-12-26T19:00:00Z",
      current_or_next_class: { state },
      sources: {
        jw: { status: state, fetched_at: null, refreshing: state === "syncing" },
        canvas: { status: "ok", fetched_at: "2026-12-26T18:55:00Z", refreshing: true },
      },
    });
    expect(result).toMatchObject({
      ok: true,
      value: {
        currentOrNextClass: { state, courseName: expect.not.stringContaining("登录") },
        sources: {
          jw: { status: state, fetchedAt: null },
          canvas: { status: "ok", fetchedAt: "2026-12-26T18:55:00Z", refreshing: true },
        },
      },
    });
  });

  it("preserves assignment IDs and excludes unconfirmed submissions from fallback totals", () => {
    const result = parseStudentBoard({
      canvas_todos: {
        overdue_known: true,
        items: [
          { id: 31, title: "实验报告", course_id: 50, submitted: false },
          { id: 32, title: "练习", submitted: true },
          { id: 33, title: "课堂作业", submitted: null },
          { id: 34, title: "课程设计", submitted: false, submission_known: false },
        ],
      },
    });
    expect(result).toMatchObject({
      ok: true,
      value: {
        canvasTodos: {
          totalPending: 1,
          overdueKnown: true,
          items: [
            { id: "31", courseId: "50", submitted: false, submissionKnown: true },
            { submitted: true, submissionKnown: true },
            { submissionKnown: false },
            { submissionKnown: false },
          ],
        },
      },
    });
  });

  it("keeps a missing overdue query distinct from a confirmed zero", () => {
    expect(parseStudentBoard({ canvas_todos: { status: "syncing" } })).toMatchObject({
      ok: true,
      value: { canvasTodos: { overdueKnown: false } },
    });
  });

  it("requests an explicit refresh only on the intended read", async () => {
    const requests: string[] = [];
    const fetcher: typeof fetch = async (url) => {
      requests.push(String(url));
      return Response.json({});
    };
    const params = { week: "next", dormCampus: "嘉定" } as const;
    await fetchStudentBoard({ ...params, refresh: "canvas" }, { fetcher });
    await fetchStudentBoard(params, { fetcher });
    expect(requests.map((url) => Object.fromEntries(new URL(url, "http://localhost").searchParams)))
      .toEqual([
        { week: "next", dorm_campus: "嘉定", refresh: "canvas" },
        { week: "next", dorm_campus: "嘉定" },
      ]);
  });
});
