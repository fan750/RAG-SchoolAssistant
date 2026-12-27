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

describe("CourseDecisionExplorer", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders the YourTJ community notice, course review and PK schedule", async () => {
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
              url: "https://f.yourtj.de/courses/ytj-1",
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

    const wrapper = mount(CourseDecisionExplorer, { global: { stubs: { RouterLink: true } } });
    expect(wrapper.find("[data-testid='yourtj-community-notice']").text()).toContain(
      "YourTJ",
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
    expect(wrapper.text()).toContain("64 评");
    expect(wrapper.findAll("[data-testid='pk-section-chip']").length).toBe(1);

    expect(wrapper.get(".course-detail a").attributes("href")).toBe("https://f.yourtj.de/courses/ytj-1");
    expect(wrapper.get("[data-testid='pk-section-chip']").text()).toContain("周三 3-4 节");
    expect(wrapper.text()).not.toContain("核对冲突");

    wrapper.unmount();
  });
});

describe("CampusLifeQuickCards", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("expires departures independently and labels old schedules after a failed refresh", async () => {
    vi.useFakeTimers({ toFake: ["Date", "setTimeout", "clearTimeout"] });
    vi.setSystemTime(new Date("2026-04-06T09:00:00+08:00"));
    vi.stubGlobal("fetch", vi.fn()
      .mockResolvedValueOnce(jsonResponse({
        status: "ok",
        data: {
          next_buses: [
            { route: "过期班车", departure: "2026-04-06T08:59:00+08:00" },
            { route: "四平 → 嘉定", departure: "2026-04-06T09:01:00+08:00" },
            { route: "嘉定 → 四平", departure: "2026-04-06T09:30:00+08:00" },
          ],
          shuttle_lines: ["11号线"],
        },
      }))
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce(jsonResponse({
        status: "partial",
        data: {
          next_buses: [{ route: "嘉定 → 四平", departure: "2026-04-06T09:30:00+08:00" }],
          shuttle_lines: ["11号线"],
          degraded_notice: "14 号线短驳车时刻暂不可用",
        },
      })));
    const wrapper = mount(CampusLifeQuickCards, { props: { autoLoad: false } });
    const card = wrapper.get("[data-testid='life-card-shuttle']");
    const refresh = card.get("[aria-label='刷新校车']");
    await refresh.trigger("click");
    await flushPromises();
    expect(card.text()).not.toContain("过期班车");
    expect(card.text()).toContain("四平 → 嘉定");
    await vi.advanceTimersByTimeAsync(60_000);
    expect(card.text()).not.toContain("四平 → 嘉定");
    expect(card.text()).toContain("嘉定 → 四平");
    expect(card.text()).toContain("已发车");
    await refresh.trigger("click");
    await flushPromises();
    expect(card.text()).not.toContain("即将发车");
    expect(card.get("[role='alert']").text()).toContain("上次");
    expect(card.text()).toContain("11号线");
    await refresh.trigger("click");
    await flushPromises();
    expect(card.find("[role='alert']").exists()).toBe(false);
    expect(card.text()).toContain("即将发车");
    expect(card.text()).not.toContain("已发车");
    expect(card.get("[data-testid='shuttle-degraded-notice']").text()).toContain("14 号线");
    wrapper.unmount();
  });

  it("shows fallback schedules, searches rooms and links to shuttle and sports services", async () => {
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
    expect(fetchMock.mock.lastCall?.[0]).toBe(
      `/api/v1/campus-services/life/rooms?q=${encodeURIComponent("济事")}`,
    );
    expect(wrapper.find("[data-testid='life-card-rooms']").text()).toContain("济事楼 417");

    // Sports card
    expect(wrapper.find("[data-testid='sports-semester-label']").text()).toContain("春季学期");
    expect(wrapper.find("[data-testid='life-card-sports']").text()).toContain(
      "嘉定体育中心羽毛球馆",
    );

    expect(wrapper.get("[data-testid='sports-venue-row'] time").text()).toBe("09:00 - 21:30");
    const shuttle = wrapper.get("[data-testid='life-card-shuttle'] a");
    expect(shuttle.text()).toContain("校车平台");
    expect(shuttle.attributes("href")).toBe("https://1.tongji.edu.cn/workbench");
    const booking = wrapper.get("[data-testid='life-card-sports'] a");
    expect(booking.text()).toContain("场馆预约");
    expect(booking.attributes("href")).toBe("https://stadium.tongji.edu.cn/");

    // Manual refresh reloads all 3 endpoints
    const callsBeforeRefresh = fetchMock.mock.calls.length;
    await wrapper.find("[data-testid='life-refresh-all-btn']").trigger("click");
    await flushPromises();
    expect(fetchMock.mock.calls.length).toBe(callsBeforeRefresh + 3);

    wrapper.unmount();
  });
});
