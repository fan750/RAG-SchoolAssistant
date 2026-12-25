import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  exploreCampusCourses,
  fetchCampusRooms,
  fetchWeekDigest,
  normalizeCampus,
  parseCampusRoomsData,
  parseCampusShuttleData,
  parseCampusSportsData,
  parseCourseExploreData,
  parseDeepServiceEnvelope,
  parseWeekDigestData,
} from "../src/api/campus_deep";
import CampusLifeQuickCards from "../src/components/cockpit/CampusLifeQuickCards.vue";
import CourseDecisionExplorer from "../src/components/cockpit/CourseDecisionExplorer.vue";
import WeeklyTimetableGrid from "../src/components/cockpit/WeeklyTimetableGrid.vue";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("campus_deep.ts boundary parsers and API clients", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("normalizes Tongji campus names from explicit labels or building hints", () => {
    expect(normalizeCampus("四平路校区")).toBe("四平");
    expect(normalizeCampus("嘉定校区")).toBe("嘉定");
    expect(normalizeCampus("彰武")).toBe("彰武");
    expect(normalizeCampus("沪西校区")).toBe("沪西");
    expect(normalizeCampus(null, "济事楼 417")).toBe("嘉定");
    expect(normalizeCampus(null, "南楼 203")).toBe("四平");
    expect(normalizeCampus(null, "校外实习基地")).toBe("未知");
  });

  it("parses valid WeekDigestData and rejects malformed payloads", () => {
    const valid = parseDeepServiceEnvelope(
      {
        status: "ok",
        fetched_at: "2026-04-06T08:00:00Z",
        official_portal_url: "https://1.tongji.edu.cn/workbench",
        notice: null,
        data: {
          week_label: "第 8 教学周",
          days: [
            {
              date: "2026-04-06",
              weekday: 1,
              weekday_label: "周一",
              courses: [
                {
                  name: "数据结构与算法",
                  location: "南楼 201",
                  campus: "四平",
                  start_section: 1,
                  end_section: 2,
                  time_range: "08:00-09:35",
                  teacher: "张教授",
                },
                {
                  name: "软件工程实践",
                  location: "济事楼 417",
                  campus: "嘉定",
                  start_section: 3,
                  end_section: 4,
                  time_range: "10:00-11:35",
                  teacher: "李老师",
                },
              ],
              deadlines: [
                {
                  title: "实验三：红黑树实现",
                  course: "数据结构与算法",
                  due_at: "2026-04-06 23:59",
                  urgency: "critical",
                  hours_remaining: 8,
                },
              ],
              free_blocks: ["第 5-6 节", { start_section: 7, end_section: 8 }],
              cross_campus_warning: "四平 ↔ 嘉定 连堂换乘提醒",
            },
          ],
          urgent_deadlines: [
            {
              title: "实验三：红黑树实现",
              course: "数据结构与算法",
              due_at: "2026-04-06 23:59",
              urgency: "critical",
              hours_remaining: 8,
            },
          ],
          total_courses: 2,
          total_deadlines: 1,
          cross_campus_warnings: ["周一：四平 ↔ 嘉定 连续上课，建议提前预留班车时间"],
        },
      },
      parseWeekDigestData,
    );

    expect(valid.ok).toBe(true);
    if (valid.ok && valid.value.data !== null) {
      expect(valid.value.data.weekLabel).toBe("第 8 教学周");
      expect(valid.value.data.totalCourses).toBe(2);
      expect(valid.value.data.days[0]?.courses[0]?.campus).toBe("四平");
      expect(valid.value.data.days[0]?.courses[1]?.campus).toBe("嘉定");
      expect(valid.value.data.days[0]?.freeBlocks).toEqual(["第 5-6 节", "第 7-8 节"]);
      expect(valid.value.data.crossCampusWarnings[0]).toContain("四平 ↔ 嘉定");
    }

    expect(parseWeekDigestData("invalid").ok).toBe(false);
    expect(parseWeekDigestData({ days: "not-an-array" }).ok).toBe(false);
    expect(parseWeekDigestData({ days: [], total_courses: "two" }).ok).toBe(false);
    expect(
      parseWeekDigestData({
        days: [{ weekday: 9, courses: [] }],
      }).ok,
    ).toBe(false);
    expect(
      parseWeekDigestData({
        days: [
          {
            weekday: 1,
            deadlines: [{ title: "作业", urgency: "super-ultra" }],
          },
        ],
      }).ok,
    ).toBe(false);
    expect(
      parseDeepServiceEnvelope({ status: "bogus", data: null }, parseWeekDigestData).ok,
    ).toBe(false);
  });

  it("parses CourseExploreData, CampusShuttleData, CampusRoomsData, and CampusSportsData with strict validation", () => {
    const explore = parseCourseExploreData({
      query: "数据结构",
      community_notice: "数据源自 YourTJ 学生社区",
      courses: [
        {
          id: "c-1",
          title: "数据结构",
          code: "CS101",
          teacher: "王老师",
          department: "软件学院",
          credits: 3,
          rating: 4.9,
          review_count: 58,
          summary: "硬核但收获极大，给分友好。",
          tags: ["高分", "硬核"],
        },
      ],
      pk_sections: [
        {
          course_code: "CS101-01",
          course_name: "数据结构",
          teacher: "王老师",
          campus: "嘉定",
          schedule: "周一 1-2 节",
          location: "济事楼 417",
          enrolled: 45,
          capacity: 60,
        },
      ],
    });
    expect(explore.ok).toBe(true);
    if (explore.ok) {
      expect(explore.value.courses[0]?.ratingLabel).toBe("4.9");
      expect(explore.value.pkSections[0]?.campus).toBe("嘉定");
      expect(explore.value.pkSections[0]?.capacity).toBe("45/60");
    }
    expect(parseCourseExploreData({ courses: "bad" }).ok).toBe(false);
    expect(parseCourseExploreData({ courses: [], pk_sections: 123 }).ok).toBe(false);

    const shuttle = parseCampusShuttleData({
      next_buses: [{ route: "四平 → 嘉定", departure_time: "14:30", seats_left: 12 }],
      shuttle_lines: [{ name: "同济班车 1 号线", times: ["07:30", "12:15", "17:30"] }],
      degraded_notice: "实时候车查询超时，已展示公开时刻表",
    });
    expect(shuttle.ok).toBe(true);
    if (shuttle.ok) {
      expect(shuttle.value.nextBuses[0]?.seatsLeft).toBe(12);
      expect(shuttle.value.shuttleLines[0]?.schedule).toBe("07:30 / 12:15 / 17:30");
      expect(shuttle.value.degradedNotice).toContain("超时");
    }
    expect(parseCampusShuttleData({ unrelated: true }).ok).toBe(false);
    expect(parseCampusShuttleData({ next_buses: "bad" }).ok).toBe(false);

    const rooms = parseCampusRoomsData({
      query: "南楼",
      buildings: [{ id: "nanlou", name: "南楼", campus: "四平", free_count: 8, room_count: 20 }],
      rooms: [{ name: "南楼 203", building: "南楼", capacity: 90, status: "当前空闲" }],
    });
    expect(rooms.ok).toBe(true);
    if (rooms.ok) {
      expect(rooms.value.buildings[0]?.freeCount).toBe(8);
      expect(rooms.value.rooms[0]?.campus).toBe("四平");
      expect(rooms.value.rooms[0]?.isFree).toBe(true);
    }
    expect(parseCampusRoomsData({ bogus: 1 }).ok).toBe(false);
    expect(parseCampusRoomsData({ rooms: "not-array" }).ok).toBe(false);

    const sports = parseCampusSportsData({
      semester_label: "2025-2026 学年第二学期",
      venues: [
        {
          name: "四平游泳馆",
          campus: "四平",
          sport_type: "游泳",
          open_hours: "12:00 - 21:00",
          notice: "请携带校园一卡通刷卡入场",
        },
      ],
    });
    expect(sports.ok).toBe(true);
    if (sports.ok) {
      expect(sports.value.semesterLabel).toContain("第二学期");
      expect(sports.value.venues[0]?.campus).toBe("四平");
    }
    expect(parseCampusSportsData({ semester_label: 123, venues: [] }).ok).toBe(false);
    expect(parseCampusSportsData({ semester_label: "春" }).ok).toBe(false);
  });

  it("maps 401 from fetchWeekDigest to login_required and encodes query params cleanly", async () => {
    const fetcher = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/week-digest")) {
        return jsonResponse({ detail: "Unauthorized" }, 401);
      }
      if (url.includes("/courses/explore")) {
        return jsonResponse({
          status: "ok",
          fetched_at: "2026-04-06T08:00:00Z",
          official_portal_url: "https://f.yourtj.de",
          data: { query: "机器学习", community_notice: "社区提示", courses: [], pk_sections: [] },
        });
      }
      return jsonResponse({
        status: "ok",
        fetched_at: "2026-04-06T08:00:00Z",
        official_portal_url: "https://1.tongji.edu.cn",
        data: { query: "南楼", buildings: [], rooms: [] },
      });
    });

    const digest = await fetchWeekDigest({ fetcher });
    expect(digest.ok).toBe(true);
    if (digest.ok) {
      expect(digest.value.status).toBe("login_required");
    }

    const explored = await exploreCampusCourses("机器学习", { fetcher });
    expect(explored.ok).toBe(true);
    const rooms = await fetchCampusRooms("南楼", { fetcher });
    expect(rooms.ok).toBe(true);

    const calledUrls = fetcher.mock.calls.map((c) => String(c[0]));
    expect(calledUrls.some((u) => u.includes("/api/v1/campus-services/courses/explore?q="))).toBe(
      true,
    );
    expect(calledUrls.some((u) => u.includes("/api/v1/campus-services/life/rooms?q="))).toBe(true);
  });
});

describe("WeeklyTimetableGrid", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("skips network fetch completely when unauthenticated and emits request-login on CTA click", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    const wrapper = mount(WeeklyTimetableGrid, {
      props: { authenticated: false, autoLoad: true },
    });
    await flushPromises();

    expect(fetchMock).toHaveBeenCalledTimes(0);
    expect(wrapper.find("[data-testid='timetable-unauth-gate']").exists()).toBe(true);

    await wrapper.find("[data-testid='timetable-login-cta']").trigger("click");
    expect(wrapper.emitted("request-login")).toHaveLength(1);

    wrapper.unmount();
  });

  it("renders courses, cross-campus warning banner, free blocks, urgency-sorted deadlines, and ask-assistant emits when authenticated", async () => {
    const fetchMock = vi.fn(async (_input: RequestInfo | URL) =>
      jsonResponse({
        status: "ok",
        fetched_at: "2026-04-06T08:30:00Z",
        official_portal_url: "https://1.tongji.edu.cn/workbench",
        notice: null,
        data: {
          week_label: "第 9 教学周",
          total_courses: 3,
          total_deadlines: 3,
          cross_campus_warnings: ["周二：四平 ↔ 嘉定 连堂课程，建议乘坐 09:40 校车"],
          days: [
            {
              date: "2026-04-07",
              weekday: 2,
              weekday_label: "周二",
              courses: [
                {
                  name: "高等数学",
                  location: "南楼 105",
                  campus: "四平",
                  start_section: 1,
                  end_section: 2,
                  time_range: "08:00-09:35",
                  teacher: "周老师",
                },
                {
                  name: "分布式系统",
                  location: "济事楼 434",
                  campus: "嘉定",
                  start_section: 3,
                  end_section: 4,
                  time_range: "10:00-11:35",
                  teacher: "陈教授",
                },
                {
                  name: "创新设计工坊",
                  location: "彰武校区 101",
                  campus: "彰武",
                  start_section: 7,
                  end_section: 8,
                  time_range: "15:30-17:05",
                  teacher: "赵老师",
                },
              ],
              deadlines: [],
              free_blocks: ["第 5-6 节"],
              cross_campus_warning: "四平 ↔ 嘉定 连续上课",
            },
          ],
          urgent_deadlines: [
            {
              title: "期末大作业选题确认",
              course: "创新设计工坊",
              due_at: "2026-04-12 23:59",
              urgency: "low",
              hours_remaining: 130,
            },
            {
              title: "Raft 协议实验报告",
              course: "分布式系统",
              due_at: "2026-04-07 18:00",
              urgency: "critical",
              hours_remaining: 6,
            },
            {
              title: "习题集第 5 章",
              course: "高等数学",
              due_at: "2026-04-08 22:00",
              urgency: "high",
              hours_remaining: 32,
            },
          ],
        },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const wrapper = mount(WeeklyTimetableGrid, {
      props: { authenticated: true, autoLoad: true },
    });
    await flushPromises();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(String(fetchMock.mock.calls[0]?.[0])).toContain("/api/v1/campus-services/week-digest");
    expect(wrapper.text()).toContain("高等数学");
    expect(wrapper.text()).toContain("分布式系统");
    expect(wrapper.text()).toContain("创新设计工坊");

    const banner = wrapper.find("[data-testid='cross-campus-warning-banner']");
    expect(banner.exists()).toBe(true);
    expect(banner.text()).toContain("四平 ↔ 嘉定");
    expect(wrapper.findAll("[data-testid='free-block-chip']").length).toBe(1);

    // Emit ask-assistant from cross-campus warning CTA
    await wrapper.find("[data-testid='ask-cross-campus-btn']").trigger("click");
    const emitted = wrapper.emitted("ask-assistant");
    expect(emitted).toBeDefined();
    expect(emitted?.[0]?.[1]).toBe("跨校区通勤冲突");

    // Switch to 7-day deadline countdown tab and verify urgency sorting (critical -> high -> low)
    const deadlineTab = wrapper
      .findAll("button[role='tab']")
      .find((btn) => btn.text().includes("7日截止倒计时"));
    expect(deadlineTab).toBeDefined();
    await deadlineTab?.trigger("click");

    const rows = wrapper.findAll("[data-testid='deadline-row']");
    expect(rows.length).toBe(3);
    expect(rows[0]?.text()).toContain("Raft 协议实验报告");
    expect(rows[0]?.text()).toContain("紧急 · 24h内");
    expect(rows[1]?.text()).toContain("习题集第 5 章");
    expect(rows[1]?.text()).toContain("高优先");
    expect(rows[2]?.text()).toContain("期末大作业选题确认");
    expect(rows[2]?.text()).toContain("时间充裕");

    // Emit ask-assistant from first urgent deadline row
    await wrapper.findAll("[data-testid='deadline-ask-btn']")[0]?.trigger("click");
    const allEmits = wrapper.emitted("ask-assistant");
    expect(allEmits).toHaveLength(2);
    expect(allEmits?.[1]?.[1]).toBe("Raft 协议实验报告");

    wrapper.unmount();
  });
});

describe("CourseDecisionExplorer", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders YourTJ community notice, explores courses & PK sections, and emits ask-assistant", async () => {
    const fetchMock = vi.fn(async (_input: RequestInfo | URL) =>
      jsonResponse({
        status: "ok",
        fetched_at: "2026-04-06T09:00:00Z",
        official_portal_url: "https://f.yourtj.de",
        notice: null,
        data: {
          query: "数据结构",
          community_notice: "数据源自 YourTJ 学生社区 f.yourtj.de，仅供选课与生活参考，非官方教务结论。",
          courses: [
            {
              id: "ytj-1",
              title: "数据结构",
              code: "100234",
              teacher: "刘教授",
              department: "计算机学院",
              credits: 4,
              rating: 4.8,
              review_count: 64,
              campus: "嘉定",
              summary: "讲解清晰，OJ 作业量适中，给分透明。",
              tags: ["强烈推荐", "给分好"],
            },
          ],
          pk_sections: [
            {
              course_code: "10023401",
              course_name: "数据结构",
              teacher: "刘教授",
              campus: "嘉定",
              schedule: "周三 3-4 节",
              location: "济事楼 417",
              capacity: "52/60",
            },
          ],
        },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const wrapper = mount(CourseDecisionExplorer);
    expect(wrapper.find("[data-testid='yourtj-community-notice']").text()).toContain(
      "YourTJ 学生社区提示",
    );

    const dsChip = wrapper
      .findAll("[data-testid='course-topic-chip']")
      .find((btn) => btn.text().trim() === "数据结构");
    expect(dsChip).toBeDefined();
    await dsChip?.trigger("click");
    await flushPromises();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(String(fetchMock.mock.calls[0]?.[0])).toContain(
      "/api/v1/campus-services/courses/explore?q=",
    );
    expect(wrapper.text()).toContain("刘教授");
    expect(wrapper.text()).toContain("4.8 分");
    expect(wrapper.text()).toContain("64 条评价");
    expect(wrapper.findAll("[data-testid='pk-section-chip']").length).toBe(1);

    await wrapper.find("[data-testid='ask-course-advice-btn']").trigger("click");
    const emitted = wrapper.emitted("ask-assistant");
    expect(emitted).toBeDefined();
    expect(String(emitted?.[0]?.[0])).toContain("数据结构");
    expect(emitted?.[0]?.[1]).toBe("数据结构");

    wrapper.unmount();
  });
});

describe("CampusLifeQuickCards", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders shuttle with degraded notice, rooms with inline search, sports venues, and emits ask-assistant", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/life/shuttle")) {
        return jsonResponse({
          status: "partial",
          fetched_at: "2026-04-06T09:00:00Z",
          official_portal_url: "https://1.tongji.edu.cn",
          data: {
            next_buses: [],
            shuttle_lines: [
              {
                name: "四平 ↔ 嘉定教工学生班车",
                direction: "四平路大礼堂 ↔ 嘉定朋园",
                schedule: "07:20 / 09:40 / 12:15 / 17:15",
                boarding_point: "四平路校区校门北侧",
                campus: "四平",
              },
            ],
            degraded_notice: "实时候车接口 6 秒超时，已自动降级展示公开班车时刻表。",
          },
        });
      }
      if (url.includes("/life/rooms")) {
        const isFiltered = url.includes("q=");
        return jsonResponse({
          status: "ok",
          fetched_at: "2026-04-06T09:00:00Z",
          official_portal_url: "https://1.tongji.edu.cn",
          data: {
            query: isFiltered ? "济事" : "",
            buildings: [
              { id: "js", name: "济事楼", campus: "嘉定", free_count: 6, room_count: 18 },
            ],
            rooms: [
              {
                name: isFiltered ? "济事楼 417" : "南楼 203",
                building: isFiltered ? "济事楼" : "南楼",
                campus: isFiltered ? "嘉定" : "四平",
                capacity: 80,
                status: "当前空闲",
                is_free: true,
              },
            ],
          },
        });
      }
      return jsonResponse({
        status: "ok",
        fetched_at: "2026-04-06T09:00:00Z",
        official_portal_url: "https://1.tongji.edu.cn",
        data: {
          semester_label: "2025-2026 春季学期",
          venues: [
            {
              name: "嘉定体育中心羽毛球馆",
              campus: "嘉定",
              sport_type: "羽毛球",
              open_hours: "09:00 - 21:30",
              notice: "请穿无痕运动鞋入场",
            },
          ],
        },
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    const wrapper = mount(CampusLifeQuickCards, { props: { autoLoad: true } });
    await flushPromises();

    // Shuttle card with degraded notice & fallback schedule
    const degradedBanner = wrapper.find("[data-testid='shuttle-degraded-notice']");
    expect(degradedBanner.exists()).toBe(true);
    expect(degradedBanner.text()).toContain("6 秒超时");
    expect(wrapper.find("[data-testid='life-card-shuttle']").text()).toContain(
      "四平 ↔ 嘉定教工学生班车",
    );

    // Rooms card & inline search
    expect(wrapper.find("[data-testid='life-card-rooms']").text()).toContain("南楼 203");
    await wrapper.find("[data-testid='rooms-search-input']").setValue("济事");
    await wrapper.find("[data-testid='rooms-search-submit']").trigger("submit");
    await flushPromises();
    expect(wrapper.find("[data-testid='life-card-rooms']").text()).toContain("济事楼 417");

    // Sports card
    expect(wrapper.find("[data-testid='sports-semester-label']").text()).toContain("春季学期");
    expect(wrapper.find("[data-testid='life-card-sports']").text()).toContain(
      "嘉定体育中心羽毛球馆",
    );

    // Ask assistant emits from all 3 cards
    await wrapper.find("[data-testid='ask-shuttle-btn']").trigger("click");
    await wrapper.find("[data-testid='ask-rooms-btn']").trigger("click");
    await wrapper.find("[data-testid='ask-sports-btn']").trigger("click");

    const emits = wrapper.emitted("ask-assistant");
    expect(emits).toHaveLength(3);
    expect(emits?.[0]?.[1]).toBe("校车与地铁短驳");
    expect(emits?.[1]?.[1]).toBe("教学楼与空闲教室");
    expect(emits?.[2]?.[1]).toBe("体育场馆开放时段");

    // Manual refresh reloads all 3 endpoints
    const callsBeforeRefresh = fetchMock.mock.calls.length;
    await wrapper.find("[data-testid='life-refresh-all-btn']").trigger("click");
    await flushPromises();
    expect(fetchMock.mock.calls.length).toBe(callsBeforeRefresh + 3);

    wrapper.unmount();
  });
});
