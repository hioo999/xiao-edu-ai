import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

/**
 * 后台请求失败不能静默吞掉：学习记录、项目列表、积分余额、互动数失败时，
 * 用户至少要看到一句能懂的降级提示，否则会以为「作业白交了 / 作品丢了」。
 */
const appRoot = new URL("../app/", import.meta.url);

test("learning events and project list report failures instead of swallowing them", async () => {
  const courses = await readFile(new URL("courses/page.tsx", appRoot), "utf8");
  assert.doesNotMatch(courses, /recordLearningEvent\([^\n]*\.catch\(\(\) => undefined\)/);
  assert.match(courses, /完成记录没能同步/);
  assert.match(courses, /作业提交记录没能同步/);

  const html = await readFile(new URL("workspace/html/page.tsx", appRoot), "utf8");
  assert.doesNotMatch(html, /\/projects\/html[^\n]*\.catch\(\(\) => \{\}\)/);
  assert.match(html, /历史网页列表暂时读不到/);
});

test("credit balance and interaction counts show a hint when they cannot load", async () => {
  const detail = await readFile(new URL("works/[id]/page.tsx", appRoot), "utf8");
  assert.doesNotMatch(detail, /getWorkInteractions\([^\n]*\.catch\(\(\) => \{\}\)/);
  assert.match(detail, /互动数据暂时读不到/);

  const studio = await readFile(new URL("components/creative-workspace.tsx", appRoot), "utf8");
  assert.doesNotMatch(studio, /myCreditBalance\([^\n]*\.catch\(\(\) => undefined\)/);
  assert.match(studio, /积分余额暂时读不到/);
});
