import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";

import { currentUser } from "../src/api-client.ts";

function stubFetch(handler: (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>) {
  const original = globalThis.fetch;
  globalThis.fetch = handler as typeof fetch;
  return () => { globalThis.fetch = original; };
}

test("GET /auth/me carries the login name so the settings page can show whose account it is", async () => {
  const calls: string[] = [];
  const restore = stubFetch(async (input) => {
    calls.push(String(input));
    return new Response(JSON.stringify({ userId: "student-001", username: "student-005", organizationId: "org-001", role: "student", classId: "class-3-2" }), { status: 200 });
  });
  try {
    const me = await currentUser("token");
    assert.equal(me.username, "student-005");
    assert.equal(me.classId, "class-3-2");
    assert.match(calls[0], /\/auth\/me$/);
  } finally { restore(); }
});

test("settings page wires self-service password change, logout and the role-aware login target", async () => {
  const page = await readFile(new URL("../app/settings/page.tsx", import.meta.url), "utf8");
  assert.match(page, /changePassword\(session\.accessToken, currentPassword, nextPassword\)/);
  assert.match(page, /signOut\(session\?\.accessToken\)/);
  assert.match(page, /clearSession\(\)/);
  // 改密成功后服务端吊销全部会话，必须回登录页；管理员回后台登录，其他人回 /login
  assert.match(page, /router\.replace\(session \? loginPathFor\(session\.role\) : "\/login"\)/);
  assert.match(page, /return role === "platform_admin" \|\| role === "organization_admin" \? "\/admin\/sign-in" : "\/login"/);
  // 前端先拦一遍：至少 8 位、两次一致、新旧不能相同
  assert.match(page, /新密码至少 8 位/);
  assert.match(page, /两次输入的新密码不一样/);
  assert.match(page, /新密码不能和当前密码一样/);
  // 教室共用设备：退出入口和说明必须在
  assert.match(page, /退出登录/);
  assert.match(page, /共用/);
  // 学生端顶栏 / 未登录态各有一条路
  assert.match(page, /StudentTopBar/);
  assert.match(page, /还没有登录/);
});

test("settings page keeps accessibility wiring for the password fields", async () => {
  const page = await readFile(new URL("../app/settings/page.tsx", import.meta.url), "utf8");
  // 每个输入框都有 label 关联与错误播报
  for (const id of ["current-password", "next-password", "confirm-password"]) {
    assert.match(page, new RegExp(`htmlFor="${id}"`), `missing label for ${id}`);
    assert.match(page, new RegExp(`id="${id}"`), `missing input id ${id}`);
  }
  assert.match(page, /aria-invalid/);
  assert.match(page, /aria-describedby/);
  assert.match(page, /role="alert"/);
});

test("both student and teacher shells can reach the settings page", async () => {
  // 学生走顶栏导航项（不做成独立胶囊：390 宽会把顶栏挤成三行）
  const topbar = await readFile(new URL("../app/components/student-topbar.tsx", import.meta.url), "utf8");
  assert.match(topbar, /href: "\/settings", label: "设置"/);
  const navigation = await readFile(new URL("../src/navigation.ts", import.meta.url), "utf8");
  assert.match(navigation, /href: "\/settings"/);
});
