import type { ReactNode } from "react";

import { AdminChrome } from "./components/admin-chrome";
import { AdminThemeProvider } from "./components/admin-theme";
import "./admin-ui.css";

export default function AdminLayout({ children }: { children: ReactNode }) {
  return (
    <AdminThemeProvider>
      <AdminChrome>{children}</AdminChrome>
    </AdminThemeProvider>
  );
}
