import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

/** 添加作品已经并入作品库的「批量导入」标签页，落盘文件是面板而不是路由页。 */
const ASSETS_PANEL = "../app/admin/components/panels/assets-panel.tsx";
const SHOWCASE_PAGE = "../app/admin/showcase/page.tsx";

test("admin assets page offers a clickable next step to the work metadata editor after upload", async () => {
  const source = await readFile(new URL(ASSETS_PANEL, import.meta.url), "utf8");
  assert.match(source, /lastUploaded/);
  assert.match(source, /去编辑这件作品的资料/);
  assert.match(source, /\/admin\/showcase\?edit=\$\{encodeURIComponent\(lastUploaded\.assetId\)\}/);
  assert.match(source, /setLastUploaded\(firstUploaded\)/);
  assert.match(source, /admin-empty-action/);
});

test("admin assets upload keeps the success copy but reports upload failures explicitly", async () => {
  const source = await readFile(new URL(ASSETS_PANEL, import.meta.url), "utf8");
  // 默认不勾「直接上架」时作品进「待处理」，提示必须说清下一步去哪点发布。
  assert.match(source, /已进入作品库「待处理」/);
  assert.match(source, /uploadError/);
  assert.match(source, /role="alert"/);
  assert.match(source, /setUploadError\(error instanceof Error \? error\.message : "作品导入失败。"\)/);
});

test("showcase metadata editor reads ?edit= to open the just-uploaded work", async () => {
  const source = await readFile(new URL(SHOWCASE_PAGE, import.meta.url), "utf8");
  // 外壳常驻后同路径只改 query 不会重挂载，必须订阅 searchParams 而不是挂载时读一次。
  assert.match(source, /useQueryValue\("edit"\)/);
  assert.match(source, /nextWorks\.find\(\(work\) => work\.assetId === editAssetIdParam\)/);
  assert.match(source, /setEditing\(target\)/);
  // 编号找不到时不能静默失败，要回落成可读提示。
  assert.match(source, /未找到编号/);
});

test("showcase metadata editor saves from the drawer and reports save failures", async () => {
  const source = await readFile(new URL(SHOWCASE_PAGE, import.meta.url), "utf8");
  // 抽屉页脚的保存按钮靠 form 属性提交抽屉内的表单。
  assert.match(source, /form="work-edit-form"/);
  assert.match(source, /id="work-edit-form"/);
  assert.match(source, /saveError/);
  assert.match(source, /role="alert"/);
  assert.match(source, /作品资料已保存/);
  assert.match(source, /保存后学生端立即按新信息展示/);
});

test("add-work next step is an opt-in button, not a forced redirect", async () => {
  const source = await readFile(new URL(ASSETS_PANEL, import.meta.url), "utf8");
  assert.doesNotMatch(source, /router\.(push|replace)/);
  assert.doesNotMatch(source, /window\.location\.href/);
  // 站内跳转走 next/link，避免整页刷新把上传状态丢掉。
  assert.match(source, /<Link className="admin-primary-button" href=\{`\/admin\/showcase\?edit=/);
});
