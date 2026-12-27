import { describe, expect, it, vi } from "vitest";

import { fetchPublicEntries, fetchPublicEntriesPage } from "../src/api/client";

const lecture = {
  entry_id: "00000000-0000-4000-8000-000000000010",
  title: "周五讲座",
  scene: "lecture",
  display_status: "published",
  pending_fields: [],
  source_url: "https://example.edu/lectures/10",
};

describe("public entry paging", () => {
  it("passes through the scene, selected page, page size and cancellation, retaining the header total", async () => {
    const { signal } = new AbortController();
    const fetcher = vi.fn(async () => Response.json([lecture], { headers: { "X-Total-Count": "21" } }));
    const result = await fetchPublicEntriesPage({ page: 5, pageSize: 5, scene: "lecture", signal, fetcher });
    expect(fetcher).toHaveBeenCalledWith(
      "/api/v1/public/entries?page=5&page_size=5&scene=lecture",
      expect.objectContaining({ signal }),
    );
    expect(result).toMatchObject({ ok: true, value: { total: 21, items: [{ title: lecture.title }] } });
  });

  it("reads legacy list responses and leaves existing list consumers unchanged", async () => {
    const fetcher = vi.fn(async () => Response.json([lecture]));
    const old = await fetchPublicEntries({ fetcher });
    expect(old.ok).toBe(true);
    const result = await fetchPublicEntriesPage({ page: 1, pageSize: 5, fetcher });
    expect(result).toEqual({ ok: true, value: { total: 1, items: old.ok && old.value } });
  });

  it("retains totals for empty pages and keeps pending locations hidden", async () => {
    const empty = await fetchPublicEntriesPage({
      page: 7, pageSize: 5, fetcher: async () => Response.json([], { headers: { "X-Total-Count": "22" } }),
    });
    expect(empty).toEqual({ ok: true, value: { total: 22, items: [] } });
    const leaked = await fetchPublicEntriesPage({
      page: 1, pageSize: 5, fetcher: async () => Response.json([{
        ...lecture, display_status: "pending_change", confirmed_location: "旧地点", pending_fields: ["location"],
      }]),
    });
    expect(leaked.ok).toBe(false);
  });
});
