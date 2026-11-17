import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

/** 后台样式已从 globals.css 拆到 admin-ui.css，由 app/admin/layout.tsx 引入。 */
const ADMIN_CSS = "../app/admin/admin-ui.css";
const SHELL = "../app/admin/components/admin-shell.tsx";

test("admin shell has accessible navigation and operational status", async () => {
  const source = await readFile(new URL(SHELL, import.meta.url), "utf8");
  const styles = await readFile(new URL(ADMIN_CSS, import.meta.url), "utf8");
  assert.match(source, /aria-label="后台主导航"/);
  assert.match(source, /role="status"/);
  assert.match(source, /aria-label=\{roleLabel\}/);
  // 窄屏下侧栏变抽屉，必须有可访问的展开按钮与 aria-expanded。
  assert.match(source, /aria-expanded=\{navOpen\}/);
  assert.match(styles, /--adm-bg/);
  assert.match(styles, /prefers-reduced-motion/);
  assert.match(styles, /\.admin-sidebar/);
});

test("admin navigation keeps all operational domains visible", async () => {
  const source = await readFile(new URL(SHELL, import.meta.url), "utf8");
  for (const label of ["概览", "用户与班级", "内容", "AI", "治理与系统", "AI 能力中心", "智能体"]) {
    assert.match(source, new RegExp(label));
  }
  // 十条导航项一个都不能丢，合并只发生在分组层面。
  for (const href of ["/admin/users", "/admin/classrooms", "/admin/showcase", "/admin/courses", "/admin/inspiration", "/admin/providers", "/admin/agents", "/admin/moderation", "/admin/settings"]) {
    assert.match(source, new RegExp(href.replaceAll("/", "\\/")));
  }
  assert.doesNotMatch(source, /admin-utility-links/);
  assert.doesNotMatch(source, /\/admin\/skills/);
  assert.doesNotMatch(source, /\/admin\/mcp/);
  assert.doesNotMatch(source, /\/admin\/knowledge/);
  // 旧路径必须映射到合并后的导航项，否则侧栏没有高亮。
  assert.match(source, /legacyAliases/);
  assert.match(source, /resolveActiveHref\(pathname\)/);
});

test("admin inner pages use a shared hierarchy", async () => {
  const layout = await readFile(new URL("../app/admin/components/admin-page-layout.tsx", import.meta.url), "utf8");
  const styles = await readFile(new URL(ADMIN_CSS, import.meta.url), "utf8");
  assert.match(layout, /admin-page-layout__header/);
  assert.match(layout, /admin-section__header/);
  assert.match(styles, /\.admin-page-layout__header/);
  assert.match(styles, /\.admin-section__toolbar/);
  assert.match(styles, /\.admin-log-table/);
  // 早期版本给表格加过 max-height:74px，翻页后只剩两三行可视；不能再回来。
  const tableBlock = styles.match(/\.admin-log-table \{[^}]*\}/)?.[0] ?? "";
  assert.doesNotMatch(tableBlock, /max-height/);
});

test("admin visual system isolates reused course content from student styling", async () => {
  const styles = await readFile(new URL(ADMIN_CSS, import.meta.url), "utf8");
  const layout = await readFile(new URL("../app/admin/layout.tsx", import.meta.url), "utf8");
  const courses = await readFile(new URL("../app/admin/courses/page.tsx", import.meta.url), "utf8");
  // 后台样式只在 /admin 段生效，不污染学生端。
  assert.match(layout, /import "\.\/admin-ui\.css"/);
  assert.match(styles, /\.admin-shell \.settings-form/);
  assert.match(styles, /\.admin-log-table/);
  assert.match(styles, /\.admin-drawer/);
  assert.match(courses, /<AdminShell active="\/admin\/courses">/);
});
