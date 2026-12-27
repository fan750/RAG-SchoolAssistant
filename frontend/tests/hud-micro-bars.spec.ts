import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import { h } from "vue";

import HudMicroBars from "../src/components/ui/HudMicroBars.vue";

describe("HudMicroBars", () => {
  it("represents the week in order, including zero days and a selection at index zero", () => {
    const chart = mount(HudMicroBars, {
      props: {
        values: [2, 0, 4, 1, 3, 0, 0],
        labels: ["周一", "周二", "周三", "周四", "周五", "周六", "周日"],
        active: 0,
      },
    });
    expect(chart.attributes("data-tone")).toBe("mint");
    expect(chart.attributes("aria-label")).toBe("周一 2，周二 0，周三 4，周四 1，周五 3，周六 0，周日 0");
    expect(chart.findAll("[title]")).toHaveLength(7);
    expect(chart.get("[data-active]").attributes("title")).toBe("周一 2");
    expect(chart.findAll("[data-empty]").map(day => day.attributes("title"))).toEqual([
      "周二 0", "周六 0", "周日 0",
    ]);
    expect(chart.get('[title="周一 2"] span').attributes("style")).toContain("50%");
    expect(chart.get('[title="周三 4"] span').attributes("style")).toContain("min(0%");
    chart.unmount();
  });

  it("keeps each column in place across refreshes and renders only baselines for an empty week", async () => {
    const chart = mount(HudMicroBars, { props: { values: [0, 0, 0], tone: "blue" } });
    const first = chart.get('[title="第1天 0"] span');
    expect(chart.findAll("[data-empty]")).toHaveLength(3);
    expect(first.attributes("style")).toContain("100% - 1px");
    await chart.setProps({ values: [3, 2, 1], active: 2, tone: "violet" });
    expect(chart.get('[title="第1天 3"] span').element).toBe(first.element);
    expect(first.attributes("style")).toContain("min(0%");
    expect(chart.get("[data-active]").attributes("title")).toBe("第3天 1");
    expect(chart.attributes("data-tone")).toBe("violet");
    await chart.setProps({ values: [] });
    expect(chart.find('[role="img"]').exists()).toBe(false);
    chart.unmount();
  });

  it("leaves the surrounding button as the only control", async () => {
    let clicks = 0;
    const button = mount({
      render: () => h("button", { onClick: () => clicks++ }, [
        h(HudMicroBars, { values: [3, 0, 1], tone: "amber" }),
      ]),
    });
    expect(button.element.querySelector("button, [tabindex], [role=button]")).toBeNull();
    await button.get("[data-empty]").trigger("click");
    expect(clicks).toBe(1);
    button.unmount();
  });
});
