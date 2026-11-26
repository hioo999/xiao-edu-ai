import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

/** 插班生补建要有真实入口，不能只留后端接口让管理员去打 curl。 */
test("admin users page can create one transfer student", async () => {
  const page = await readFile(new URL("../app/admin/users/page.tsx", import.meta.url), "utf8");
  assert.match(page, /添加学生账号（插班生）/);
  assert.match(page, /onSubmit=\{createStudent\}/);
  assert.match(page, /createStudentAccount\(session\.accessToken, session\.organizationId/);
  assert.match(page, /await refresh\(\);/);

  const client = await readFile(new URL("../src/api-client.ts", import.meta.url), "utf8");
  assert.match(client, /export async function createStudentAccount/);
  assert.doesNotMatch(client, /createStudentAccount[^\n]*\/students\/batch/);
});
