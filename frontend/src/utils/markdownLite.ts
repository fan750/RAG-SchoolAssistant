/**
 * Lightweight, zero-dependency, XSS-safe Markdown block & inline parser for AI Assistant replies.
 * Produces strictly typed AST nodes rendered by Vue templates without `v-html`.
 */

export type InlineSegment =
  | { readonly kind: "text"; readonly value: string }
  | { readonly kind: "bold"; readonly value: string }
  | { readonly kind: "code"; readonly value: string }
  | { readonly kind: "link"; readonly label: string; readonly href: string };

export type MarkdownBlock =
  | { readonly kind: "heading"; readonly level: 2 | 3; readonly segments: readonly InlineSegment[] }
  | { readonly kind: "paragraph"; readonly segments: readonly InlineSegment[] }
  | { readonly kind: "ul"; readonly items: readonly (readonly InlineSegment[])[] }
  | { readonly kind: "ol"; readonly items: readonly (readonly InlineSegment[])[] }
  | { readonly kind: "blockquote"; readonly segments: readonly InlineSegment[] }
  | { readonly kind: "code"; readonly lang: string; readonly code: string };

const INLINE_TOKEN_RE =
  /(`[^`\n]+`|\*\*[^*\n]+\*\*|\[[^\]\n]+\]\((https?:\/\/[^\s)]+)\))/gu;

function isSafeHttpUrl(url: string): boolean {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" || parsed.protocol === "http:";
  } catch {
    return false;
  }
}

export function parseInlineMarkdown(raw: string): readonly InlineSegment[] {
  const out: InlineSegment[] = [];
  let cursor = 0;

  INLINE_TOKEN_RE.lastIndex = 0;
  let match: RegExpExecArray | null = INLINE_TOKEN_RE.exec(raw);
  while (match !== null) {
    if (match.index > cursor) {
      out.push({ kind: "text", value: raw.slice(cursor, match.index) });
    }
    const token = match[0];
    if (token.startsWith("`") && token.endsWith("`") && token.length >= 2) {
      out.push({ kind: "code", value: token.slice(1, -1) });
    } else if (token.startsWith("**") && token.endsWith("**") && token.length >= 4) {
      out.push({ kind: "bold", value: token.slice(2, -2) });
    } else if (token.startsWith("[")) {
      const splitIdx = token.indexOf("](");
      const label = splitIdx > 1 ? token.slice(1, splitIdx) : token;
      const href = match[2] ?? "";
      if (href.length > 0 && isSafeHttpUrl(href)) {
        out.push({ kind: "link", label, href });
      } else {
        out.push({ kind: "text", value: token });
      }
    } else {
      out.push({ kind: "text", value: token });
    }
    cursor = match.index + token.length;
    match = INLINE_TOKEN_RE.exec(raw);
  }

  if (cursor < raw.length) {
    out.push({ kind: "text", value: raw.slice(cursor) });
  }
  return out;
}

export function parseMarkdownBlocks(raw: string): readonly MarkdownBlock[] {
  const normalized = raw.replace(/\r\n/g, "\n").trim();
  if (normalized.length === 0) {
    return [];
  }

  const lines = normalized.split("\n");
  const blocks: MarkdownBlock[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i] ?? "";
    const trimmed = line.trim();

    if (trimmed.length === 0) {
      i += 1;
      continue;
    }

    // Fenced code block ```lang ... ```
    if (trimmed.startsWith("```")) {
      const lang = trimmed.slice(3).trim();
      const codeLines: string[] = [];
      i += 1;
      while (i < lines.length && !(lines[i] ?? "").trim().startsWith("```")) {
        codeLines.push(lines[i] ?? "");
        i += 1;
      }
      if (i < lines.length) {
        i += 1;
      }
      blocks.push({ kind: "code", lang, code: codeLines.join("\n") });
      continue;
    }

    // Heading (# / ## / ###)
    const headingMatch = /^(#{1,3})\s+(.+)$/u.exec(trimmed);
    if (headingMatch !== null) {
      const level = headingMatch[1]!.length <= 2 ? 2 : 3;
      blocks.push({
        kind: "heading",
        level,
        segments: parseInlineMarkdown(headingMatch[2]!.trim()),
      });
      i += 1;
      continue;
    }

    // Blockquote (> ...)
    if (trimmed.startsWith(">")) {
      const quoteLines: string[] = [];
      while (i < lines.length && (lines[i] ?? "").trim().startsWith(">")) {
        quoteLines.push((lines[i] ?? "").trim().replace(/^>\s?/u, ""));
        i += 1;
      }
      blocks.push({
        kind: "blockquote",
        segments: parseInlineMarkdown(quoteLines.join("\n")),
      });
      continue;
    }

    // Unordered list (- or * or •)
    if (/^[-*•]\s+/u.test(trimmed)) {
      const items: (readonly InlineSegment[])[] = [];
      while (i < lines.length && /^[-*•]\s+/u.test((lines[i] ?? "").trim())) {
        const itemText = (lines[i] ?? "").trim().replace(/^[-*•]\s+/u, "");
        items.push(parseInlineMarkdown(itemText));
        i += 1;
      }
      blocks.push({ kind: "ul", items });
      continue;
    }

    // Ordered list (1. ...)
    if (/^\d+[.)]\s+/u.test(trimmed)) {
      const items: (readonly InlineSegment[])[] = [];
      while (i < lines.length && /^\d+[.)]\s+/u.test((lines[i] ?? "").trim())) {
        const itemText = (lines[i] ?? "").trim().replace(/^\d+[.)]\s+/u, "");
        items.push(parseInlineMarkdown(itemText));
        i += 1;
      }
      blocks.push({ kind: "ol", items });
      continue;
    }

    // Paragraph (join consecutive plain lines until blank/structural line)
    const paraLines: string[] = [];
    while (i < lines.length) {
      const current = (lines[i] ?? "").trim();
      if (
        current.length === 0 ||
        current.startsWith("```") ||
        current.startsWith(">") ||
        /^#{1,3}\s+/u.test(current) ||
        /^[-*•]\s+/u.test(current) ||
        /^\d+[.)]\s+/u.test(current)
      ) {
        break;
      }
      paraLines.push(current);
      i += 1;
    }
    blocks.push({
      kind: "paragraph",
      segments: parseInlineMarkdown(paraLines.join("\n")),
    });
  }

  return blocks;
}
