import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

/**
 * 作品下架（驳回）理由的全链路守门。
 *
 * 背景：后端一直把 ``review_note`` 写进库，但作品载荷不带这个字段，管理端下架
 * 也没有填理由的入口，学生端只看到「已退回」—— 三方各说各话。这组断言把
 * 「理由能填、能传、能显示」三件事钉住，谁改回去谁报错。
 */

const apiClient = await readFile(new URL("../src/api-client.ts", import.meta.url), "utf8");
const showcaseAdmin = await readFile(new URL("../app/admin/showcase/page.tsx", import.meta.url), "utf8");
const assetsPanel = await readFile(new URL("../app/admin/components/panels/assets-panel.tsx", import.meta.url), "utf8");
const studentProjects = await readFile(new URL("../app/projects/page.tsx", import.meta.url), "utf8");
const teacherReview = await readFile(new URL("../app/teacher/review/page.tsx", import.meta.url), "utf8");

test("CreativeWork carries the review note", async () => {
  assert.match(apiClient, /reviewState: string; workState: string;[\s\S]{0,200}reviewNote\?: string/);
});

test("review helpers forward the note to the API", async () => {
  assert.match(apiClient, /reviewWork\([^)]*reviewNote = ""[^)]*\)/);
  assert.match(apiClient, /batchReviewWorks\([^)]*reviewNote = ""[^)]*\)/);
  // 两个封装都要真的把字段塞进请求体，只加形参不传等于没加。
  assert.match(apiClient, /\/review`, accessToken, \{ state, featured, reviewNote \}/);
  assert.match(apiClient, /"\/works\/review\/batch", accessToken, \{ assetIds, state, featured, reviewNote \}/);
});

test("admin showcase requires a reason before taking a work down", async () => {
  assert.match(showcaseAdmin, /下架原因（必填）/);
  assert.match(showcaseAdmin, /disabled=\{!rejectNote\.trim\(\)\}/);
  assert.match(showcaseAdmin, /下架必须写明原因/);
  // 单件与批量都必须走同一个带理由的入口，不能留一条「一键下架」的旁路。
  assert.match(showcaseAdmin, /onClick=\{\(\) => openReject\(\[work\.assetId\]\)\}/);
  assert.match(showcaseAdmin, /onClick=\{\(\) => openReject\(selected\)\}/);
});

test("rejected works surface the reason in both consoles", async () => {
  assert.match(showcaseAdmin, /下架原因：\{work\.reviewNote\}/);
  assert.match(assetsPanel, /下架原因：\{work\.reviewNote\}/);
});

test("student and teacher sides show the note the reviewer wrote", async () => {
  assert.match(studentProjects, /老师退回意见：\{work\.reviewNote\}/);
  assert.match(teacherReview, /退回作品前请先写清修改意见/);
  assert.match(teacherReview, /disabled=\{!rejectNote\.trim\(\)\}/);
});
