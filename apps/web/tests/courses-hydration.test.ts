import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

/**
 * 课程页过去在渲染期读 currentSession()，服务端拿不到 localStorage、客户端首帧
 * 拿到真实登录态，"已登录/未登录" 文本不一致触发 React #418。
 * 会话必须先落到 state，首帧两边都是 null，effect 里再补。
 */
test("course page never reads the session during render", async () => {
  const source = await readFile(new URL("../app/courses/page.tsx", import.meta.url), "utf8");
  assert.match(source, /useState<ReturnType<typeof currentSession>>\(null\)/);
  assert.match(source, /setSessionState\(session\)/);
  assert.doesNotMatch(source, /const sessionState = currentSession\(\)/);

  // 渲染区里仍直接读会话的话，会用 "sessionState" 之外的名字绕回来。
  const renderLine = source.split("\n").find((line) => line.includes("sessionState?."));
  assert.ok(renderLine, "课程页应继续展示登录状态");
  assert.doesNotMatch(renderLine, /currentSession\(\)/);
});
