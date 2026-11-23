import assert from "node:assert/strict";
import { test } from "node:test";

import { adminNavigation, studentNavigation, teacherNavigation } from "../src/navigation.ts";

test("student navigation covers every planned student section", () => {
  assert.deepEqual(
    studentNavigation.map((item) => item.id),
    ["chat", "html", "image", "music", "video", "agents", "inspiration", "projects", "courses", "assets", "reports"],
  );
});

test("teacher and administrator navigation expose their complete workbenches", () => {
  // 老师 9 项 = 原 8 项工具 + 账号设置（改密码 / 退出登录，2026-11-23 补）
  assert.equal(teacherNavigation.length, 9);
  assert.equal(adminNavigation.length, 8);
  assert.ok(teacherNavigation.some((item) => item.id === "review"));
  assert.ok(teacherNavigation.some((item) => item.id === "settings" && item.href === "/settings"));
  assert.ok(adminNavigation.some((item) => item.id === "providers"));
});

test("knowledge, skill and MCP management entries stay removed from navigation", () => {
  const removedIds = ["knowledge", "skills", "mcp"];
  for (const navigation of [studentNavigation, teacherNavigation, adminNavigation]) {
    for (const id of removedIds) {
      assert.ok(!navigation.some((item) => item.id === id), `unexpected navigation entry: ${id}`);
    }
    for (const href of ["/admin/knowledge", "/admin/skills", "/admin/mcp", "/teacher/knowledge"]) {
      assert.ok(!navigation.some((item) => item.href === href), `unexpected navigation href: ${href}`);
    }
  }
});
