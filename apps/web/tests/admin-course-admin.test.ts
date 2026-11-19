import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

/**
 * 课件页原先只有「上传 + 下载 + 删除」，课程只能靠别处创建、审核队列后台零入口。
 * 这一组锁住三件事：课程能建能管、待审有队列、下载带令牌。
 */
const COURSES_PAGE = "../app/admin/courses/page.tsx";
const API_CLIENT = "../src/api-client.ts";

test("courses page can create and manage courses without leaving the admin", async () => {
  const source = await readFile(new URL(COURSES_PAGE, import.meta.url), "utf8");
  assert.match(source, /新建课程/);
  assert.match(source, /saveCourse/);
  assert.match(source, /submitCourseReview/);
  assert.match(source, /publishCourse/);
  assert.match(source, /unpublishCourse/);
  assert.match(source, /archiveCourse/);
  assert.match(source, /deleteCourse/);
  assert.match(source, /restoreCourseVersion/);
  // 新课要自己生成唯一编号，否则服务端会把两门课当成同一门。
  assert.match(source, /function newCourseId/);
});

test("course review queue is reachable and rejection requires a note", async () => {
  const source = await readFile(new URL(COURSES_PAGE, import.meta.url), "utf8");
  assert.match(source, /listCourseReviewQueue/);
  assert.match(source, /reviewCourse/);
  assert.match(source, /待审核/);
  assert.match(source, /驳回必须写明理由/);
  assert.match(source, /approve\(course\)|void approve\(/);
});

test("material and course downloads send the bearer token instead of a bare link", async () => {
  const page = await readFile(new URL(COURSES_PAGE, import.meta.url), "utf8");
  // 后端只认 Authorization 头，<a href> 拿不到令牌，必然 401。
  assert.doesNotMatch(page, /<a href=\{courseMaterialDownloadUrl/);
  assert.match(page, /downloadCourseMaterial/);

  const client = await readFile(new URL(API_CLIENT, import.meta.url), "utf8");
  assert.match(client, /export async function downloadCourseMaterial/);
  assert.match(client, /export async function downloadCourseExport/);
  assert.match(client, /headers: \{ Authorization: `Bearer \$\{accessToken\}` \} \}\);\n  if \(!response\.ok\) throw new Error\(response\.status === 401/);
});

test("course editor keeps non-text blocks and existing lessons when saving", async () => {
  const source = await readFile(new URL(COURSES_PAGE, import.meta.url), "utf8");
  // 逐行正文只覆盖文字块；图片/视频/交互块与已有课时必须原样带回，
  // 否则一次编辑会把内容清空，或撞上「课时下有课件」的拒绝。
  assert.match(source, /editing\.blocks\.filter\(\(block\) => block\.kind !== "text"\)/);
  assert.match(source, /lessons: editing\.lessons/);
});
