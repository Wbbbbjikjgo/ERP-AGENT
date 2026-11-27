export const TOKEN_KEY = "erp_agent_token";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(TOKEN_KEY);
}

/**
 * 处理 SSO 回跳：/login?token=xxx 或 /?token=xxx
 * 取出 token 写入 localStorage，并从 URL 移除，避免 token 泄漏到日志。
 */
export function captureTokenFromUrl(): string | null {
  if (typeof window === "undefined") return null;
  const url = new URL(window.location.href);
  const token = url.searchParams.get("token");
  if (!token) return null;
  setToken(token);
  url.searchParams.delete("token");
  window.history.replaceState({}, "", url.toString());
  return token;
}
