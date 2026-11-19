"use client";

import { ReactNode } from "react";
import { usePathname } from "next/navigation";

import { AdminShell } from "./admin-shell";

/**
 * 后台外壳挂载点：放在 admin/layout.tsx，路由切换时侧栏与顶栏不重新挂载。
 * 之前每个页面各自包一层 <AdminShell>，点导航等于整页重建（含登录校验闪烁）。
 */
export function AdminChrome({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  if (pathname?.startsWith("/admin/sign-in")) return <>{children}</>;
  return <AdminShell>{children}</AdminShell>;
}
