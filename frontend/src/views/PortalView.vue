<script setup lang="ts">
import { computed } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useAuthStore } from "../composables/useAuthStore";
import { vSlidingPill } from "../composables/useSlidingIndicator";
import AcademicPanel from "../components/portal/AcademicPanel.vue";
import CoursePanel from "../components/portal/CoursePanel.vue";
import LibraryPanel from "../components/portal/LibraryPanel.vue";
import NoticesPanel from "../components/portal/NoticesPanel.vue";
import ServicesPanel from "../components/portal/ServicesPanel.vue";
import TravelPanel from "../components/portal/TravelPanel.vue";

const tabs = [
  { id: "notices", label: "通知与社区", component: NoticesPanel },
  { id: "curriculum", label: "考试与学业", component: AcademicPanel },
  { id: "courses", label: "选课", component: CoursePanel },
  { id: "guides", label: "办事", component: ServicesPanel },
  { id: "library", label: "图书馆", component: LibraryPanel },
  { id: "life", label: "出行与场馆", component: TravelPanel },
] as const;
const auth = useAuthStore();
const route = useRoute();
const router = useRouter();
const selected = computed(() => tabs.find(tab => tab.id === route.query.tab) ?? tabs[0]);

function selectTab(id: string): void {
  if (selected.value.id !== id && tabs.some(tab => tab.id === id)) void router.push({ path: "/portal", query: id === "notices" ? {} : { tab: id } });
}

function moveTab(event: KeyboardEvent): void {
  const index = tabs.indexOf(selected.value);
  const targets: Record<string, number> = {
    ArrowLeft: (index + tabs.length - 1) % tabs.length,
    ArrowRight: (index + 1) % tabs.length,
    Home: 0,
    End: tabs.length - 1,
  };
  const target = targets[event.key];
  if (target === undefined) return;
  event.preventDefault();
  const tab = tabs[target];
  if (tab) {
    selectTab(tab.id);
    document.getElementById(`tab-${tab.id}`)?.focus({ preventScroll: true });
  }
}
</script>

<template>
  <section class="portal-root" data-testid="portal-toolbox-view">
    <nav v-sliding-pill="selected.id" role="tablist" aria-label="校园百宝箱功能分区" class="portal-tabs" @keydown="moveTab">
      <button v-for="tab in tabs" :id="`tab-${tab.id}`" :key="tab.id" role="tab" type="button"
        :aria-selected="tab === selected" :tabindex="tab === selected ? 0 : -1"
        aria-controls="portal-body" @click="selectTab(tab.id)">{{ tab.label }}</button>
    </nav>
    <div id="portal-body" class="portal-body" role="tabpanel" :aria-labelledby="`tab-${selected.id}`">
      <Transition name="pt-view">
        <KeepAlive :key="auth.authVersion.value">
          <component :is="selected.component" :key="selected.id" class="portal-section" @select="selectTab" />
        </KeepAlive>
      </Transition>
    </div>
  </section>
</template>

<style>
.portal-root {
  container: portal / inline-size;
  --pt-gap: 14px;
  --pt-pad: 18px;
  --pt-motion: var(--hud-ease-island);
  min-width: 0;
  min-height: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
  padding: 10px 20px 16px;
  color: var(--foreground);
  gap: var(--pt-gap);
}
.portal-tabs {
  align-self: flex-start;
  display: flex;
  flex: none;
  align-items: center;
  gap: 2px;
  max-width: 100%;
  padding: 3px;
  border-radius: 9px;
  background: var(--hud-seg-bg);
}
.portal-tabs button {
  height: 28px;
  padding: 0 clamp(12px,1.65cqw,23px);
  font-size: 13px;
  font-weight: 500;
  border-radius: 7px;
  cursor: pointer;
  color: var(--muted);
  white-space: nowrap;
  transition: color .15s, background-color .15s;
}
.portal-tabs button[aria-selected=true] { color: var(--foreground); font-weight: 620; }
.portal-tabs button:hover { color: var(--foreground); }
.portal-tabs .hud-sliding-pill,.portal-tabs:not([data-sliding-ready]) button[aria-selected=true] {
  background: var(--hud-seg-active);
  box-shadow: var(--hud-seg-active-shadow);
}
.portal-body { position:relative; min-height:0; min-width:0; flex:1; isolation:isolate }
.portal-body > .portal-section { height:100%; min-height:0; min-width:0 }
.portal-root .pt-split {
  display:grid;
  grid-template-columns:minmax(0,1.65fr) minmax(275px,1fr);
  grid-template-rows:minmax(0,1fr);
  gap:var(--pt-gap);
  height:100%;
}
.portal-root .pt-panel {
  padding:0 var(--pt-pad);
  min-height:0;
  min-width:0;
  overflow:hidden;
  display:flex;
  flex-direction:column;
  border-radius:12px;
  background:var(--surface);
}
.portal-root .pt-head {
  display:flex;
  height:52px;
  flex-shrink:0;
  align-items:center;
  gap:10px;
  min-width:0;
}
.portal-root .pt-head h2 {font-size:15px;font-weight:620;letter-spacing:-.01em}
.portal-root .pt-scroll {flex:1;min-height:0;overflow-y:auto;overscroll-behavior:contain;padding-bottom:14px}
.portal-root .pt-input {
  min-width:0;
  border-radius:10px;
  background:var(--surface-secondary);
  height:32px;
  padding:0 12px;
  font-size:13px;
  color:var(--foreground);
}
.portal-root .pt-input:focus-visible {outline:2px solid color-mix(in oklab,var(--accent) 60%,transparent);outline-offset:-1px}
.portal-root .pt-action {font-size:12px;color:var(--hud-ink-2);cursor:pointer}
.portal-root .pt-action:hover {color:var(--foreground);text-decoration:underline;text-underline-offset:3px}
.portal-root .pt-muted,.portal-root .pt-empty {color:var(--muted);font-size:12px}
.portal-root .pt-empty {font-size:13px;flex:1;display:flex;align-items:center;justify-content:center;gap:9px;min-height:54px}
.portal-root :where(button,select,a):not(:disabled) {cursor:pointer}
.portal-root :where(button,select,a):focus-visible {outline:2px solid var(--accent);outline-offset:1px}
.portal-root .pt-tool {
  display:inline-flex;
  align-items:center;
  justify-content:center;
  height:28px;
  width:28px;
  flex-shrink:0;
  border-radius:9px;
  color:var(--muted);
  transition:background-color .16s var(--pt-motion), color .16s var(--pt-motion), transform .16s var(--pt-motion);
}
.portal-root .pt-tool:hover:not(:disabled) {color:var(--foreground);background:var(--surface-secondary)}
.portal-root .pt-tool:disabled {opacity:.32;cursor:default}
/* Hide the outgoing page immediately while Vue returns it to KeepAlive. */
.portal-root .portal-body :is(.pt-view-leave-active,.pt-next-leave-active,.pt-prev-leave-active) {display:none}
@media (prefers-reduced-motion:no-preference) {
  .portal-root .pt-tool:active:not(:disabled) {transform:scale(.9)}
  .portal-body > .pt-view-enter-active {animation:pt-fade-in .24s var(--pt-motion)}
  [data-nav-layout="top"] .portal-body > .pt-view-enter-active {animation-name:pt-view-in}
  .portal-root :is(.pt-next-enter-active,.pt-prev-enter-active,.pt-reader-enter-active) {
    animation:pt-content-in .22s var(--pt-motion);
  }
  @keyframes pt-fade-in {from {opacity:0}}
  @keyframes pt-view-in {from {opacity:0;transform:translateY(5px)}}
  @keyframes pt-content-in {from {opacity:.5;transform:translateY(2px)}}
}
@media (max-width:1150px),(max-height:735px) {
  .portal-root { --pt-gap:10px;--pt-pad:14px;padding:6px 14px 12px }
  .portal-root .pt-head {height:45px;gap:7px}
  .portal-tabs button {height:26px}
}
@container portal (max-width:679px) {
  .portal-tabs {display:grid;grid-template-columns:repeat(3,1fr);width:100%}
  .portal-tabs button {font-size:12px;padding:0 4px}
  .portal-body {overflow:auto}
  .portal-body > .portal-section {height:auto;min-height:100%}
  .portal-root .pt-split {grid-template-columns: minmax(0,1fr);grid-template-rows:auto}
  .portal-root .pt-panel {min-height:230px}
}
@media (max-height:599px) {
  .portal-body {overflow:auto}
  .portal-body > .portal-section {min-height:490px}
}
@media (prefers-reduced-motion:reduce) {
  .portal-root *, .portal-root *::before, .portal-root *::after {transition:none!important;animation:none!important}
}
</style>
