import { flushPromises, mount } from "@vue/test-utils";
import { defineComponent, ref } from "vue";
import { afterEach, describe, expect, it, vi } from "vitest";

import { parseStudentBoard, type TimetableWeekMode } from "../src/api/studentBoard";
import CommandPalette from "../src/components/CommandPalette.vue";
import { shareSearchBoard } from "../src/composables/useBoardSearch";
import { useCommandPalette } from "../src/composables/useCommandPalette";
import { searchBoard } from "../src/utils/boardSearch";

const sunday = new Date("2026-12-27T12:30:00+08:00");
const raw = {
  generated_at: sunday.toISOString(),
  sources: { jw: { status: "ok" } },
  week_timetable: {
    courses: [
      { id: "os&1", weekday: 1, course_name: "操作系统原理", start_section: 1, end_section: 2, room: "博楼 B204" },
      { id: "math", weekday: 1, course_name: "数学", start_section: 5, end_section: 6 },
      { id: "ds", weekday: 5, course_name: "数据结构", start_section: 1, end_section: 2 },
    ],
  },
  canvas_todos: { status: "ok", items: [
    { id: "a+b", title: "调度实验", course_name: "操作系统原理", submitted: false, due_at: "2026-12-27T16:00:00Z", due_label: "明天 00:00" },
    { title: "微积分", submitted: true },
    { title: "树与图", submission_known: false },
  ] },
};

function board(week_mode: TimetableWeekMode) {
  const data = parseStudentBoard({ ...raw, week_timetable: { ...raw.week_timetable, week_mode } });
  if (!data.ok) throw new Error(data.reason);
  return data.value;
}

const boards = { this: board("this"), next: board("next") };

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  useCommandPalette().resetForTests();
});

describe("中文课表与作业查询", () => {
  it("跨周按上海时间定位下一节和明天上午的课程", () => {
    for (const question of ["下次操作系统在哪个教室？", "下一节 OS 在哪上", "明天上午有什么课"]) {
      const answer = searchBoard(question, boards, sunday);
      expect(answer?.items).toHaveLength(1);
      expect(answer?.items[0]).toMatchObject({
        title: "操作系统原理", subtitle: expect.stringContaining("博楼 B204"), path: "/workbench?week=next&course=os%261",
      });
    }
  });

  it("空档扣除上课时间，早八只看第一节", () => {
    expect(searchBoard("下周哪几天没有早八", boards, sunday)?.items[0]?.title).toBe("周二、周三、周四、周六、周日");
    expect(searchBoard("明天下午什么时候有空", boards, sunday)?.items).toEqual([
      { title: "周一 · 15:05–17:05", subtitle: "120 分钟", path: "/workbench?week=next" },
    ]);
  });

  it("空档必须足够长，中文时长和分钟数都要生效", () => {
    expect(searchBoard("明天下午有没有连续两小时的空档", boards, sunday)?.items[0]?.subtitle).toBe("120 分钟");
    expect(searchBoard("明天下午有121分钟空档吗", boards, sunday)?.items[0]?.title).toBe("没有符合条件的空档");
  });

  it("下周没同步时不从本周推断空闲日", () => {
    const next = { ...boards.next, sources: { jw: { status: "syncing", fetchedAt: null, refreshing: true } } };
    expect(searchBoard("下周哪天没早八", { next }, sunday)?.items[0]?.title).toContain("同步");
    expect(searchBoard("下周什么时候有空", { next: null }, sunday)?.items[0]?.title).toContain("暂不可用");
  });

  it("未交和待确认分开，按上海日期筛选作业", () => {
    const pending = searchBoard("我还有哪些作业没交？", boards, sunday);
    expect(pending?.label).toContain("未交 1 项");
    expect(pending?.label).toContain("1 项待确认");
    expect(pending?.items.map(item => item.title)).toEqual(["调度实验", "树与图"]);
    expect(searchBoard("明天截止的作业", boards, sunday)?.items).toMatchObject([{ title: "调度实验", path: "/workbench?assignment=a%2Bb" }]);
    expect(searchBoard("操作系统作业", boards, sunday)?.items).toHaveLength(1);
  });

  it("面板复用工作台，仅在需要时取另一个周的课表，Enter 直达课程", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(sunday);
    const fetch = vi.fn(async () => Response.json({ ...raw, week_timetable: { ...raw.week_timetable, week_mode: "next" } }));
    vi.stubGlobal("fetch", fetch);
    const navigate = vi.fn();
    const host = defineComponent({
      components: { CommandPalette },
      setup() {
        shareSearchBoard(ref(boards.this), ref(false), ref(null));
        return { navigate };
      },
      template: '<CommandPalette :on-navigate="navigate" />',
    });
    const wrapper = mount(host, { global: { stubs: { Teleport: true } } });
    useCommandPalette().openPalette();
    await flushPromises();
    const input = wrapper.get("input");
    await input.setValue("还剩多少作业");
    expect(wrapper.text()).toContain("调度实验");
    expect(fetch).not.toHaveBeenCalled();
    await input.setValue("下周哪天没有早八");
    await flushPromises();
    expect(wrapper.text()).toContain("周二、周三、周四、周六、周日");
    await input.setValue("下次操作系统在哪上");
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(fetch.mock.calls[0]).toContain("/api/v1/hud/student-board?week=next");
    await input.trigger("keydown", { key: "Enter" });
    expect(navigate).toHaveBeenCalledWith("/workbench?week=next&course=os%261");
    wrapper.unmount();
  });
});
