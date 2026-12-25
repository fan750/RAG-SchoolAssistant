<script setup lang="ts">
import { computed, ref } from "vue";

import { postNativeHudMessage } from "../composables/useHudTheme";
import { parseMarkdownBlocks } from "../utils/markdownLite";
import MagpieIcon from "./ui/MagpieIcon.vue";

const props = withDefaults(
  defineProps<{
    readonly content: string;
    readonly compact?: boolean;
  }>(),
  {
    compact: false,
  },
);

const blocks = computed(() => parseMarkdownBlocks(props.content));
const copiedBlockIdx = ref<number | null>(null);

async function copyCodeBlock(code: string, idx: number): Promise<void> {
  try {
    if (typeof navigator !== "undefined" && navigator.clipboard !== undefined) {
      await navigator.clipboard.writeText(code);
      copiedBlockIdx.value = idx;
      window.setTimeout(() => {
        if (copiedBlockIdx.value === idx) {
          copiedBlockIdx.value = null;
        }
      }, 1600);
    }
  } catch {
    // Clipboard unavailable in restricted context.
  }
}

function handleLinkClick(event: MouseEvent, href: string): void {
  if (postNativeHudMessage({ action: "openExternal", url: href })) {
    event.preventDefault();
  }
}
</script>

<template>
  <div
    :class="[
      'text-foreground',
      compact ? 'space-y-2 text-[13px] leading-[1.62]' : 'space-y-2.5 text-[14px] leading-[1.7]',
    ]"
  >
    <template v-for="(block, idx) in blocks" :key="idx">
      <h3
        v-if="block.kind === 'heading' && block.level === 2"
        :class="[
          'font-semibold tracking-tight text-foreground pt-1',
          compact ? 'text-[14px]' : 'text-[15.5px]',
        ]"
      >
        <template v-for="(seg, sIdx) in block.segments" :key="sIdx">
          <strong v-if="seg.kind === 'bold'" class="font-semibold">{{ seg.value }}</strong>
          <code
            v-else-if="seg.kind === 'code'"
            class="rounded-md bg-surface-secondary px-1.5 py-0.5 font-mono text-[0.88em] text-foreground"
          >{{ seg.value }}</code>
          <a
            v-else-if="seg.kind === 'link'"
            :href="seg.href"
            target="_blank"
            rel="noopener noreferrer"
            class="text-accent-soft-foreground underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
            @click="handleLinkClick($event, seg.href)"
          >{{ seg.label }}</a>
          <template v-else>{{ seg.value }}</template>
        </template>
      </h3>

      <h4
        v-else-if="block.kind === 'heading'"
        :class="[
          'font-semibold text-foreground pt-0.5',
          compact ? 'text-[13px]' : 'text-[14.5px]',
        ]"
      >
        <template v-for="(seg, sIdx) in block.segments" :key="sIdx">
          <strong v-if="seg.kind === 'bold'" class="font-semibold">{{ seg.value }}</strong>
          <code
            v-else-if="seg.kind === 'code'"
            class="rounded-md bg-surface-secondary px-1.5 py-0.5 font-mono text-[0.88em] text-foreground"
          >{{ seg.value }}</code>
          <a
            v-else-if="seg.kind === 'link'"
            :href="seg.href"
            target="_blank"
            rel="noopener noreferrer"
            class="text-accent-soft-foreground underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
            @click="handleLinkClick($event, seg.href)"
          >{{ seg.label }}</a>
          <template v-else>{{ seg.value }}</template>
        </template>
      </h4>

      <p v-else-if="block.kind === 'paragraph'" class="whitespace-pre-wrap break-words">
        <template v-for="(seg, sIdx) in block.segments" :key="sIdx">
          <strong v-if="seg.kind === 'bold'" class="font-semibold text-foreground">{{ seg.value }}</strong>
          <code
            v-else-if="seg.kind === 'code'"
            class="rounded-md bg-surface-secondary px-1.5 py-0.5 font-mono text-[0.88em] text-foreground"
          >{{ seg.value }}</code>
          <a
            v-else-if="seg.kind === 'link'"
            :href="seg.href"
            target="_blank"
            rel="noopener noreferrer"
            class="text-accent-soft-foreground underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
            @click="handleLinkClick($event, seg.href)"
          >{{ seg.label }}</a>
          <template v-else>{{ seg.value }}</template>
        </template>
      </p>

      <ul v-else-if="block.kind === 'ul'" class="space-y-1.5 pl-4 list-disc marker:text-muted">
        <li v-for="(item, iIdx) in block.items" :key="iIdx" class="pl-0.5 break-words">
          <template v-for="(seg, sIdx) in item" :key="sIdx">
            <strong v-if="seg.kind === 'bold'" class="font-semibold text-foreground">{{ seg.value }}</strong>
            <code
              v-else-if="seg.kind === 'code'"
              class="rounded-md bg-surface-secondary px-1.5 py-0.5 font-mono text-[0.88em] text-foreground"
            >{{ seg.value }}</code>
            <a
              v-else-if="seg.kind === 'link'"
              :href="seg.href"
              target="_blank"
              rel="noopener noreferrer"
              class="text-accent-soft-foreground underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
              @click="handleLinkClick($event, seg.href)"
            >{{ seg.label }}</a>
            <template v-else>{{ seg.value }}</template>
          </template>
        </li>
      </ul>

      <ol v-else-if="block.kind === 'ol'" class="space-y-1.5 pl-5 list-decimal marker:text-muted">
        <li v-for="(item, iIdx) in block.items" :key="iIdx" class="pl-0.5 break-words">
          <template v-for="(seg, sIdx) in item" :key="sIdx">
            <strong v-if="seg.kind === 'bold'" class="font-semibold text-foreground">{{ seg.value }}</strong>
            <code
              v-else-if="seg.kind === 'code'"
              class="rounded-md bg-surface-secondary px-1.5 py-0.5 font-mono text-[0.88em] text-foreground"
            >{{ seg.value }}</code>
            <a
              v-else-if="seg.kind === 'link'"
              :href="seg.href"
              target="_blank"
              rel="noopener noreferrer"
              class="text-accent-soft-foreground underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
              @click="handleLinkClick($event, seg.href)"
            >{{ seg.label }}</a>
            <template v-else>{{ seg.value }}</template>
          </template>
        </li>
      </ol>

      <blockquote
        v-else-if="block.kind === 'blockquote'"
        class="rounded-xl bg-surface-secondary px-3.5 py-2 text-muted text-[0.94em] whitespace-pre-wrap"
      >
        <template v-for="(seg, sIdx) in block.segments" :key="sIdx">
          <strong v-if="seg.kind === 'bold'" class="font-semibold text-foreground">{{ seg.value }}</strong>
          <code
            v-else-if="seg.kind === 'code'"
            class="rounded-md bg-default px-1.5 py-0.5 font-mono text-[0.88em] text-foreground"
          >{{ seg.value }}</code>
          <a
            v-else-if="seg.kind === 'link'"
            :href="seg.href"
            target="_blank"
            rel="noopener noreferrer"
            class="text-accent-soft-foreground underline"
            @click="handleLinkClick($event, seg.href)"
          >{{ seg.label }}</a>
          <template v-else>{{ seg.value }}</template>
        </template>
      </blockquote>

      <div
        v-else-if="block.kind === 'code'"
        class="overflow-hidden rounded-2xl bg-surface-secondary"
      >
        <div class="flex items-center justify-between gap-2 px-3.5 py-1.5 text-[11px] text-muted">
          <span class="font-mono">{{ block.lang || "text" }}</span>
          <button
            type="button"
            class="button button--ghost button--sm !h-6 !px-2 !text-[11px] !rounded-full text-muted hover:text-foreground"
            @click="copyCodeBlock(block.code, idx)"
          >
            <MagpieIcon v-if="copiedBlockIdx === idx" name="check" :size="12" class="text-success" />
            <MagpieIcon v-else name="copy" :size="12" />
            <span>{{ copiedBlockIdx === idx ? "已复制" : "复制" }}</span>
          </button>
        </div>
        <pre class="hud-bare-scroll overflow-x-auto px-3.5 pb-3 pt-0.5 font-mono text-[12px] leading-[1.55] text-foreground"><code>{{ block.code }}</code></pre>
      </div>
    </template>
  </div>
</template>
