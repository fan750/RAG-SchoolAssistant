import { buildRequestInit, p } from "./guards";

export type FileSummary =
  | { pages: number }
  | { count: number; extensions: readonly string[] }
  | { error: string };

const pdf = p.object("PdfSummary", { pages: p.num("pages") });
const zip = p.object("ZipSummary", { count: p.num("count"), extensions: p.strList("extensions") });

export async function inspectFile(file: File, signal: AbortSignal): Promise<FileSummary> {
  const kind = /\.pdf$/i.test(file.name) ? "pdf" : "zip";
  const response = await fetch(`/api/v1/insights/file-check/${kind}`, {
    ...buildRequestInit({ method: "POST", signal }),
    headers: { "Content-Type": "application/octet-stream" },
    redirect: "error",
    body: file,
  });
  if (response.status === 401) return { error: "请先登录" };
  if (response.status === 422) return { error: `无法读取 ${kind.toUpperCase()}` };
  if (!response.ok) return { error: "检查失败" };
  const result = (kind === "pdf" ? pdf : zip)(await response.json());
  return result.ok ? result.value : { error: "检查失败" };
}
