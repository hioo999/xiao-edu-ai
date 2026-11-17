import { redirect } from "next/navigation";

/** 已并入 /admin/showcase，保留此路径避免旧链接 404。 */
export default function LegacyRedirect() {
  redirect("/admin/showcase?tab=import");
}
