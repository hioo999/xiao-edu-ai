import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

test("showcase work list covers loading, empty and error+retry states", async () => {
  const source = await readFile(new URL("../app/admin/showcase/page.tsx", import.meta.url), "utf8");
  assert.match(source, /worksLoading/);
  assert.match(source, /正在读取作品列表…/);
  assert.match(source, /worksError/);
  assert.match(source, /读取失败：\{worksError\}/);
  assert.match(source, /!worksLoading && !worksError && works\.length === 0/);
  assert.match(source, /去添加作品 →/);
  assert.match(source, /href="\/admin\/assets"/);
  assert.match(source, /重试/);
  assert.match(source, /onClick=\{\(\) => void loadWorks\(\)\}/);
});

test("agents list covers loading, empty and error+retry states", async () => {
  const source = await readFile(new URL("../app/admin/agents/page.tsx", import.meta.url), "utf8");
  assert.match(source, /agentsLoading/);
  assert.match(source, /正在读取智能体…/);
  assert.match(source, /agentsError/);
  assert.match(source, /读取失败：\{agentsError\}/);
  assert.match(source, /暂无智能体/);
  assert.match(source, /重试/);
  assert.match(source, /onClick=\{\(\) => void loadAgents\(\)\}/);
});

test("audit record list covers loading, empty and error+retry states", async () => {
  const source = await readFile(new URL("../app/admin/audit/page.tsx", import.meta.url), "utf8");
  assert.match(source, /recordsLoading/);
  assert.match(source, /正在读取审计记录…/);
  assert.match(source, /recordsError/);
  assert.match(source, /读取失败：\{recordsError\}/);
  assert.match(source, /暂无记录/);
  assert.match(source, /重试/);
  assert.match(source, /onClick=\{\(\) => void loadRecords\(\)\}/);
});

test("provider call log covers loading, empty and error+retry states", async () => {
  const source = await readFile(new URL("../app/admin/providers/page.tsx", import.meta.url), "utf8");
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
  const showcase = await readFile(new URL("../app/admin/showcase/page.tsx", import.meta.url), "utf8");
  assert.match(loading, /admin-route-loading/);
  assert.match(showcase, /正在读取作品列表…/);
  assert.match(showcase, /admin-log-table/);
});
