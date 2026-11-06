import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

test("admin assets page offers a clickable next step to the work metadata editor after upload", async () => {
  const source = await readFile(new URL("../app/admin/assets/page.tsx", import.meta.url), "utf8");
  assert.match(source, /lastUploaded/);
  assert.match(source, /去编辑这件作品的资料/);
  assert.match(source, /\/admin\/showcase\?edit=\$\{encodeURIComponent\(lastUploaded\.assetId\)\}/);
  assert.match(source, /setLastUploaded\(firstUploaded\)/);
  assert.match(source, /admin-empty-action/);
});

test("admin assets upload keeps the success copy but reports upload failures explicitly", async () => {
  const source = await readFile(new URL("../app/admin/assets/page.tsx", import.meta.url), "utf8");
  assert.match(source, /保存后可在作品管理中编辑和发布/);
  assert.match(source, /uploadError/);
  assert.match(source, /role="alert"/);
  assert.match(source, /setUploadError\(error instanceof Error \? error\.message : "作品导入失败。"\)/);
});

test("showcase metadata editor reads ?edit= to open the just-uploaded work", async () => {
  const source = await readFile(new URL("../app/admin/showcase/page.tsx", import.meta.url), "utf8");
  assert.match(source, /new URLSearchParams\(window\.location\.search\)\.get\("edit"\)/);
  assert.match(source, /nextWorks\.find\(\(work\) => work\.assetId === editAssetId\)/);
  assert.match(source, /setEditing\(target\)/);
  assert.match(source, /已打开「/);
});

test("showcase metadata editor links back to the add-work page and shows save failures", async () => {
  const source = await readFile(new URL("../app/admin/showcase/page.tsx", import.meta.url), "utf8");
  assert.match(source, /返回添加作品/);
  assert.match(source, /href="\/admin\/assets"/);
  assert.match(source, /saveError/);
  assert.match(source, /role="alert"/);
  assert.match(source, /作品资料已保存，学生端会立即按新信息展示/);
});

test("add-work next step is an opt-in button, not a forced redirect", async () => {
  const source = await readFile(new URL("../app/admin/assets/page.tsx", import.meta.url), "utf8");
  assert.doesNotMatch(source, /router\.(push|replace)/);
  assert.doesNotMatch(source, /window\.location\.href/);
  assert.match(source, /<a className="admin-primary-button" href=/);
});
