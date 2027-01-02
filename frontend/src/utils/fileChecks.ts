export const MAX_UPLOAD_BYTES = 25 * 1024 * 1024;

const requirement = /提交|上传|交付|上交|格式|命名|文件名|仅限|限\s*\d|打包|压缩|包含|submit|upload|format/i;
const uncertain = /可选|选交|无需|不用|不必|不需|禁止|不得提交|不提交|不要|不接受|请勿|建议|参考|模板|如果|若|或|optional|\bor\b|do not/i;
const source = /^(py|ipynb|cpp|c|h|hpp|java|js|ts|go|rs|m|cs|r)$/;
const formats = /\b(pdf|zip|docx?|pptx?|xlsx?|ipynb|py|cpp|pkt)\b/gi;

export function fileHints(files: readonly File[], original: string, zipTypes: readonly string[] | null) {
  const hints = new Set<string>();
  const names = files.map((file) => file.name);
  for (const file of files) {
    if (file.size > MAX_UPLOAD_BYTES) hints.add(file.name + " 超过 25 MiB，请在 Canvas 原站提交");
    if (!file.size) hints.add(`${file.name} 是空文件`);
  }
  for (const line of original.split(/[。；！？\n]|[.!?;]\s+/)) {
    const sentence = line.split(/[，,]/).filter(part => !/可选|选交|optional/i.test(part)).join("，");
    if (!requirement.test(sentence) || uncertain.test(sentence)) continue;
    const packed = /打包|压缩成|压缩为|(?:zip|压缩包).*?(?:包含|含有|内|包括)/i.test(sentence);
    for (const format of sentence.match(formats) ?? []) {
      const ext = format.toLowerCase();
      if (packed && ext !== "zip") {
        if (zipTypes && !zipTypes.includes(ext)) hints.add(`ZIP 内未找到 ${ext.toUpperCase()} 文件`);
      } else if (!names.some((name) => name.toLowerCase().endsWith(`.${ext}`))) {
        hints.add(`未选择 ${ext.toUpperCase()} 文件`);
      }
    }
    if (/源代码|源码|源程序/.test(sentence)) {
      const included = names.some(name => source.test(name.toLowerCase().split(".").pop() ?? ""));
      if (!included && !names.some(name => /\.zip$/i.test(name))) hints.add("未识别到源码文件或 ZIP");
      if ((packed || !included) && zipTypes && !zipTypes.some(ext => source.test(ext))) {
        hints.add("ZIP 内未识别到常见源码文件");
      }
    }
    const rule = sentence.split(/[，,]/).find((part) => /文件名|命名/.test(part));
    if (!rule) continue;
    const suffix = rule.match(/\.(pdf|zip|docx?|pptx?|xlsx?)\b/i)?.[0]?.toLowerCase();
    for (const name of names) {
      if (suffix && !name.toLowerCase().endsWith(suffix)) continue;
      if (!matchesName(name.replace(/\.[^.]+$/, ""), rule)) hints.add(`${name} 请核对「${rule.trim()}」`);
    }
  }
  return [...hints];
}

function matchesName(stem: string, rule: string) {
  const pair = rule.match(/(学号|姓名)\s*([-_+])\s*(学号|姓名)/);
  if (pair) {
    const separator = pair[2] === "+" ? "[-_+ ]?" : pair[2];
    const pattern = pair[1] === "学号" ? `^\\d+${separator}\\p{L}` : `^\\p{L}+${separator}\\d+`;
    return new RegExp(pattern, "u").test(stem);
  }
  return (!rule.includes("学号") || /\d/.test(stem)) && (!rule.includes("姓名") || /\p{L}/u.test(stem));
}

export function pageLimit(original: string) {
  const match = original.match(/(?:不超过|不得超过|最多|至多|上限|限)\s*(?:为|[:：])?\s*([1-9]\d*|[一二三四五六七八九十])\s*页/);
  if (!match?.[1]) return null;
  return Number(match[1]) || "零一二三四五六七八九十".indexOf(match[1]);
}
