import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

test("api client exposes the work trash, restore and purge endpoints", async () => {
  const source = await readFile(new URL("../src/api-client.ts", import.meta.url), "utf8");

  assert.match(source, /listTrashedWorks/);
  assert.match(source, /restoreWork/);
  assert.match(source, /purgeWork/);
  // 回收站支持 limit/offset 后路径带上了查询串，不再是一个裸字面量。
  assert.match(source, /\/works\/trash\?\$\{query\.toString\(\)\}/);
  assert.match(source, /\/restore`/);
  assert.match(source, /\/purge`/);
  assert.match(source, /deletedAt\?: string/);
  assert.match(source, /deletedBy\?: string/);
  assert.match(source, /deletedReason\?: string/);
  assert.match(source, /deleteWork\(accessToken: string, assetId: string, reason = ""\)/);
});

test("admin assets page offers a trash view with restore and irreversible purge", async () => {
  const source = await readFile(new URL("../app/admin/components/panels/work-trash-panel.tsx", import.meta.url), "utf8");

  assert.match(source, /回收站/);
  assert.match(source, /listTrashedWorks/);
  assert.match(source, /restoreWork/);
  assert.match(source, /purgeWork/);
  assert.match(source, /30 天内都能恢复/);
  assert.doesNotMatch(source, /此操作不能撤销/);
  // Retained days are computed from the server timestamp, capped by retentionDays.
  assert.match(source, /retainedDays/);
  assert.match(source, /已保留 \$\{retainedDays\(work\)\}\/\$\{retentionDays\} 天/);
  // The purge confirmation must state that the removal cannot be undone.
  assert.match(source, /永久删除/);
  assert.match(source, /无法找回/);
  // 不用原生 confirm：走统一的 ConfirmDialog，且标记为破坏性操作。
  assert.match(source, /useConfirm/);
  assert.match(source, /destructive: true/);
});

test("works carry an explicit origin and the showcase labels by origin first", async () => {
  const client = await readFile(new URL("../src/api-client.ts", import.meta.url), "utf8");
  const showcase = await readFile(new URL("../app/showcase/page.tsx", import.meta.url), "utf8");

  // The API contract: provenance travels with every work payload.
  assert.match(client, /origin\?: WorkOrigin/);
  assert.match(client, /originRef\?: string/);
  assert.match(client, /export type WorkOrigin = "student" \| "teacher_upload" \| "platform"/);
  // Both listing endpoints accept the origin filter.
  assert.match(client, /filters\.origin/);
  assert.match(client, /query\.set\("origin", filters\.origin\)/);
  assert.match(client, /origin \? \{ origin \} : \{\}/);

  // The showcase must resolve the label from origin before consulting
  // featured / isExample, otherwise a teacher upload reads「同学作品」.
  assert.match(showcase, /teacher_upload/);
  assert.match(showcase, /教师上传/);
  assert.match(showcase, /平台示例/);
  assert.match(showcase, /workOriginLabel\(work\)/);
  assert.match(showcase, /const origin = work\.origin \?\? "student"/);
  const originBranch = showcase.indexOf('if (origin === "teacher_upload")');
  const featuredBranch = showcase.indexOf("if (work.featured)");
  assert.ok(originBranch > 0 && featuredBranch > originBranch, "origin must be judged before featured");

  // The admin work library shows a readable source label plus the owner, and
  // can filter the external uploads out of the mixed list.
  const adminAssets = await readFile(new URL("../app/admin/components/panels/assets-panel.tsx", import.meta.url), "utf8");
  assert.match(adminAssets, /来源筛选/);
  assert.match(adminAssets, /教师上传/);
  assert.match(adminAssets, /workOriginLabel\(work\)/);
  assert.match(adminAssets, /originFilter/);
});

test("the work library links the trash panel as its own tab", async () => {
  const showcase = await readFile(new URL("../app/admin/showcase/page.tsx", import.meta.url), "utf8");

  // 回收站原先只藏在「批量导入」页底部，作品库列表页没有入口，删完就找不回来。
  assert.match(showcase, /import \{ WorkTrashPanel \}/);
  assert.match(showcase, /\{ value: "trash", label: "回收站" \}/);
  assert.match(showcase, /tab === "trash"/);
});
