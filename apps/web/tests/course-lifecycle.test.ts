import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

async function teacherPage(): Promise<string> {
  return await readFile(new URL("../app/teacher/courses/[id]/page.tsx", import.meta.url), "utf8");
}

async function studentPage(): Promise<string> {
  return await readFile(new URL("../app/courses/page.tsx", import.meta.url), "utf8");
}

async function apiClient(): Promise<string> {
  return await readFile(new URL("../src/api-client.ts", import.meta.url), "utf8");
}

test("api client exposes course versions, restore and archive endpoints", async () => {
  const source = await apiClient();
  assert.match(source, /export async function listCourseVersions/);
  assert.match(source, /export async function restoreCourseVersion/);
  assert.match(source, /export async function archiveCourse/);
  assert.match(source, /export async function unarchiveCourse/);
  assert.match(source, /\/versions`/);
  assert.match(source, /\/versions\/\$\{encodeURIComponent\(versionId\)\}\/restore/);
  assert.match(source, /\/archive`/);
  assert.match(source, /\/unarchive`/);
  assert.match(source, /archived\?: boolean/);
  assert.match(source, /assetId\?: string/);
});

test("teacher course editor shows version history and restores a version", async () => {
  const source = await teacherPage();
  assert.match(source, /listCourseVersions/);
  assert.match(source, /restoreCourseVersion/);
  assert.match(source, /版本历史/);
  assert.match(source, /恢复到编辑区/);
  assert.match(source, /恢复后需重新发布才会对学生生效/);
});

test("teacher course editor warns that publishing freezes a version", async () => {
  const source = await teacherPage();
  assert.match(source, /发布后当前内容会冻结为一个版本/);
  assert.match(source, /需要再次发布才生效/);
});

test("teacher course editor can archive and unarchive a course", async () => {
  const source = await teacherPage();
  assert.match(source, /archiveCourse/);
  assert.match(source, /unarchiveCourse/);
  assert.match(source, /结束课程并归档/);
  assert.match(source, /取消归档/);
  assert.match(source, /已结课/);
});

test("teacher can reject homework for rework and open the attached work", async () => {
  const source = await teacherPage();
  assert.match(source, /退回重做/);
  assert.match(source, /"rejected"/);
  assert.match(source, /submission\.assetId/);
  assert.match(source, /查看作品/);
});

test("teacher is warned when the attached work changed after submission", async () => {
  const source = await teacherPage();
  assert.match(source, /assetOutdated/);
  assert.match(source, /该作品提交后已更新/);
  const client = await apiClient();
  assert.match(client, /assetVersion\?: string/);
  assert.match(client, /assetOutdated\?: boolean/);
});

test("student courses page honours archived courses and linked works", async () => {
  const source = await studentPage();
  assert.match(source, /已结课/);
  assert.match(source, /作业提交已关闭/);
  assert.match(source, /listMyWorks/);
  assert.match(source, /assetDrafts/);
  assert.match(source, /不关联作品（纯文本作业）/);
  assert.match(source, /submitHomework\(session\.accessToken, course\.courseId, homeworkDraft\.trim\(\), assetDrafts\[course\.courseId\] \|\| undefined\)/);
});
