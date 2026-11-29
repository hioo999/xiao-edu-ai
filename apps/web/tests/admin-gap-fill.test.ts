import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

/**
 * 2026-11-30 后台盘点补齐的五项，逐项锁住前端入口。
 *
 * 这一组断言不看样式，只回答一个问题：管理员在界面上够不够得到这个功能。
 * 之前灵感卡「只能发布、不能管理」就是典型的接口齐全但入口缺失。
 */

const read = (path: string) => readFile(new URL(path, import.meta.url), "utf8");

test("inspiration admin lists existing cases and can edit or delete them", async () => {
  const page = await read("../app/admin/inspiration/page.tsx");
  const client = await read("../src/api-client.ts");

  assert.match(client, /listManageableInspirationCases/);
  assert.match(client, /updateInspirationCase/);
  assert.match(client, /deleteInspirationCase/);
  // 列表 + 发布两个 tab，列表里能编辑、能删除。
  assert.match(page, /label: "灵感卡列表", count: cases.length/);
  assert.match(page, />编辑<\/button>/);
  assert.match(page, />删除<\/button>/);
  assert.match(page, /保存修改/);
  // 编辑抽屉必须回填真实内容，而不是空表单。
  assert.match(page, /function openEditor\(item: InspirationCase\)/);
});

test("dashboard surfaces pending work with jump links", async () => {
  const page = await read("../app/admin/page.tsx");

  assert.match(page, /title="需要处理"/);
  assert.match(page, /listCourseReviewQueue/);
  assert.match(page, /listMediaOperations\(session\.accessToken, \{ state: "failed" \}\)/);
  assert.match(page, /listExpiringStaff/);
  // 四个待办各自带一条跳转，而不是只显示数字。
  assert.match(page, /href="\/admin\/showcase\?state=pending"/);
  assert.match(page, /href="\/admin\/courses\?tab=review"/);
  assert.match(page, /href="\/admin\/providers\?tab=jobs"/);
});

test("account batches leave a durable dispatch record", async () => {
  const page = await read("../app/admin/components/panels/organizations-panel.tsx");
  const client = await read("../src/api-client.ts");

  assert.match(client, /listProvisionBatches/);
  assert.match(client, /export interface ProvisionBatch/);
  assert.match(page, /title="分发记录"/);
  // 请求数 / 成功数 / 跳过数三者分开显示，不能只报一个总数。
  assert.match(page, /请求 \/ 成功 \/ 跳过/);
  assert.match(page, /重名冲突，生成器自动跳过/);
  assert.match(page, /refreshBatches/);
});

test("course materials can be replaced without losing the lesson binding", async () => {
  const page = await read("../app/admin/courses/page.tsx");
  const client = await read("../src/api-client.ts");

  assert.match(client, /replaceCourseMaterial\(accessToken: string, materialId: string, file: File\)/);
  assert.match(page, /pickReplacement\(row\)/);
  // 选完文件立即上传，不需要先删再传。
  assert.match(page, /submitReplacement/);
  assert.match(page, /课时绑定保持不变/);
});

test("teachers can be created in bulk with downloadable credentials", async () => {
  const page = await read("../app/admin/users/page.tsx");
  const client = await read("../src/api-client.ts");

  assert.match(client, /createStaffBatch/);
  assert.match(page, /批量创建老师/);
  assert.match(page, /downloadStaffCredentials/);
});
