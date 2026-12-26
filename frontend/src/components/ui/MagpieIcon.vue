<script setup lang="ts">
/**
 * Verbatim monochrome SVG glyphs extracted directly from yetone/magpie
 * (internal/gui/assets/index.html, app.js, navicons.js, plugins/library/client.js,
 * and plugins/sessions/client.js). Zero custom-drawn or Lucide icons.
 */
export type MagpieIconName =
  | "sidebar-toggle"
  | "panel-right"
  | "grid"
  | "sessions"
  | "library"
  | "usage"
  | "settings"
  | "search"
  | "open"
  | "sync"
  | "pin"
  | "close"
  | "copy"
  | "check"
  | "undo"
  | "up"
  | "down"
  | "chev-down"
  | "chev-right"
  | "chev-left"
  | "spin"
  | "cmd"
  | "bolt"
  | "trash"
  | "shield"
  | "shield-check"
  | "warn"
  | "doc"
  | "plus"
  | "stop"
  | "lock"
  | "play"
  | "eye"
  | "eye-off"
  | "rules"
  | "discover"
  | "context"
  | "network"
  | "clock"
  | "people"
  | "sliders"
  | "gauge"
  | "info"
  | "requests"
  | "cube"
  | "pulse";

interface PathGlyphSpec {
  readonly viewBox: string;
  readonly strokeWidth: number;
  readonly d: string;
}

const PATH_GLYPHS: Readonly<
  Record<Exclude<MagpieIconName, "sidebar-toggle" | "panel-right" | "settings" | "search" | "pin" | "stop">, PathGlyphSpec>
> = {
  // magpie app.js:5553 ("All models" 2x2 grid)
  grid: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.4,
    d: "M3 3h4v4H3zM9 3h4v4H9zM3 9h4v4H3zM9 9h4v4H9z",
  },
  // magpie index.html:74 ("Sessions" nav icon)
  sessions: {
    viewBox: "0 0 20 20",
    strokeWidth: 1.6,
    d: "M5.5 4h9A1.5 1.5 0 0 1 16 5.5v6a1.5 1.5 0 0 1-1.5 1.5h-7L4 16V5.5A1.5 1.5 0 0 1 5.5 4z",
  },
  // magpie index.html:75 ("Library" nav icon)
  library: {
    viewBox: "0 0 20 20",
    strokeWidth: 1.6,
    d: "M15.5 13.2H6.3a1.8 1.8 0 0 0 0 3.6h9.2V3.2H6.3A1.8 1.8 0 0 0 4.5 5v10",
  },
  // magpie index.html:83 ("Usage" nav icon)
  usage: {
    viewBox: "0 0 20 20",
    strokeWidth: 1.6,
    d: "M4 15.5v-7M8 15.5v-11M12 15.5v-5M16 15.5V6.5",
  },
  // magpie index.html:112 ("Open the main window" / external)
  open: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.5,
    d: "M6 3H3.5A1.5 1.5 0 0 0 2 4.5v8A1.5 1.5 0 0 0 3.5 14h8a1.5 1.5 0 0 0 1.5-1.5V10M9 2h5v5M14 2 8 8",
  },
  // magpie index.html:105 ("Sync / Refresh")
  sync: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.5,
    d: "M13.5 8a5.5 5.5 0 1 1-1.6-3.9M13.5 2v3h-3",
  },
  // magpie app.js:2001 (GUIDE_X)
  close: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.6,
    d: "M4.5 4.5l7 7M11.5 4.5l-7 7",
  },
  // magpie app.js:364 (COPY_ICON)
  copy: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.5,
    d: "M5.5 5.5V3.5h7v7h-2M3.5 5.5h7v7h-7z",
  },
  // magpie app.js:356 (CHECK)
  check: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.8,
    d: "m3.5 8.5 3 3 6-7",
  },
  // magpie plugins/sessions/client.js:231 (UNDO)
  undo: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.5,
    d: "M5.5 3.5 2.5 6.5l3 3M2.5 6.5H10a3.5 3.5 0 0 1 0 7H7",
  },
  // magpie index.html:98 (Update / Up arrow)
  up: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.8,
    d: "M8 13V3.5M3.75 7.5 8 3.25l4.25 4.25",
  },
  // magpie plugins/library/client.js:129 (GLYPH.down)
  down: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.6,
    d: "M8 3.5v9 M4.5 9 8 12.5 11.5 9",
  },
  // magpie app.js:351 (CHEV)
  "chev-down": {
    viewBox: "0 0 16 16",
    strokeWidth: 1.6,
    d: "m5.5 6.8 2.5 2.5 2.5-2.5",
  },
  // magpie app.js:354 (CHEV_R)
  "chev-right": {
    viewBox: "0 0 16 16",
    strokeWidth: 1.6,
    d: "m6.5 4.5 3 3.5-3 3.5",
  },
  // magpie app.js:355 (CHEV_L)
  "chev-left": {
    viewBox: "0 0 16 16",
    strokeWidth: 1.6,
    d: "m9.5 4.5-3 3.5 3 3.5",
  },
  // magpie app.js:2671 (CLI_SPIN)
  spin: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.6,
    d: "M13.5 8a5.5 5.5 0 1 1-5.5-5.5",
  },
  // magpie app.js:4302 (LAUNCH_GLYPH / terminal)
  cmd: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.5,
    d: "M2.5 3.5h11v9h-11zM5 6.5l2 1.75L5 10M8.5 10h2.5",
  },
  // magpie app.js:5862 (BOLT)
  bolt: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.4,
    d: "M9.25 1.75 3.75 9h4l-1 5.25L12.25 7h-4z",
  },
  // magpie plugins/sessions/client.js:229 (TRASH)
  trash: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.4,
    d: "M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.6 8.5h5.8l.6-8.5M7 7v4M9 7v4",
  },
  // magpie app.js:21196 (SHIELD)
  shield: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.4,
    d: "M8 1.8 13 3.6v4.1c0 3-2.1 5.4-5 6.5-2.9-1.1-5-3.5-5-6.5V3.6Z",
  },
  // magpie app.js:4203 (EXTRA_GLYPH AUTO_MODE)
  "shield-check": {
    viewBox: "0 0 16 16",
    strokeWidth: 1.4,
    d: "M8 2.25 3.25 4v3.75c0 2.9 2 5 4.75 6 2.75-1 4.75-3.1 4.75-6V4zM5.75 8l1.6 1.6 2.9-3",
  },
  // magpie plugins/library/client.js:112 (GLYPH.warn)
  warn: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.4,
    d: "M8 3 13.5 12.5h-11z M8 6.8v2.6 M8 11.1v.1",
  },
  // magpie plugins/library/client.js:122 (GLYPH.doc)
  doc: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.4,
    d: "M4 2.5h5.5L12 5v8.5H4z M9.5 2.5V5H12",
  },
  // magpie index.html:80 (g-plus centered)
  plus: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.6,
    d: "M8 3.5v9M3.5 8h9",
  },
  // magpie plugins/library/client.js:123 (GLYPH.lock)
  lock: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.4,
    d: "M5 7.5V5.5a3 3 0 0 1 6 0v2 M3.5 7.5h9v6h-9z",
  },
  // magpie app.js:363 (PLAY_ICON)
  play: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.5,
    d: "M5.5 3.75v8.5L12.25 8z",
  },
  // magpie app.js:3056 (EYE)
  eye: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.5,
    d: "M1.75 8S4.25 3.5 8 3.5 14.25 8 14.25 8 11.75 12.5 8 12.5 1.75 8 1.75 8ZM8 9.75a1.75 1.75 0 1 0 0-3.5 1.75 1.75 0 0 0 0 3.5Z",
  },
  // magpie app.js:3055 (EYE_OFF)
  "eye-off": {
    viewBox: "0 0 16 16",
    strokeWidth: 1.5,
    d: "M6.6 3.7A6.9 6.9 0 0 1 8 3.5c3.75 0 6.25 4.5 6.25 4.5a11 11 0 0 1-1.5 2M4.4 4.4C2.7 5.55 1.75 8 1.75 8S4.25 12.5 8 12.5c1.2 0 2.25-.45 3.1-1.05M6.75 6.75a1.75 1.75 0 0 0 2.5 2.5M2 2l12 12",
  },
  // magpie navicons.js (library.rules: page with checklist)
  rules: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.4,
    d: "M4 2.5h8v11H4z M6 5.5h4 M6 8h4 M6 10.8l1 1 2-2",
  },
  // magpie navicons.js (plugins.discover: compass)
  discover: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.4,
    d: "M8 2.5a5.5 5.5 0 1 0 0 11 5.5 5.5 0 0 0 0-11z M10.2 5.8 9 9 5.8 10.2 7 7z",
  },
  // magpie navicons.js (usage.context: stacked layers)
  context: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.4,
    d: "M8 2.25l5.5 3L8 8.25l-5.5-3z M2.5 8.25 8 11.25l5.5-3 M2.5 10.75 8 13.75l5.5-3",
  },
  // magpie navicons.js (settings.network: globe)
  network: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.4,
    d: "M8 2.5a5.5 5.5 0 1 0 0 11 5.5 5.5 0 0 0 0-11z M2.5 8h11 M8 2.5c1.6 1.7 2.3 3.5 2.3 5.5S9.6 11.8 8 13.5 M8 2.5C6.4 4.2 5.7 6 5.7 8s.7 3.8 2.3 5.5",
  },
  // magpie navicons.js (settings.sync: clock / schedule)
  clock: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.4,
    d: "M3.2 8.3a4.8 4.8 0 1 0 1.4-3.4 M2.8 2.9v2.4h2.4 M8 5.6V8.3l1.9 1.2",
  },
  // magpie navicons.js (library.subagents: community / people)
  people: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.4,
    d: "M6 3a2.2 2.2 0 1 0 0 4.4A2.2 2.2 0 0 0 6 3z M2 13c.5-2.2 2-3.4 4-3.4s3.5 1.2 4 3.4 M11.5 7.5a1.5 1.5 0 1 0 0 .01 M10.2 12.5c.3-1.3 1.1-2 2.3-2s1.6.5 1.9 1.4",
  },
  // magpie navicons.js (settings.general: sliders)
  sliders: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.4,
    d: "M3 5h10 M3 11h10 M6 3.5v3 M10 9.5v3",
  },
  // magpie navicons.js (settings.usage: gauge / meter)
  gauge: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.4,
    d: "M2.5 10.75a5.5 5.5 0 1 1 11 0 M8 10.75l2.5-3",
  },
  // magpie navicons.js (settings.about: info)
  info: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.4,
    d: "M8 2.5a5.5 5.5 0 1 0 0 11 5.5 5.5 0 0 0 0-11z M8 7.5v3.5 M8 5h.01",
  },
  // magpie navicons.js (usage.requests: bidirectional shuttle arrows)
  requests: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.4,
    d: "M3 5.5h9.5 M10.5 3.5l2 2-2 2 M13 10.5H3.5 M5.5 8.5l-2 2 2 2",
  },
  // magpie navicons.js (plugins.builtin: cube / toolbox)
  cube: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.4,
    d: "M8 2.5l5 2.5v6L8 13.5 3 11V5z M3 5l5 2.5L13 5 M8 7.5v6",
  },
  // magpie navicons.js (settings.otel: pulse)
  pulse: {
    viewBox: "0 0 16 16",
    strokeWidth: 1.4,
    d: "M2.5 8.5h2.5l1.5-4 3 7 1.5-3h2.5",
  },
};

withDefaults(
  defineProps<{
    readonly name: MagpieIconName;
    readonly size?: number;
    readonly filled?: boolean;
  }>(),
  {
    size: 14,
    filled: false,
  },
);
</script>

<template>
  <!-- magpie index.html:65 (sideToggle: left pane filled when open) -->
  <svg
    v-if="name === 'sidebar-toggle'"
    viewBox="0 0 16 16"
    :width="size"
    :height="size"
    class="shrink-0"
    aria-hidden="true"
  >
    <rect
      x="2.5"
      y="3.5"
      width="4"
      height="9"
      rx="1"
      fill="currentColor"
      :opacity="filled ? 0.24 : 0"
    />
    <g fill="none" stroke="currentColor" stroke-width="1.25" stroke-linecap="round">
      <rect x="1.75" y="2.75" width="12.5" height="10.5" rx="2.25" />
      <path d="M6.75 2.75v10.5" />
    </g>
  </svg>

  <!-- Right-pane counterpart of magpie index.html:65 -->
  <svg
    v-else-if="name === 'panel-right'"
    viewBox="0 0 16 16"
    :width="size"
    :height="size"
    class="shrink-0"
    aria-hidden="true"
  >
    <rect
      x="9.5"
      y="3.5"
      width="4"
      height="9"
      rx="1"
      fill="currentColor"
      :opacity="filled ? 0.24 : 0"
    />
    <g fill="none" stroke="currentColor" stroke-width="1.25" stroke-linecap="round">
      <rect x="1.75" y="2.75" width="12.5" height="10.5" rx="2.25" />
      <path d="M9.25 2.75v10.5" />
    </g>
  </svg>

  <!-- magpie index.html:119 (Settings gear) -->
  <svg
    v-else-if="name === 'settings'"
    viewBox="0 0 24 24"
    :width="size"
    :height="size"
    class="shrink-0"
    aria-hidden="true"
  >
    <g
      fill="none"
      stroke="currentColor"
      stroke-width="2"
      stroke-linecap="round"
      stroke-linejoin="round"
    >
      <path
        d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"
      />
      <circle cx="12" cy="12" r="3" />
    </g>
  </svg>

  <!-- magpie index.html:116 (Find / Search) -->
  <svg
    v-else-if="name === 'search'"
    viewBox="0 0 16 16"
    :width="size"
    :height="size"
    class="shrink-0"
    aria-hidden="true"
  >
    <g fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round">
      <circle cx="7" cy="7" r="4.25" />
      <path d="m10.25 10.25 3.25 3.25" />
    </g>
  </svg>

  <!-- magpie index.html:109 (Keep on top / Pin) -->
  <svg
    v-else-if="name === 'pin'"
    viewBox="0 0 24 24"
    :width="size"
    :height="size"
    class="shrink-0"
    aria-hidden="true"
  >
    <g
      fill="none"
      stroke="currentColor"
      stroke-width="2"
      stroke-linecap="round"
      stroke-linejoin="round"
    >
      <path d="M12 17v5" />
      <path
        d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"
      />
    </g>
  </svg>

  <!-- Minimal stop square -->
  <svg
    v-else-if="name === 'stop'"
    viewBox="0 0 16 16"
    :width="size"
    :height="size"
    class="shrink-0"
    aria-hidden="true"
  >
    <rect x="4.5" y="4.5" width="7" height="7" rx="1.25" fill="currentColor" />
  </svg>

  <!-- Single-path Magpie glyph -->
  <svg
    v-else
    :viewBox="PATH_GLYPHS[name].viewBox"
    :width="size"
    :height="size"
    class="shrink-0"
    aria-hidden="true"
  >
    <path
      :d="PATH_GLYPHS[name].d"
      fill="none"
      stroke="currentColor"
      :stroke-width="PATH_GLYPHS[name].strokeWidth"
      stroke-linecap="round"
      stroke-linejoin="round"
    />
  </svg>
</template>
