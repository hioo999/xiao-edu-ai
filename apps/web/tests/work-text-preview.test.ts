import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";

import { WORK_KIND_LABELS, workKindLabel } from "../src/work-kind.ts";

const read = (path: string) => readFile(new URL(`../${path}`, import.meta.url), "utf8");

test("类型中文名覆盖全站所有 kind，未知类型不把 slug 漏出去", () => {
  for (const kind of ["webpage", "image", "music", "video", "document", "text", "lesson", "report"]) {
    const label = workKindLabel(kind);
    assert.match(label, /^[\u4e00-\u9fa5]+$/, `${kind} 应该给中文名，实际是 ${label}`);
  }
  assert.equal(workKindLabel("text"), "文字");
  assert.equal(workKindLabel("hologram"), "创意");
  assert.equal(Object.keys(WORK_KIND_LABELS).length, 8);
});

test("详情页：文字作品走稿纸正文，不再掉进兜底占位", async () => {
  const page = await read("app/works/[id]/page.tsx");
  assert.match(page, /import \{ WorkTextPreview \} from "\.\.\/\.\.\/components\/work-text-preview";/);
  assert.match(page, /if \(work\.kind === "text"\)/);
  assert.match(page, /<WorkTextPreview text=\{body \|\| ""\}/);
  // 没有正文时才交回兜底，不能把「有正文但没取到」也当成没内容
  assert.match(page, /if \(!body && !work\.contentAvailable\) return <WorkPreviewFallback kind="text" \/>;/);
});

test("详情页：兜底改成共用组件，原始 kind 不再印到卡片上", async () => {
  const page = await read("app/works/[id]/page.tsx");
  assert.match(page, /return <WorkPreviewFallback kind=\{work\.kind\} \/>;/);
  assert.ok(!page.includes("<span>{work.kind}</span>"), "卡片上不该再出现英文 kind");
  assert.match(page, /\{workKindLabel\(work\.kind\)\}作品 · 小小创造家/);
});

test("详情页：正文取数覆盖文字作品，且不再重复下载已内联的正文", async () => {
  const page = await read("app/works/[id]/page.tsx");
  assert.match(page, /const needsBody = work\.kind === "webpage" \|\| work\.kind === "text";/);
  assert.match(page, /if \(work\.content\) \{ setBodyState\("done"\); return; \}/);
  // 取失败要能落到「读不出来」，不能一直停在「正在打开」
  assert.match(page, /setBodyState\(text \? "done" : "error"\)/);
});

test("详情页：网页 HTML 与文字正文都不再塞进简介段落", async () => {
  const page = await read("app/works/[id]/page.tsx");
  assert.match(page, /work\.content && work\.kind !== "webpage" && work\.kind !== "text" && <p className="work-detail__description">/);
});

test("分享页与详情页共用同一套正文与兜底，页眉也说中文", async () => {
  const page = await read("app/share/[token]/page.tsx");
  assert.match(page, /<WorkTextPreview text=\{inline\} \/>/);
  assert.match(page, /return <WorkPreviewFallback kind=\{work\.kind\} \/>;/);
  assert.match(page, /\{workKindLabel\(work\.kind\)\}作品 · 来自 星芽 AI 创作岛/);
  assert.ok(!page.includes("<span>{work.kind}</span>"));
});

test("兜底占位说的是实话：中文类型名 + 一句解释，不摆假动作", async () => {
  const source = await read("app/components/work-preview-fallback.tsx");
  assert.match(source, /const label = workKindLabel\(kind\);/);
  assert.match(source, /\{label\}作品还没有可以预览的内容/);
  // 有一个「可能」在，不把「没内容」断言成「上传失败」
  assert.match(source, /可能是内容还没保存好，或者还在处理中。/);
  assert.ok(!source.includes("{kind}</"), "组件内部不能直接渲染 kind");
});
