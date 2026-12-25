import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import HBadge from "../src/components/ui/HBadge.vue";
import HButton from "../src/components/ui/HButton.vue";
import HCard from "../src/components/ui/HCard.vue";
import HChip from "../src/components/ui/HChip.vue";
import HModal from "../src/components/ui/HModal.vue";
import HSkeleton from "../src/components/ui/HSkeleton.vue";
import HTabs from "../src/components/ui/HTabs.vue";

describe("HeroUI v3 native Vue 3 UI primitives", () => {
  it("renders HCard header, body, and footer slots cleanly with HeroUI native flat surface", () => {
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
    const classStr = wrapper.classes().join(" ");
    expect(classStr).toContain("card");
    expect(classStr).toContain("bg-surface");
    expect(classStr).not.toContain("border ");
    expect(classStr).toContain("text-foreground");
    expect(classStr).not.toContain("bg-white");
    wrapper.unmount();
  });

  it("renders HBadge variants and dot indicator with HeroUI native chip classes", () => {
    const wrapper = mount(HBadge, {
      props: { color: "warning", dot: true, size: "sm" },
      slots: { default: "地点待核实" },
    });
    expect(wrapper.text()).toContain("地点待核实");
    const classStr = wrapper.classes().join(" ");
    expect(classStr).toContain("chip");
    expect(classStr).toContain("chip--warning");
    expect(classStr).toContain("chip--soft");
    expect(wrapper.find("span[aria-hidden='true']").exists()).toBe(true);
    wrapper.unmount();
  });

  it("suppresses HButton clicks while loading and styles HeroUI native button variants", async () => {
    const activeBtn = mount(HButton, {
      props: { variant: "solid", color: "primary", size: "sm" },
      slots: { default: "提交" },
    });
    expect(activeBtn.classes().join(" ")).toContain("button");
    expect(activeBtn.classes().join(" ")).toContain("button--primary");
    expect(activeBtn.classes().join(" ")).toContain("rounded-full");
    await activeBtn.trigger("click");
    expect(activeBtn.emitted("click")).toHaveLength(1);
    activeBtn.unmount();

    const allowBtn = mount(HButton, {
      props: { variant: "solid", color: "success", size: "md" },
      slots: { default: "允许" },
    });
    const allowClasses = allowBtn.classes().join(" ");
    expect(allowClasses).toContain("button");
    expect(allowClasses).toContain("bg-success");
    expect(allowClasses).toContain("text-success-foreground");
    allowBtn.unmount();

    const denyBtn = mount(HButton, {
      props: { variant: "solid", color: "danger" },
      slots: { default: "拒绝" },
    });
    const denyClasses = denyBtn.classes().join(" ");
    expect(denyClasses).toContain("button--danger-soft");
    expect(denyClasses).not.toContain("border");
    denyBtn.unmount();

    const loadingBtn = mount(HButton, {
      props: { loading: true },
      slots: { default: "提交中" },
    });
    await loadingBtn.trigger("click");
    expect(loadingBtn.emitted("click")).toBeUndefined();
    expect(loadingBtn.attributes("aria-busy")).toBe("true");
    loadingBtn.unmount();
  });

  it("emits HTabs modelValue updates and sets aria-selected on HeroUI tabs track", async () => {
    const wrapper = mount(HTabs, {
      props: {
        modelValue: "tab1",
        items: [
          { id: "tab1", label: "日程与课表", badge: 2 },
          { id: "tab2", label: "学业与成绩" },
        ],
      },
    });
    expect(wrapper.classes()).toContain("tabs__list-container");
    const buttons = wrapper.findAll("button[role='tab']");
    expect(buttons).toHaveLength(2);
    expect(buttons[0]?.attributes("aria-selected")).toBe("true");
    expect(buttons[0]?.classes().join(" ")).toContain("bg-segment");
    expect(buttons[0]?.classes().join(" ")).not.toContain("ring-1");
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
    expect(chip.classes().join(" ")).toContain("chip--primary");
    expect(chip.classes().join(" ")).toContain("chip--accent");
    await chip.trigger("click");
    expect(chip.emitted("click")).toHaveLength(1);
    chip.unmount();

    const skel = mount(HSkeleton, { props: { lines: 3 } });
    expect(skel.findAll(".animate-pulse")).toHaveLength(3);
    skel.unmount();
  });

  it("closes HModal on Escape key and close button with HeroUI overlay surface", async () => {
    const wrapper = mount(HModal, {
      props: { open: true, title: "测试弹窗", subtitle: "说明文字" },
      slots: { default: "<p>弹窗正文</p>" },
      global: { stubs: { Teleport: true } },
    });
    const dialog = wrapper.find("[role='dialog']");
    expect(dialog.exists()).toBe(true);
    expect(wrapper.text()).toContain("测试弹窗");
    expect(dialog.html()).toContain("bg-overlay");
    expect(dialog.html()).not.toContain("bg-white");

    window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(wrapper.emitted("close")).toHaveLength(1);

    await wrapper.find("button[aria-label='关闭弹窗']").trigger("click");
    expect(wrapper.emitted("close")).toHaveLength(2);
    wrapper.unmount();
  });

  it("mounts aria-hidden sliding pill on HTabs and restores trigger focus on HModal close", async () => {
    const tabs = mount(HTabs, {
      props: {
        modelValue: "a",
        items: [
          { id: "a", label: "选项A" },
          { id: "b", label: "选项B" },
        ],
      },
    });
    const pill = tabs.find('[data-hud-sliding-pill="true"]');
    expect(pill.exists()).toBe(true);
    expect(pill.attributes("aria-hidden")).toBe("true");
    tabs.unmount();

    const trigger = document.createElement("button");
    trigger.textContent = "打开弹窗";
    document.body.appendChild(trigger);
    trigger.focus();
    expect(document.activeElement).toBe(trigger);

    const modal = mount(HModal, {
      props: { open: false, title: "焦点回退验证" },
      slots: { default: '<button type="button" id="modal-inner-btn">确定</button>' },
      attachTo: document.body,
      global: { stubs: { Teleport: true } },
    });

    await modal.setProps({ open: true });
    expect(document.activeElement).not.toBe(trigger);

    await modal.setProps({ open: false });
    expect(document.activeElement).toBe(trigger);

    modal.unmount();
    trigger.remove();
  });
});
