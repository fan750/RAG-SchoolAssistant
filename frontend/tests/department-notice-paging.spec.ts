import { describe, expect, it, vi } from "vitest";

import { fetchLatestCampusNotices, searchCampusNotices } from "../src/api/campus";

describe("department notice archive", () => {
  it("keeps source and query across empty batches and recognizes the final upstream page", async () => {
    const fetcher = vi.fn()
      .mockResolvedValueOnce(Response.json({ status: "ok", data: { items: [], has_next: true } }))
      .mockResolvedValueOnce(Response.json({
        status: "ok", data: { items: [{ title: "讲座", source: "嘉定" }], has_next: false },
      }));
    const page = await searchCampusNotices("通知", { fetcher }, 2, "jiading");
    expect(fetcher.mock.calls[0]?.[0]).toBe(
      "/api/v1/campus-services/notices?keyword=%E9%80%9A%E7%9F%A5&page=2&source=jiading",
    );
    expect(page).toMatchObject({ ok: true, value: { data: [], hasNext: true } });
    const last = await fetchLatestCampusNotices("jiading", { fetcher }, 3);
    expect(fetcher.mock.calls[1]?.[0]).toBe("/api/v1/campus-services/notices/latest?source=jiading&page=3");
    expect(last).toMatchObject({
      ok: true, value: { data: [{ title: "讲座", department: "嘉定" }], hasNext: false },
    });
  });

  it("preserves existing latest-notice consumers when there is no page metadata", async () => {
    const fetcher = vi.fn(async () => Response.json({ status: "partial", data: { items: [{ title: "活动" }] } }));
    const result = await fetchLatestCampusNotices("all", { fetcher });
    expect(fetcher).toHaveBeenCalledWith("/api/v1/campus-services/notices/latest?source=all", expect.anything());
    expect(result).toMatchObject({ ok: true, value: { data: [{ title: "活动" }], hasNext: null } });
  });
});
