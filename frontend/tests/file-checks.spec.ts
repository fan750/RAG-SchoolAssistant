import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";

import FileChecks from "../src/components/workbench/FileChecks.vue";

const file = (name: string) => new File(["example"], name);
const show = (original: string, ...files: File[]) => mount(FileChecks, { props: { original, files } });

afterEach(() => vi.unstubAllGlobals());

describe("作业提交前检查", () => {
  it("根据原文和当前文件即时提示缺失格式和命名，不读取内容", async () => {
    const fetcher = vi.fn();
    vi.stubGlobal("fetch", fetcher);
    const panel = show("提交 PDF 报告和 ZIP 源码。报告命名为学号_姓名.pdf。", file("report.pdf"));
    expect(panel.text()).toContain("未选择 ZIP");
    expect(panel.text()).toContain("report.pdf 请核对");
    expect(panel.text()).toContain("学号_姓名");
    await panel.setProps({ files: [file("123_小明.PDF"), file("project.zip")] });
    expect(panel.text()).not.toMatch(/未选择|请核对/);
    expect(fetcher).not.toHaveBeenCalled();
  });

  it("不把参考附件、可选格式或无需提交的文件列为缺失项", () => {
    const panel = show("参考附件 PDF。提交 DOCX 或 PDF。无需提交 ZIP。可选交 PPTX。", file("a.docx"));
    expect(panel.text()).toBe("");
  });

  it("分别核对源码和报告，忽略可选截图", () => {
    expect(show("提交 PDF 报告和源代码。", file("a.pdf")).text()).toContain("源码");
    expect(show("提交 PDF 报告和源代码。", file("a.pdf"), file("a.cpp")).text()).not.toContain("源码");
    expect(show("提交 PDF，截图可选。", file("a.png")).text()).toContain("未选择 PDF");
  });

  it("列出空文件，不凭空给出检查通过的结论", () => {
    expect(show("", new File([], "empty.txt")).text()).toContain("empty.txt 是空文件");
    expect(show("提交 PDF。").text()).toBe("");
    expect(show("", file("example.txt")).text()).toBe("");
  });

  it("点击后仅传 PDF 字节给本机，区分达到页数上限和超限，换文件后清除旧结果", async () => {
    const fetcher = vi.fn().mockResolvedValueOnce(Response.json({ pages: 5 }));
    vi.stubGlobal("fetch", fetcher);
    const pdf = file("report.PDF");
    const panel = show("仅限 PDF，最多五页。", pdf, file("notes.doc"));
    await panel.get("button").trigger("click");
    await flushPromises();
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(fetcher).toHaveBeenCalledWith("/api/v1/insights/file-check/pdf", expect.objectContaining({
      method: "POST", body: pdf,
    }));
    expect(panel.text()).toContain("5 页");
    expect(panel.text()).not.toContain("超过");
    await panel.setProps({ original: "报告不超过 4 页。" });
    expect(panel.text()).toContain("超过 4 页上限");
    await panel.setProps({ files: [file("new.pdf")] });
    expect(panel.text()).not.toContain("5 页");
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it("按打包要求检查 ZIP 目录中的材料", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(Response.json({ count: 2, extensions: ["py"] })));
    const panel = show("将 PDF 报告和源代码打包为 ZIP 提交。", file("project.zip"));
    expect(panel.text()).not.toContain("未选择 PDF");
    await panel.get("button").trigger("click");
    await flushPromises();
    expect(panel.text()).toContain("共 2 个文件");
    expect(panel.text()).toContain("ZIP 内未找到 PDF");
    expect(panel.text()).not.toContain("未识别到常见源码");
  });

  it("内容检查失败仍保留格式提醒", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(new Response(null, { status: 422 })));
    const panel = show("提交 PDF 和 ZIP。", file("project.zip"));
    await panel.get("button").trigger("click");
    await flushPromises();
    expect(panel.text()).toContain("无法读取 ZIP");
    expect(panel.text()).toContain("未选择 PDF");
  });

  it("非本机页面仅提示名称和格式", () => {
    vi.stubGlobal("location", new URL("https://example.org/"));
    const panel = show("提交 PDF 和 ZIP。", file("example.pdf"));
    expect(panel.text()).toContain("未选择 ZIP");
    expect(panel.find("button").exists()).toBe(false);
  });
});
