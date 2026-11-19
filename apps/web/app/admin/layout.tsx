import { Suspense, type ReactNode } from "react";

import { AdminChrome } from "./components/admin-chrome";
import { AdminThemeProvider } from "./components/admin-theme";
import "./admin-ui.css";

export default function AdminLayout({ children }: { children: ReactNode }) {
  return (
    <AdminThemeProvider>
      {/* 页面用 useSearchParams 订阅筛选参数，需要一个 Suspense 边界承接预渲染挂起。 */}
      <Suspense fallback={<main className="admin-session-check"><p>正在打开后台…</p></main>}>
        <AdminChrome>{children}</AdminChrome>
      </Suspense>
    </AdminThemeProvider>
  );
}
