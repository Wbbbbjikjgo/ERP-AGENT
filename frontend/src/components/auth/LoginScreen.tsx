"use client";

import { useState } from "react";
import { setToken } from "@/lib/auth";

const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000/api";

export default function LoginScreen({ onLogin }: { onLogin: () => void }) {
  const [tenantId, setTenantId] = useState("default");
  const [userId, setUserId] = useState("user-001");
  const [username, setUsername] = useState("用户");
  const [token, setTokenValue] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const devLogin = async () => {
    setLoading(true);
    setError("");
    try {
      const params = new URLSearchParams({
        tenant_id: tenantId,
        user_id: userId,
        username,
      });
      const res = await fetch(`${API_BASE}/auth/dev-token?${params}`, {
        method: "POST",
      });
      if (!res.ok) throw new Error(`开发登录失败: ${res.status}`);
      const data = await res.json();
      setToken(data.token);
      onLogin();
    } catch (e) {
      setError(e instanceof Error ? e.message : "登录失败");
    } finally {
      setLoading(false);
    }
  };

  const tokenLogin = () => {
    if (!token.trim()) {
      setError("请粘贴 JWT");
      return;
    }
    setToken(token.trim());
    onLogin();
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-100 px-4">
      <div className="w-full max-w-md rounded-2xl bg-white p-8 shadow-lg">
        <h1 className="text-xl font-semibold text-slate-900">智能采购助手登录</h1>
        <p className="mt-1 text-sm text-slate-500">
          生产环境请通过 SSO 登录；本地开发可用下方 dev-token。
        </p>

        <div className="mt-6 space-y-3">
          <label className="block text-sm text-slate-600">
            租户 ID
            <input
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-slate-900"
              value={tenantId}
              onChange={(e) => setTenantId(e.target.value)}
            />
          </label>
          <label className="block text-sm text-slate-600">
            用户 ID
            <input
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-slate-900"
              value={userId}
              onChange={(e) => setUserId(e.target.value)}
            />
          </label>
          <label className="block text-sm text-slate-600">
            用户名
            <input
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-slate-900"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
            />
          </label>
          <button
            onClick={devLogin}
            disabled={loading}
            className="w-full rounded-lg bg-blue-600 px-4 py-2 text-white hover:bg-blue-700 disabled:opacity-50"
          >
            {loading ? "登录中..." : "开发环境登录"}
          </button>
        </div>

        <div className="my-5 flex items-center gap-2 text-xs text-slate-400">
          <span className="h-px flex-1 bg-slate-200" />
          或粘贴 JWT
          <span className="h-px flex-1 bg-slate-200" />
        </div>

        <textarea
          className="h-20 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs text-slate-900"
          placeholder="eyJhbGciOiJIUzI1NiIs..."
          value={token}
          onChange={(e) => setTokenValue(e.target.value)}
        />
        <button
          onClick={tokenLogin}
          className="mt-3 w-full rounded-lg border border-slate-300 px-4 py-2 text-slate-700 hover:bg-slate-50"
        >
          使用 Token 登录
        </button>

        {error && <p className="mt-3 text-sm text-red-600">{error}</p>}
      </div>
    </div>
  );
}
