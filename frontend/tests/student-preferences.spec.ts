import { afterEach, expect, it, vi } from "vitest";

async function reloadPreferences() {
  vi.resetModules();
  const { useStudentPrefs } = await import("../src/api/studentBoard");
  return useStudentPrefs();
}

afterEach(() => {
  localStorage.clear();
});

it("enables edge glow by default and remembers explicit changes across reloads", async () => {
  const initial = await reloadPreferences();
  expect(initial.prefs.value.glowEnabled).toBe(true);
  initial.setGlowEnabled(false);
  initial.setEdgeSide("edge-left");
  const reopened = await reloadPreferences();
  expect(reopened.prefs.value).toMatchObject({ glowEnabled: false, edgeSide: "edge-left" });
  reopened.setGlowEnabled(true);
  expect((await reloadPreferences()).prefs.value.glowEnabled).toBe(true);
});

it.each([
  { flags: {}, enabled: true },
  { flags: { glowEnabled: true }, enabled: true },
  { flags: { glowEnabled: false }, enabled: false },
  { flags: { edgeGlowEnabled: false }, enabled: true },
  { flags: { edgeGlowEnabled: true, glowEnabled: false }, enabled: false },
])("reads $flags and keeps dock, dorm and display choices", async ({ flags, enabled }) => {
  const initial = await reloadPreferences();
  initial.setEdgeSide("edge-left");
  const key = localStorage.key(0)!;
  const saved = {
    edgeSide: "edge-left",
    dormCampus: "嘉定校区",
    dormBuilding: "友园8号楼",
    dormFloor: "4层",
    dormRoom: "422",
    demoMode: true,
    glowStyle: "dots",
    glowEffect: "flow",
  };
  localStorage.setItem(key, JSON.stringify({ ...saved, ...flags }));
  const upgraded = await reloadPreferences();
  expect(upgraded.prefs.value).toEqual({ ...saved, glowEnabled: enabled });
  upgraded.setGlowEnabled(!enabled);
  expect(JSON.parse(localStorage.getItem(key)!)).toEqual({ ...saved, glowEnabled: !enabled });
  expect((await reloadPreferences()).prefs.value).toEqual({ ...saved, glowEnabled: !enabled });
});
