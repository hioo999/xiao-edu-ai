import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

/**
 * 提交创作任务必须带 Idempotency-Key。
 *
 * 没有它时，同一个 POST 被打两遍（浏览器重放、代理超时重试、用户没看到结果
 * 又点一次）会新造一条任务并再预留一次积分 —— 学生被扣两次，作品夹里多出
 * 一件一模一样的。按钮上的 pending 只挡得住「用户连点」，挡不住网络层。
 */

const apiClient = await readFile(new URL("../src/api-client.ts", import.meta.url), "utf8");

test("platformRequest can carry extra headers without touching other callers", async () => {
  assert.match(apiClient, /async function platformRequest<T>\(path: string, accessToken: string, body: object, method = "POST", extraHeaders: Record<string, string> = \{\}\)/);
  assert.match(apiClient, /headers: \{ "Content-Type": "application\/json", Authorization: `Bearer \$\{accessToken\}`, \.\.\.extraHeaders \}/);
});

test("createMediaJob sends an idempotency key on every submission", async () => {
  // 键必须由 createMediaJob 自己生成并塞进请求头
  assert.match(apiClient, /function idempotencyKey\(\): string/);
  assert.match(apiClient, /cryptoApi\.randomUUID\(\)/);
  // 老浏览器 / 非安全上下文没有 randomUUID 时要降级，不能抛错把创作卡死
  assert.match(apiClient, /Math\.random\(\)\.toString\(36\)\.slice\(2, 10\)/);
  assert.match(apiClient, /"POST", \{ "Idempotency-Key": idempotencyKey\(\) \}/);
});

test("batch creation stays keyless on purpose", async () => {
  // 批量是「一次要 N 张候选」，每张都是一个独立任务；给整批塞同一个键
  // 只会让第二张起全部被回放成第一张。
  assert.match(apiClient, /export async function createMediaBatch[\s\S]{0,400}?platformRequest<\{ batchId: string; jobs: MediaJob\[\] \}>\("\/media\/jobs\/batch", accessToken, \{ kind: "image"/);
  assert.doesNotMatch(apiClient, /media\/jobs\/batch[\s\S]{0,200}?Idempotency-Key/);
});
