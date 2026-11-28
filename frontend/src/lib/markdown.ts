import { getToken } from "./auth";

// 表格分隔行：| --- | :---: | ---: |
const TABLE_DELIMITER =
  /^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$/;

function isTableRow(line: string): boolean {
  return line.includes("|") && line.trim() !== "";
}

/**
 * 修复模型常见的 Markdown 格式问题：
 * - `###一、` 缺少空格
 * - `---## 标题` 标题没有换行
 * - 标题后直接跟表格/有序列表
 * - 表格分隔行重复、表格行之间被插入空行
 */
export function normalizeMarkdown(text: string): string {
  let out = text.replace(/\r\n/g, "\n");

  // 行首标题补空格：###一、 -> ### 一、
  out = out.replace(/^(\s*)(#{1,6})([^\s#])/gm, "$1$2 $3");

  // 标题不在行首（例如 ---##一、）→ 前面补空行并补空格
  out = out.replace(/([^\n])(#{1,6})([^\s#])/g, "$1\n\n$2 $3");
  // 前面不能是 #，避免把行首 ### 拆成 # + ##
  out = out.replace(/([^\n#])(#{1,6}\s)/g, "$1\n\n$2");

  // 标题后紧跟表格或有序列表 → 补空行
  out = out.replace(/(#{1,6} [^\n|#]*?)(\|)/g, "$1\n\n$2");
  out = out.replace(/(#{1,6} [^\n]*?)(\d+\.\s)/g, "$1\n\n$2");

  // 压缩多余空行
  out = out.replace(/\n{3,}/g, "\n\n");

  const lines = out.split("\n");

  // 1) 去掉表格行之间的空行（模型经常在每行表格之间插入空行）
  const compact: string[] = [];
  for (let i = 0; i < lines.length; i++) {
    if (lines[i].trim() !== "") {
      compact.push(lines[i]);
      continue;
    }

    const prev = compact[compact.length - 1] || "";
    let j = i + 1;
    while (j < lines.length && lines[j].trim() === "") j++;
    const next = lines[j] || "";

    if (isTableRow(prev) && isTableRow(next)) {
      // 如果下一段是“新表头 + 分隔行”，保留空行，避免两张表被合并
      let k = j + 1;
      while (k < lines.length && lines[k].trim() === "") k++;
      const nextIsNewHeader =
        !TABLE_DELIMITER.test(next) &&
        isTableRow(next) &&
        TABLE_DELIMITER.test(lines[k] || "");
      if (!nextIsNewHeader) continue;
    }
    compact.push("");
  }

  // 2) 去掉重复的表格分隔行，并保证表格前有空行
  const result: string[] = [];
  for (let i = 0; i < compact.length; i++) {
    const line = compact[i];
    const prev = result[result.length - 1] || "";
    const next = compact[i + 1] || "";

    if (TABLE_DELIMITER.test(line) && TABLE_DELIMITER.test(prev)) {
      continue;
    }

    const isHeader =
      isTableRow(line) && !TABLE_DELIMITER.test(line) && TABLE_DELIMITER.test(next);
    if (isHeader && prev.trim() !== "" && !prev.includes("|")) {
      result.push("");
    }

    result.push(line);
  }

  return result.join("\n");
}

/**
 * 给下载链接追加当前 JWT，保证 <img> / <a> 能通过下载接口鉴权。
 */
export function withDownloadTokens(text: string): string {
  const token = getToken();
  if (!token) return text;

  const addToken = (url: string) => {
    if (url.includes("token=")) return url;
    return url + (url.includes("?") ? "&" : "?") + `token=${token}`;
  };

  return text
    .replace(
      /https?:\/\/(?:localhost|127\.0\.0\.1):8000\/api\/download\/[^\s)"'<>]+/g,
      addToken
    )
    .replace(/(^|[\s(])(\/api\/download\/[^\s)"'<>]+)/g, (_m, prefix, url) => {
      return `${prefix}${addToken(url)}`;
    });
}
