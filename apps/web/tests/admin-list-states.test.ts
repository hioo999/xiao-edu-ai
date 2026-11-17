import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

/**
 * 列表三态（loading / empty / error+retry）现在统一由 DataTable 的
 * loading / loadingText / empty 与页面里的错误条承担，所以断言落在
 * 页面或面板文件的实际调用点上。
 */
const SHOWCASE_PAGE = "../app/admin/showcase/page.tsx";
const AGENTS_PAGE = "../app/admin/agents/page.tsx";
const AUDIT_PANEL = "../app/admin/components/panels/audit-panel.tsx";
const PROVIDERS_PAGE = "../app/admin/providers/page.tsx";

test("showcase work list covers loading, empty and error+retry states", async () => {
  const source = await readFile(new URL(SHOWCASE_PAGE, import.meta.url), "utf8");
  assert.match(source, /worksLoading/);
  assert.match(source, /正在读取作品列表…/);
  assert.match(source, /worksError/);
  assert.match(source, /读取失败：\{worksError\}/);
  assert.match(source, /还没有作品/);
  assert.match(source, /批量导入/);
  assert.match(source, /重试/);
  assert.match(source, /onClick=\{\(\) => void loadWorks\(\)\}/);
});

test("agents list covers loading, empty and error+retry states", async () => {
  const source = await readFile(new URL(AGENTS_PAGE, import.meta.url), "utf8");
  assert.match(source, /loading=\{loading\}/);
  assert.match(source, /正在读取智能体…/);
  assert.match(source, /loadError/);
  assert.match(source, /还没有智能体/);
  assert.match(source, /重试/);
  assert.match(source, /onClick=\{\(\) => void load\(\)\}/);
});

test("audit record list covers loading, empty and error+retry states", async () => {
  const source = await readFile(new URL(AUDIT_PANEL, import.meta.url), "utf8");
  assert.match(source, /recordsLoading/);
  assert.match(source, /正在读取审计记录…/);
  assert.match(source, /recordsError/);
  assert.match(source, /读取失败：\{recordsError\}/);
  assert.match(source, /暂无记录/);
  assert.match(source, /重试/);
  assert.match(source, /onClick=\{\(\) => void loadRecords\(\)\}/);
});

test("provider call log covers loading, empty and error+retry states", async () => {
  const source = await readFile(new URL(PROVIDERS_PAGE, import.meta.url), "utf8");
  assert.match(source, /listLoading/);
  assert.match(source, /正在读取调用记录…/);
  assert.match(source, /listError/);
  assert.match(source, /读取失败：\{listError\}/);
  assert.match(source, /暂无真实调用记录/);
  assert.match(source, /重试/);
  assert.match(source, /onClick=\{\(\) => void loadList\(\)\}/);
});

test("list three-states live inside the pages, not only in the route-level loading skeleton", async () => {
  const loading = await readFile(new URL("../app/admin/loading.tsx", import.meta.url), "utf8");
  const showcase = await readFile(new URL(SHOWCASE_PAGE, import.meta.url), "utf8");
  assert.match(loading, /admin-route-loading/);
  assert.match(showcase, /正在读取作品列表…/);
  assert.match(showcase, /DataTable/);
});
