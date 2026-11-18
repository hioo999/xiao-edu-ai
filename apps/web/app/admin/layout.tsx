import type { ReactNode } from "react";

import { AdminThemeProvider } from "./components/admin-theme";
import "./admin-ui.css";

export default function AdminLayout({ children }: { children: ReactNode }) {
  return <AdminThemeProvider>{children}</AdminThemeProvider>;
}
