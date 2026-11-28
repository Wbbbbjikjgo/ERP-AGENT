import { getToken } from "./auth";

/**
 * 修复模型常见的 Markdown 格式问题：
 * - `###一、` 缺少空格
 * - `---## 标题` 标题没有换行
 * - 标题后直接跟表格/有序列表
 */
export function normalizeMarkdown(text: string): string {
  let out = text.replace(/\r\n/g, "\n");

  // 行首标题补空格：###一、 -> ### 一、
  out = out.replace(/^(#{1,6})([^\s#])/gm, "$1 $2");

  // 标题不在行首（例如 ---##一、）→ 前面补空行并补空格
  out = out.replace(/([^\n])(#{1,6})([^\s#])/g, "$1\n\n$2 $3");
  out = out.replace(/([^\n])(#{1,6}\s)/g, "$1\n\n$2");

  // 标题后紧跟表格或有序列表 → 补空行
  out = out.replace(/(#{1,6} [^\n|#]*?)(\|)/g, "$1\n\n$2");
  out = out.replace(/(#{1,6} [^\n]*?)(\d+\.\s)/g, "$1\n\n$2");

  // 表格前没有空行
  out = out.replace(/([^\n])\n(\|)/g, "$1\n\n$2");

  // 压缩多余空行
  out = out.replace(/\n{3,}/g, "\n\n");
  return out;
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
