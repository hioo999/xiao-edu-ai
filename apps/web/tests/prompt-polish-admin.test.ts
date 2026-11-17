import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

test("提示词润色后台可恢复课堂推荐样本", async () => {
  const [page, client] = await Promise.all([
    readFile(new URL("../app/admin/components/panels/polish-panel.tsx", import.meta.url), "utf8"),
    readFile(new URL("../src/api-client.ts", import.meta.url), "utf8"),
  ]);

  assert.match(page, /恢复默认/);
  assert.match(page, /resetPromptPolishPolicy/);
  assert.match(client, /policies\/\$\{capability\}\/reset/);
  assert.match(page, /AdminPageLayout/);
  assert.match(page, /aria-label=\{`\$\{policy\.name\}提示词模板`\}/);
  assert.match(page, /rows=\{12\}/);
});
