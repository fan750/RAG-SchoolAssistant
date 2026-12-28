import { mount } from "@vue/test-utils";
import { afterEach, expect, it, vi } from "vitest";

import HTabs from "../src/components/ui/HTabs.vue";

afterEach(() => {
  delete document.documentElement.dataset.motion;
  vi.restoreAllMocks();
});

async function mountedTabs() {
  const tabs = mount(HTabs, {
    attachTo: document.body,
    props: {
      modelValue: "",
      items: [{ id: "slots", label: "按节次" }, { id: "days", label: "按天" }],
    },
  });
  // happy-dom has no layout or Web Animations engine. Supply a scaled, scrolled track.
  const track = tabs.get('[role="tablist"]').element as HTMLElement;
  Object.defineProperties(track, {
    offsetWidth: { value: 100 },
    scrollLeft: { value: 10 },
  });
  vi.spyOn(track, "getBoundingClientRect").mockReturnValue(new DOMRect(50, 30, 200, 52));
  const buttons = tabs.findAll("button");
  for (const [index, button] of buttons.entries()) {
    const width = index === 0 ? 57 : 45;
    Object.defineProperties(button.element, {
      offsetWidth: { value: width },
      offsetHeight: { value: 22 },
    });
    vi.spyOn(button.element, "getBoundingClientRect").mockReturnValue(
      new DOMRect(index === 0 ? 34 : 148, 34, width * 2, 44),
    );
  }
  const pill = tabs.get("[data-hud-sliding-pill]").element as HTMLElement;
  const cancel = vi.fn();
  const animate = vi.fn(() => ({ cancel }));
  Object.defineProperty(pill, "animate", { value: animate });
  await tabs.setProps({ modelValue: "slots" });
  return { tabs, pill, animate, cancel };
}

it("glides once to the selected width without a squeeze or a restart on an unrelated render", async () => {
  const { tabs, pill, animate, cancel } = await mountedTabs();
  expect(animate).not.toHaveBeenCalled();
  expect(pill.style.transform).toBe("translate(2px, 2px)");
  await tabs.setProps({ modelValue: "days" });
  expect(animate).toHaveBeenCalledWith(
    [
      { transform: "translate(2px, 2px)", width: "57px" },
      { transform: "translate(59px, 2px)", width: "45px" },
    ],
    { id: "thumb", duration: 280, easing: "cubic-bezier(.2, .8, .2, 1)" },
  );
  expect(pill.style.height).toBe("22px");
  await tabs.setProps({ ariaLabel: "每周课时" });
  await new Promise(requestAnimationFrame);
  expect(animate).toHaveBeenCalledTimes(1);
  expect(cancel).not.toHaveBeenCalled();
  tabs.unmount();
  expect(cancel).toHaveBeenCalledOnce();
});

it("reverses from the currently rendered position and width", async () => {
  const { tabs, pill, animate, cancel } = await mountedTabs();
  await tabs.setProps({ modelValue: "days" });
  pill.style.transform = "matrix(1, 0, 0, 1, 43.16, 2)";
  pill.style.width = "48.33px";
  await tabs.setProps({ modelValue: "slots" });
  expect(cancel).toHaveBeenCalledOnce();
  expect(animate).toHaveBeenLastCalledWith(
    [
      { transform: "matrix(1, 0, 0, 1, 43.16, 2)", width: "48.33px" },
      { transform: "translate(2px, 2px)", width: "57px" },
    ],
    expect.objectContaining({ duration: 280 }),
  );
  tabs.unmount();
});

it.each(["system", "app"])("immediately places the selected pill for %s reduced motion", async (source) => {
  const { tabs, pill, animate } = await mountedTabs();
  if (source === "system") {
    vi.spyOn(window, "matchMedia").mockReturnValue({ matches: true } as MediaQueryList);
  } else {
    document.documentElement.dataset.motion = "reduce";
  }
  await tabs.setProps({ modelValue: "days" });
  expect(pill.style.transform).toBe("translate(59px, 2px)");
  expect(pill.style.width).toBe("45px");
  expect(animate).not.toHaveBeenCalled();
  tabs.unmount();
});
