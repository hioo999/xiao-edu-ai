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

test("e2e assertions follow the merged admin routes and headings", async () => {
  const source = await readFile(new URL("../e2e/admin-teacher-flows.spec.ts", import.meta.url), "utf8");
  assert.doesNotMatch(source, /\/admin\/operations/);
  assert.match(source, /\/admin\/providers\?tab=runtime/);
  assert.doesNotMatch(source, /heading", \{ name: "账号目录", level: 1 \}/);
  assert.match(source, /heading", \{ name: "账号管理", level: 1 \}/);
  assert.match(source, /heading", \{ name: "内容安全" \}/);
  assert.match(source, /name: "保存资料"/);
});

test("classroom schedule weekdays match backend 0-based weekday()", async () => {
  const page = await readFile(new URL("../app/admin/classrooms/page.tsx", import.meta.url), "utf8");
  assert.match(page, /0=周一/);
  assert.match(page, /useState<number\[\]>\(\[0, 1, 2, 3, 4\]\)/);
  assert.match(page, /schedule\?\.weekdays \?\? \[0, 1, 2, 3, 4\]/);
  assert.match(page, /checked=\{weekdays\.includes\(index\)\}/);
});

test("moderation surfaces service errors instead of faking a policy hit", async () => {
  const page = await readFile(new URL("../app/admin/moderation/page.tsx", import.meta.url), "utf8");
  assert.match(page, /检测失败：/);
  assert.doesNotMatch(page, /catch \{\s*setTestResult\("已拦截：内容命中安全策略。"\)/);
});

test("admin theme starts light and switches via an explicit control", async () => {
  const theme = await readFile(new URL("../app/admin/components/admin-theme.tsx", import.meta.url), "utf8");
  const shell = await readFile(new URL(SHELL, import.meta.url), "utf8");
  const styles = await readFile(new URL(ADMIN_CSS, import.meta.url), "utf8");
  const layout = await readFile(new URL("../app/admin/layout.tsx", import.meta.url), "utf8");

  assert.match(theme, /let currentTheme: AdminTheme = "light"/);
  assert.match(theme, /localStorage\.getItem\(STORAGE_KEY\)/);
  assert.match(theme, /dataset\.adminTheme = theme/);
  assert.match(layout, /<AdminThemeProvider>/);
  assert.match(shell, /className="admin-theme-toggle"/);
  assert.match(shell, /切换到明亮模式/);
  // 暗色不再跟随系统，必须由顶栏开关写入的 data 属性触发。
  assert.doesNotMatch(styles, /@media \(prefers-color-scheme: dark\)/);
  assert.match(styles, /:root\[data-admin-theme="dark"\]/);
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
