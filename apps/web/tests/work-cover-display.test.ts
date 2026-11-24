import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import { COVER_LAYER_ORDER, resolveWorkCover, videoFrameSrc, workIntroText } from "../src/work-cover.ts";

const ALL_KINDS = ["webpage", "image", "music", "video", "document", "text"];

test("封面回退顺序固定为：封面 → 图片本体 → 视频首帧 → 渐变海报", () => {
  assert.deepEqual([...COVER_LAYER_ORDER], ["cover", "image-preview", "video-frame", "poster"]);
});

test("第一级对任何 kind 都生效：有封面地址就直接用，不再判断类型", () => {
  for (const kind of ALL_KINDS) {
    const resolved = resolveWorkCover({ kind, coverUrl: `/generated-assets/cover-${kind}.webp` });
    assert.equal(resolved.layer, "cover", `${kind} 应该直接用封面`);
    assert.equal(resolved.source, `/generated-assets/cover-${kind}.webp`);
  }
});

test("coverMediaUrl 优先于 coverUrl（登录态的受保护封面优先）", () => {
  const resolved = resolveWorkCover({
    kind: "image",
    coverMediaUrl: "/works/asset-1/media/cover",
    coverUrl: "/generated-assets/cover-abc.webp",
  });
  assert.equal(resolved.layer, "cover");
  assert.equal(resolved.source, "/works/asset-1/media/cover");
});

test("封面地址是空白字符串时当作没有封面", () => {
  const resolved = resolveWorkCover({ kind: "webpage", coverMediaUrl: "   ", coverUrl: "" });
  assert.equal(resolved.layer, "poster");
  assert.equal(resolved.source, "");
});

test("后端在没封面时返回空 coverMediaUrl，不能把回退堵在第一级", () => {
  // 真实载荷里 coverMediaUrl 这个键一直存在，只是没封面时为空串。
  // 之前后端无条件给 /works/{id}/media/cover，前端就永远停在第一级，
  // 取图 404 后直接掉到占位块，图片本体这一级根本轮不到。
  const resolved = resolveWorkCover({
    kind: "image",
    coverMediaUrl: "",
    coverUrl: "",
    previewUrl: "/works/asset-1/media/preview",
  });
  assert.equal(resolved.layer, "image-preview");
  assert.equal(resolved.source, "/works/asset-1/media/preview");
});

test("没有封面时：图片作品回退到图片本体", () => {
  const resolved = resolveWorkCover({ kind: "image", previewUrl: "/gallery/works/a/media/preview" });
  assert.equal(resolved.layer, "image-preview");
  assert.equal(resolved.source, "/gallery/works/a/media/preview");
});

test("没有封面时：视频作品回退到视频首帧", () => {
  const resolved = resolveWorkCover({ kind: "video", previewUrl: "/gallery/works/a/media/preview" });
  assert.equal(resolved.layer, "video-frame");
  assert.equal(resolved.source, "/gallery/works/a/media/preview");
});

test("课件 / 音乐 / 网页 / 文字没有封面时走海报，绝不借用 previewUrl", () => {
  for (const kind of ["document", "music", "webpage", "text"]) {
    const resolved = resolveWorkCover({ kind, previewUrl: "/gallery/works/a/media/preview" });
    assert.equal(resolved.layer, "poster", `${kind} 不应该借用 previewUrl`);
    assert.equal(resolved.source, "");
  }
});

test("视频首帧地址补上 #t=0.5，且不会重复叠加", () => {
  assert.equal(videoFrameSrc("/samples/a.mp4"), "/samples/a.mp4#t=0.5");
  assert.equal(videoFrameSrc("/samples/a.mp4#t=0.5"), "/samples/a.mp4#t=0.5");
  assert.equal(videoFrameSrc("/samples/a.mp4#other"), "/samples/a.mp4#t=0.5");
  assert.equal(videoFrameSrc(""), "");
});

test("卡片介绍优先简介，其次创作想法，最后兜底", () => {
  assert.equal(workIntroText({ summary: "一段简介", prompt: "一句话想法" }), "一段简介");
  assert.equal(workIntroText({ summary: "", prompt: "一句话想法" }), "一句话想法");
  assert.equal(workIntroText({ summary: "  ", prompt: "" }), "这件作品还没有介绍，点开看看");
  assert.equal(workIntroText({ summary: "", prompt: "", fallback: "自定义兜底" }), "自定义兜底");
});

test("展厅把课件当作独立分类，卡片与筛选都能选到", async () => {
  const source = await readFile(new URL("../app/gallery/page.tsx", import.meta.url), "utf8");
  assert.match(source, /id: "document", label: "课件 \/ 演示文稿"/);
  assert.match(source, /resolveWorkCover/);
});

test("详情页不再把 prompt 冒充简介：它只在「创作想法」里出现", async () => {
  const anonymous = await readFile(new URL("../app/gallery/[id]/page.tsx", import.meta.url), "utf8");
  assert.match(anonymous, /作品简介/);
  assert.match(anonymous, /创作想法/);
  assert.doesNotMatch(anonymous, /这件作品是怎么来的/);

  const member = await readFile(new URL("../app/works/[id]/page.tsx", import.meta.url), "utf8");
  assert.match(member, /作品简介/);
  assert.match(member, /创作想法/);
  assert.doesNotMatch(member, /我的创作小提示/);
});

test("三处卡片都调用同一个封面解析函数（不允许再各写一套 kind 判断）", async () => {
  const pages = [
    "../app/gallery/page.tsx",
    "../app/showcase/page.tsx",
    "../app/components/student-showcase.tsx",
  ];
  for (const page of pages) {
    const source = await readFile(new URL(page, import.meta.url), "utf8");
    assert.match(source, /resolveWorkCover/, `${page} 应该复用统一的封面解析`);
  }
});

test("作品上传接受 pdf / docx / pptx", async () => {
  const page = await readFile(new URL("../app/admin/components/panels/assets-panel.tsx", import.meta.url), "utf8");
  assert.match(page, /\.pdf,\.docx,\.pptx/);

  const client = await readFile(new URL("../src/api-client.ts", import.meta.url), "utf8");
  assert.match(client, /"static_html" \| "deployment_package" \| "document"/);
});
