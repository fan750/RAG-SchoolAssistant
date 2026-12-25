import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import HBadge from "../src/components/ui/HBadge.vue";
import HButton from "../src/components/ui/HButton.vue";
import HCard from "../src/components/ui/HCard.vue";
import HChip from "../src/components/ui/HChip.vue";
import HModal from "../src/components/ui/HModal.vue";
import HSkeleton from "../src/components/ui/HSkeleton.vue";
import HTabs from "../src/components/ui/HTabs.vue";

describe("HeroUI-inspired Vue 3 UI primitives", () => {
  it("renders HCard header, body, and footer slots cleanly", () => {
    const wrapper = mount(HCard, {
      props: { hoverable: true },
      slots: {
        header: "<span>卡片标题</span>",
        default: "<p>主体内容</p>",
        footer: "<span>底部操作</span>",
      },
    });
    expect(wrapper.text()).toContain("卡片标题");
    expect(wrapper.text()).toContain("主体内容");
    expect(wrapper.text()).toContain("底部操作");
    expect(wrapper.classes().join(" ")).toContain("rounded-2xl");
    wrapper.unmount();
  });

  it("renders HBadge variants and dot indicator", () => {
    const wrapper = mount(HBadge, {
      props: { color: "warning", dot: true, size: "sm" },
      slots: { default: "地点待核实" },
    });
    expect(wrapper.text()).toContain("地点待核实");
    expect(wrapper.classes().join(" ")).toContain("bg-amber-50");
    expect(wrapper.find("span[aria-hidden='true']").exists()).toBe(true);
    wrapper.unmount();
  });

  it("suppresses HButton clicks while loading or disabled", async () => {
    const activeBtn = mount(HButton, {
      props: { variant: "solid", color: "primary" },
      slots: { default: "提交" },
    });
    await activeBtn.trigger("click");
    expect(activeBtn.emitted("click")).toHaveLength(1);
    activeBtn.unmount();

    const loadingBtn = mount(HButton, {
      props: { loading: true },
      slots: { default: "提交中" },
    });
    await loadingBtn.trigger("click");
    expect(loadingBtn.emitted("click")).toBeUndefined();
    expect(loadingBtn.attributes("aria-busy")).toBe("true");
    loadingBtn.unmount();
  });

  it("emits HTabs modelValue updates and sets aria-selected", async () => {
    const wrapper = mount(HTabs, {
      props: {
        modelValue: "tab1",
        items: [
          { id: "tab1", label: "日程与课表", badge: 2 },
          { id: "tab2", label: "学业与成绩" },
        ],
      },
    });
    const buttons = wrapper.findAll("button[role='tab']");
    expect(buttons).toHaveLength(2);
    expect(buttons[0]?.attributes("aria-selected")).toBe("true");
    await buttons[1]?.trigger("click");
    expect(wrapper.emitted("update:modelValue")).toEqual([["tab2"]]);
    wrapper.unmount();
  });

  it("renders HChip interactive toggle and HSkeleton line count", async () => {
    const chip = mount(HChip, {
      props: { selected: true },
      slots: { default: "学术讲座" },
    });
    expect(chip.attributes("aria-pressed")).toBe("true");
    await chip.trigger("click");
    expect(chip.emitted("click")).toHaveLength(1);
    chip.unmount();

    const skel = mount(HSkeleton, { props: { lines: 3 } });
    expect(skel.findAll(".animate-pulse")).toHaveLength(3);
    skel.unmount();
  });

  it("closes HModal on Escape key and close button", async () => {
    const wrapper = mount(HModal, {
      props: { open: true, title: "测试弹窗", subtitle: "说明文字" },
      slots: { default: "<p>弹窗正文</p>" },
      global: { stubs: { Teleport: true } },
    });
    expect(wrapper.find("[role='dialog']").exists()).toBe(true);
    expect(wrapper.text()).toContain("测试弹窗");

    window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(wrapper.emitted("close")).toHaveLength(1);

    await wrapper.find("button[aria-label='关闭弹窗']").trigger("click");
    expect(wrapper.emitted("close")).toHaveLength(2);
    wrapper.unmount();
  });
});
