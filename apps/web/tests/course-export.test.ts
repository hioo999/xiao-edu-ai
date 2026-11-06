import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

test("course api client exposes html and zip export helpers", async () => {
  const source = await readFile(new URL("../src/teacher-courses.ts", import.meta.url), "utf8");
  assert.match(source, /exportCourseHtml/);
  assert.match(source, /exportCoursePackage/);
  assert.match(source, /export\.html/);
  assert.match(source, /export\.zip/);
  assert.match(source, /Authorization: `Bearer \$\{accessToken\}`/);
  assert.match(source, /response\.blob\(\)/);
});

test("course editor page offers downloadable package, printable html and print view", async () => {
  const page = await readFile(new URL("../app/teacher/courses/[id]/page.tsx", import.meta.url), "utf8");
  assert.match(page, /下载课件包 ZIP/);
  assert.match(page, /导出打印版 HTML/);
  assert.match(page, /打印 \/ 存为 PDF/);
  assert.match(page, /学生版（不含逐字稿）/);
  assert.match(page, /教师版（含逐字稿）/);
  assert.match(page, /exportCoursePackage/);
  assert.match(page, /exportCourseHtml/);
  assert.match(page, /URL\.createObjectURL/);
  assert.match(page, /revokeObjectURL/);
  assert.match(page, /window\.open\(url, "_blank"\)/);
});

test("course export styles exist for the editor export card", async () => {
  const css = await readFile(new URL("../app/globals.css", import.meta.url), "utf8");
  assert.match(css, /\.course-export-card/);
  assert.match(css, /\.course-export-actions/);
});
