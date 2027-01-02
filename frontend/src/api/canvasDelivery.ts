import { buildRequestInit, p, readHttpErrorMessage, requestJson, requestVoid, type Parser } from "./guards";

const readReview = p.object("CanvasPreview", {
  ticket: p.reqStr("ticket"),
  title: p.reqStr("title"),
  course: p.num("course_id", { int: true }),
  assignment: p.num("assignment_id", { int: true }),
  attempt: p.num("attempt", { int: true, min: 0 }),
  remaining: p.optNum("remaining", { int: true }),
  group: p.bool("group"),
});
export type Review = typeof readReview extends Parser<infer T> ? T : never;
const readReceipt = p.object("CanvasReceipt", {
  status: p.enumOf("status", ["submitted", "uncertain"]),
  attempt: p.optNum("attempt", { int: true }),
  time: p.optStr("submitted_at"),
});

function encodeFile(file: File): Promise<{ name: string; base64: string }> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(reader.error);
    reader.onload = () => {
      const data = String(reader.result);
      resolve({ name: file.name, base64: data.slice(data.indexOf(",") + 1) });
    };
    reader.readAsDataURL(file);
  });
}

export function canvasDelivery(course: string, assignment: string) {
  const path = `/api/v1/insights/canvas/${encodeURIComponent(course)}/${encodeURIComponent(assignment)}`;
  return {
    async preview(material: { text: string } | { url: string } | { files: readonly File[] }) {
      const jsonBody = "files" in material ? { files: await Promise.all(material.files.map(encodeFile)) } : material;
      return requestJson(path + "/preview", readReview, { jsonBody });
    },
    async confirm(action: "submit" | "receipt", ticket: string) {
      const response = await fetch(path + "/" + action, buildRequestInit({
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ticket }),
      }));
      if (response.status >= 400 && response.status < 500) {
        return { rejected: await readHttpErrorMessage(response) };
      }
      if (!response.ok) return null;
      const receipt = readReceipt(await response.json());
      return receipt.ok ? receipt.value : null;
    },
    discard(ticket: string) {
      return requestVoid(path + "/discard", { jsonBody: { ticket } }).catch(() => null);
    },
  };
}
