export const TOKEN_KEY = "erp_agent_token";

export interface Identity {
  tenantId: string;
  userId: string;
  username: string;
}

/** 从 JWT payload 解析当前身份（仅用于展示，不用于鉴权）。 */
export function getIdentity(): Identity | null {
  const token = getToken();
  if (!token) return null;
  try {
    const payload = token.split(".")[1];
    const normalized = payload.replace(/-/g, "+").replace(/_/g, "/");
    const padded = normalized + "=".repeat((4 - (normalized.length % 4)) % 4);
    const bytes = Uint8Array.from(atob(padded), (c) => c.charCodeAt(0));
    const json = new TextDecoder().decode(bytes);
    const data = JSON.parse(json);
    return {
      tenantId: String(data.tenant_id || "default"),
      userId: String(data.sub || ""),
      username: String(data.username || "用户"),
    };
  } catch {
    return null;
  }
}

export function logout(): void {
  clearToken();
  if (typeof window !== "undefined") {
    window.location.reload();
  }
}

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
