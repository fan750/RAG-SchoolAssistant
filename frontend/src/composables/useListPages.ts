import { computed, ref, watch, type Ref } from "vue";

export function useListPages(total: Readonly<Ref<number>>, rowHeight: number, initialSize: number) {
  const list = ref<HTMLElement>();
  const page = ref(1);
  const size = ref(initialSize);
  const pages = computed(() => Math.max(1, Math.ceil(total.value / size.value)));
  const start = computed(() => (page.value - 1) * size.value);
  const direction = ref("pt-next");

  watch(pages, last => { if (page.value > last) page.value = last; });
  watch(page, (to, from) => { direction.value = to > from ? "pt-next" : "pt-prev"; });

  // When resizing, keep the former first item visible on the new page.
  function fit(height: number): void {
    if (height < rowHeight) return;
    const count = Math.max(1, Math.floor(height / rowHeight));
    if (count === size.value) return;
    const first = start.value;
    size.value = count;
    page.value = Math.floor(first / count) + 1;
  }

  watch(list, (element, _, onCleanup) => {
    if (!element || typeof ResizeObserver === "undefined") return;
    fit(element.clientHeight);
    const observer = new ResizeObserver(([entry]) => { if (entry) fit(entry.contentRect.height); });
    observer.observe(element);
    onCleanup(() => observer.disconnect());
  }, { flush: "post" });
  return { list, page, size, start, direction };
}
