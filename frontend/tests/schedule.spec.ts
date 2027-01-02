import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils";
import { nextTick } from "vue";
import { afterEach, expect, it, vi } from "vitest";
import { parseTongjiAuthStatus } from "../src/api/auth";
import { createFallbackStudentBoard } from "../src/api/studentBoard";
import ScheduleInbox from "../src/components/workbench/ScheduleInbox.vue";
import { useAuthStore } from "../src/composables/useAuthStore";
import { calendarFile, parseSchedule, scheduleConflicts } from "../src/utils/schedule";

const now = new Date("2027-01-03T01:00:00+08:00");
const board = createFallbackStudentBoard();

enableAutoUnmount(afterEach);
afterEach(() => {
  useAuthStore().resetForTests();
  localStorage.clear();
  vi.unstubAllGlobals();
});

it("reads Shanghai dates, natural-language clocks and meeting rooms", () => {
  expect(parseSchedule("明天14:30-16:20 在南楼310开组会", now)).toEqual({
    date: "2027-01-04", start: "14:30", end: "16:20", place: "南楼310", title: "开组会",
  });
  expect(parseSchedule("班级通知群\n09:45\n明天14:30-16:20 在南楼310开组会", now)).toMatchObject({
    date: "2027-01-04", start: "14:30", end: "16:20", title: "开组会",
  });
  expect(parseSchedule("下周五下午两点半在济事楼 201 开会", now)).toEqual({
    date: "2027-01-08", start: "14:30", end: "", place: "济事楼 201", title: "开会",
  });
  expect(parseSchedule("标题：实验安排\n时间：2027年1月5日 09：30 至 11：00\n地点：南楼 101", now)).toEqual({
    date: "2027-01-05", start: "09:30", end: "11:00", place: "南楼 101", title: "实验安排",
  });
});

it("reports overlapping classes and personal plans, leaving adjacent times free", () => {
  const timetable = {
    ...board, generatedAt: now.toISOString(),
    weekTimetable: { ...board.weekTimetable, courses: [{
      id: "a", courseName: "线代", shortName: "线代", teacher: "", room: "", campus: "",
      weekday: 7, startSection: 1, endSection: 2, timeRange: "", isCurrent: false, isNext: false,
    }] },
  };
  const exam = parseSchedule("今天 9:30-10:30 考试", now);
  const plans = [{ id: "p", ...parseSchedule("今天 10:00 开会", now) }];
  expect(scheduleConflicts(exam, plans, timetable)).toEqual({ checked: true, names: ["线代", "开会"] });
  expect(scheduleConflicts({ ...exam, start: "09:35", end: "10:00" }, plans, timetable).names).toEqual([]);
  expect(scheduleConflicts({ ...exam, date: "2027-01-04" }, [], timetable).checked).toBe(false);
});

it("exports the confirmed event with stable UTC times and escaped calendar text", () => {
  const event = { id: "one", title: "讨论,修改;提交", place: "南楼", date: "2027-01-03", start: "07:00", end: "09:00" };
  expect(calendarFile(event, now)).toContain(
    "DTSTART:20270102T230000Z\r\nDTEND:20270103T010000Z\r\nSUMMARY:讨论\\,修改\\;提交\r\nLOCATION:南楼",
  );
});

function signIn(suffix: string) {
  const status = parseTongjiAuthStatus({
    app_authenticated: true, cli_installed: true, sites: {}, checked_at: now.toISOString(),
    user: { user_id: "00000000-0000-4000-8000-0000000000" + suffix, display_name: "同名", roles: ["user"] },
  });
  if (!status.ok) throw Error(status.reason);
  useAuthStore().authStatus.value = status.value;
}

it("edits a dropped notice before saving and isolates the saved list by account", async () => {
  signIn("21");
  const panel = mount(ScheduleInbox, { props: { board, now }, global: { stubs: { teleport: true } } });
  window.dispatchEvent(new CustomEvent("hud-schedule-drop", { detail: "今天 9:30 例会" }));
  await nextTick();
  expect(panel.get<HTMLInputElement>("form input").element.value).toBe("例会");
  expect(panel.find("article").exists()).toBe(false);
  await panel.get("form input").setValue("研究组周会");
  await panel.get("form").trigger("submit");
  expect(panel.get("article").text()).toContain("研究组周会");
  signIn("22");
  await nextTick();
  expect(panel.find("article").exists()).toBe(false);
  signIn("21");
  await nextTick();
  await panel.get("article button:last-child").trigger("click");
  expect(panel.find("article").exists()).toBe(false);
});

it("keeps pasted screenshots local until AI is requested, retaining the source on error", async () => {
  const fetcher = vi.fn(async () => Response.json({ text: "" }));
  vi.stubGlobal("fetch", fetcher);
  const panel = mount(ScheduleInbox, { props: { board, now, embedded: true } });
  panel.vm.acceptDrop("");
  await nextTick();
  const file = new File(["test"], "photo.png", { type: "image/png" });
  await panel.get("textarea").trigger("paste", { clipboardData: { files: [file] } });
  await vi.waitFor(() => expect(panel.find("img").exists()).toBe(true));
  expect(fetcher).not.toHaveBeenCalled();
  await panel.get("textarea + div button:last-child").trigger("click");
  await flushPromises();
  expect(fetcher).toHaveBeenCalledOnce();
  expect(panel.get("[role=alert]").text()).toContain("未读到");
  expect(panel.find("img").exists()).toBe(true);
});
