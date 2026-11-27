"use client";

import { useEffect, useState } from "react";
import { captureTokenFromUrl, getToken } from "@/lib/auth";
import LoginScreen from "./LoginScreen";

export default function AuthGate({ children }: { children: React.ReactNode }) {
  const [authenticated, setAuthenticated] = useState<boolean | null>(null);

  useEffect(() => {
    // 支持 SSO 回跳：?token=xxx
    captureTokenFromUrl();
    setAuthenticated(Boolean(getToken()));
  }, []);

  if (authenticated === null) {
    return (
      <div className="flex h-screen items-center justify-center text-sm text-slate-500">
        正在校验登录状态...
      </div>
    );
  }

  if (!authenticated) {
    return <LoginScreen onLogin={() => setAuthenticated(true)} />;
  }

  return <>{children}</>;
}
