import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import ServicesPanel from "../src/components/portal/ServicesPanel.vue";

enableAutoUnmount(afterEach);
afterEach(() => vi.unstubAllGlobals());

function envelope(data: object, status = "ok") {
  return Response.json({ status, data, fetched_at: "2026-12-20T12:00:00Z" });
}

const guide = {
  title: "在读证明申请", department: "教务处", audience: "本科生",
  steps: "登录一网通办，选择在读证明申请", materials: "学生证", method: "在线申请",
  processing_time: "一个工作日", guide: { 领取方式: "自行下载" }, notes: ["请核对姓名"],
  url: "https://all.tongji.edu.cn/",
};

describe("办事", () => {
  it("offers a working directory before searching, then finds both sources for the selected subject", async () => {
    const requests: string[] = [];
    vi.stubGlobal("fetch", async (url: string) => {
      requests.push(decodeURIComponent(url));
      if (url.endsWith("/overview")) return envelope({ clinic_guide: "校医院门诊指南" });
      if (url.includes("/service-guides")) return envelope({ items: [guide] });
      return envelope({ items: [{ title: "自助打印经验", snippet: "自助打印机位置", url: "https://f.yourtj.de/wiki/print" }] });
    });
    const wrapper = mount(ServicesPanel);
    await flushPromises();
    expect(wrapper.findAll(".directory a")).toHaveLength(6);
    expect(wrapper.text()).toContain("校医院门诊指南");
    expect(wrapper.text()).not.toContain("自助打印机位置");
    expect(requests.some(path => path.includes("/service-guides"))).toBe(false);
    await wrapper.findAll("nav button").find(b => b.text().trim() === "在读证明")!.trigger("click");
    await flushPromises();
    expect(requests).toContain("/api/v1/campus-services/service-guides?keyword=在读证明");
    expect(requests).toContain("/api/v1/campus-services/yourtj/wiki?keyword=在读证明");
    const official = wrapper.get("section[aria-label='校方办事指南']");
    for (const detail of [guide.title, guide.method, guide.audience, guide.materials, guide.steps, guide.processing_time, "自行下载", "请核对姓名"]) {
      expect(official.text()).toContain(detail);
    }
    expect(official.text()).not.toContain("自助打印经验");
    expect(wrapper.get("section[aria-label='YourTJ 校园百科']").text()).toContain("自助打印经验");
    expect(wrapper.get(".community").text()).toContain("自助打印机位置");
    await wrapper.get("button[aria-expanded=true]").trigger("click");
    expect(official.text()).not.toContain("请核对姓名");
    await wrapper.get("button[aria-pressed=false].topic").trigger("click");
    await flushPromises();
    expect(wrapper.findAll(".directory a")).toHaveLength(6);
  });

  it("also finds an official shortcut by its name or part of its name", async () => {
    vi.stubGlobal("fetch", async () => envelope({ items: [] }));
    const wrapper = mount(ServicesPanel);
    for (const keyword of ["一卡通", "同心搭"]) {
      await wrapper.get("input").setValue(keyword);
      await wrapper.get("form").trigger("submit");
      await flushPromises();
      expect(wrapper.get(".directory a").text()).toContain(keyword);
    }
  });

  it("preserves successful official results when retrying a failed wiki search", async () => {
    const official = vi.fn(() => envelope({ items: Array.from({ length: 8 }, (_, i) => ({ title: "事项 " + i })) }));
    let unavailable = true;
    vi.stubGlobal("fetch", async (url: string) => {
      if (url.endsWith("/overview")) return envelope({});
      if (url.includes("/service-guides")) return official();
      return unavailable ? envelope({}, "unverified") : envelope({ items: [{ title: "相关词条" }] });
    });
    const wrapper = mount(ServicesPanel);
    await wrapper.get("input").setValue("  学籍   ");
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(wrapper.get(".official h2").text()).toBe("学籍");
    expect(wrapper.get(".official").text()).toContain("事项 7");
    expect(wrapper.get(".community").text()).toContain("校园百科暂不可用");
    unavailable = false;
    await wrapper.get(".community button").trigger("click");
    await flushPromises();
    expect(wrapper.get(".community").text()).toContain("相关词条");
    expect(official).toHaveBeenCalledTimes(1);
  });

  it("keeps a new topic selected when a previous source finishes late", async () => {
    let finish!: (response: Response) => void;
    const slow = new Promise<Response>(resolve => { finish = resolve; });
    vi.stubGlobal("fetch", (url: string) => {
      if (url.includes("/service-guides") && decodeURIComponent(url).includes("请假")) return slow;
      return Promise.resolve(envelope({ items: [] }));
    });
    const wrapper = mount(ServicesPanel);
    await wrapper.findAll("nav button").find(b => b.text() === "请假")!.trigger("click");
    await wrapper.findAll("nav button").find(b => b.text() === "校医院")!.trigger("click");
    finish(envelope({ items: [{ title: "过期内容" }] }));
    await flushPromises();
    expect(wrapper.text()).not.toContain("过期内容");
    expect(wrapper.get(".official").text()).toContain("未查到相关办事指南");
    expect(wrapper.get("a[href='https://hospital.tongji.edu.cn/']").text()).toContain("校医院官网");
  });
});
