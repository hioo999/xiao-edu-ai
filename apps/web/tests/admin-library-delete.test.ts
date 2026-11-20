import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

/**
 * 作品库必须能直接删作品。
 *
 * 海鸥的原话是「所有上架的产品在后台必须要列出来……也可以删除也可以编辑」。
 * 列作品的那一页（/admin/showcase）此前只有「编辑资料 / 下架」，删除藏在另一个
 * 「作品管理」页（/admin/assets）里 —— 从作品库进去根本找不到，等于没有。
 */

const library = await readFile(new URL("../app/admin/showcase/page.tsx", import.meta.url), "utf8");

test("the library page deletes works through the shared confirm dialog", async () => {
  // 删除必须走 deleteWork（软删进回收站），不能自己在页面上拼一个 DELETE
  assert.match(library, /import \{[^}]*\bdeleteWork\b[^}]*\} from "\.\.\/\.\.\/\.\.\/src\/api-client"/);
  assert.match(library, /await deleteWork\(session\.accessToken, work\.assetId, "管理员在作品库删除"\)/);
  // 二次确认：误点一下就删掉整件作品是不可接受的
  assert.match(library, /confirm\.ask\(\{/);
  assert.match(library, /confirmText: "移入回收站"/);
  // 删完列表立刻少一行，不用手动刷新
  assert.match(library, /setWorks\(\(items\) => items\.filter\(\(item\) => item\.assetId !== work\.assetId\)\)/);
  // 确认框节点必须挂进 JSX：只调 confirm.ask() 不渲染 confirm.node，
  // 点删除会「什么都不弹」，看着像按钮坏了（生产上真踩过一次）。
  assert.match(library, /\{confirm\.node\}/);
});

test("every row exposes both edit and delete", async () => {
  assert.match(library, />编辑资料<\/button>/);
  assert.match(library, /className="is-danger" onClick=\{\(\) => remove\(work\)\}>删除<\/button>/);
  // 下架与删除是两个动作：下架保留作品，删除进回收站，不能合并
  assert.match(library, />下架<\/button>/);
});
