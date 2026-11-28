"use client";

import { useEffect, useState } from "react";
import { LogOut, UserRound } from "lucide-react";
import { getIdentity, logout, type Identity } from "@/lib/auth";

export default function UserMenu() {
  const [identity, setIdentity] = useState<Identity | null>(null);

  useEffect(() => {
    setIdentity(getIdentity());
  }, []);

  if (!identity) return null;

  return (
    <div className="flex items-center gap-2 rounded-lg border border-gray-200 bg-white px-2.5 py-1.5">
      <UserRound size={14} className="text-blue-600" />
      <div className="leading-tight">
        <div className="text-xs font-medium text-gray-700">{identity.username}</div>
        <div className="text-[10px] text-gray-400">{identity.tenantId}</div>
      </div>
      <button
        onClick={logout}
        title="切换用户/退出登录"
        className="ml-1 flex items-center gap-1 rounded-md px-1.5 py-1 text-[11px] text-gray-500 hover:bg-gray-100 hover:text-gray-700"
      >
        <LogOut size={12} />
        切换
      </button>
    </div>
  );
}
