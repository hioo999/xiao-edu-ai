import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

/**
 * 2026-11-30 补的三项：账号资料、意图路由、任务六态。
 *
 * 前两项是「后端有接口、前端没入口」的老毛病最容易复发的地方，
 * 第三项的风险是状态加了但页面还在按四态渲染 —— 学生那边会看到空白标签。
 */

const read = (path: string) => readFile(new URL(path, import.meta.url), "utf8");

test("settings page lets the user change nickname and pick a built-in avatar", async () => {
  const page = await read("../app/settings/page.tsx");
  const client = await read("../src/api-client.ts");

  assert.match(client, /export async function updateProfile/);
  assert.match(client, /"\/auth\/profile"/);
  assert.match(client, /export const AVATAR_KEYS = \["sprout"/);
  // 八个图案全部渲染成按钮，且能取消选择
  assert.match(page, /AVATAR_KEYS\.map\(\(key\)/);
  assert.match(page, /aria-pressed=\{avatar === key\}/);
  // 昵称与头像都要能保存，且保存后本地 user 同步更新
  assert.match(page, /await updateProfile\(session\.accessToken, displayName\.trim\(\), avatar\)/);
  assert.match(page, /setUser\(\(current\) => \(current \? \{ \.\.\.current, displayName: saved\.displayName, avatar: saved\.avatar \} : current\)\)/);
  // 顶栏身份块要显示图案或首字，不能只剩一个字母
  assert.match(page, /avatar \? <AvatarGlyph name=\{avatar\} \/>/);
});

test("dispatch accepts an empty agentId so the server can infer the capability", async () => {
  const client = await read("../src/api-client.ts");

  assert.match(client, /payload: \{ agentId\?: string; prompt: string \}/);
  assert.match(client, /agentId: payload\.agentId \?\? ""/);
  assert.match(client, /routedBy\?: "explicit" \| "inferred"/);
});

test("all six job states have a Chinese label and a filter option", async () => {
  const panel = await read("../app/admin/components/panels/jobs-panel.tsx");
  const client = await read("../src/api-client.ts");

  assert.match(client, /export type EnrichmentJobState = "queued" \| "retrying" \| "running" \| "succeeded" \| "failed" \| "cancelled"/);
  for (const label of ["排队中", "重试中", "生成中", "已完成", "失败", "已取消"]) {
    assert.match(panel, new RegExp(label));
  }
  for (const value of ["queued", "retrying", "running", "succeeded", "failed", "cancelled"]) {
    assert.match(panel, new RegExp(`value="${value}"`));
  }
  // 取消的任务也能重新排队 —— 账号恢复后要救得回来
  assert.match(panel, /row\.state === "failed" \|\| row\.state === "cancelled"/);
});
