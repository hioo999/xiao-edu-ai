import assert from "node:assert/strict";
import test from "node:test";

import { galleryMediaUrl } from "../src/gallery.ts";
import { resolveWorkCover, workIntroText } from "../src/work-cover.ts";

test("gallery-owned media paths get the API base prefix", () => {
  const url = galleryMediaUrl("/gallery/works/asset-1/media/preview");
  assert.ok(url.includes("/gallery/works/asset-1/media/preview"));
  assert.ok(url.startsWith("http://127.0.0.1:8000/") || url.startsWith("/api/"));

  const html = galleryMediaUrl("/gallery/works/asset-1/content");
  assert.ok(html.endsWith("/gallery/works/asset-1/content"));
  assert.notEqual(html, "/gallery/works/asset-1/content");
});

test("static games, sample videos and absolute URLs are left untouched", () => {
  assert.equal(galleryMediaUrl("/samples/magic-book.mp4"), "/samples/magic-book.mp4");
  assert.equal(galleryMediaUrl("/imported/demo/index.html"), "/imported/demo/index.html");
  assert.equal(galleryMediaUrl("https://shaoer.seaai.com.cn/imported/a/index.html"), "https://shaoer.seaai.com.cn/imported/a/index.html");
  assert.equal(galleryMediaUrl(""), "");
});

test("课件作品的文档与大纲地址同样走 API 前缀", () => {
  const documentUrl = galleryMediaUrl("/gallery/works/asset-9/document");
  assert.ok(documentUrl.endsWith("/gallery/works/asset-9/document"));
  assert.notEqual(documentUrl, "/gallery/works/asset-9/document");

  const outlineUrl = galleryMediaUrl("/gallery/works/asset-9/document/outline");
  assert.ok(outlineUrl.endsWith("/gallery/works/asset-9/document/outline"));
  assert.notEqual(outlineUrl, "/gallery/works/asset-9/document/outline");
});

test("展厅接口返回的封面优先于 previewUrl，与作品类型无关", () => {
  // 一件课件：后端给了自动生成的封面，就必须显示封面而不是海报。
  const documentWork = { kind: "document", coverUrl: "/gallery/works/asset-9/media/cover", previewUrl: "" };
  assert.deepEqual(resolveWorkCover(documentWork), { layer: "cover", source: "/gallery/works/asset-9/media/cover" });

  // 教师手传封面也是同一个字段，匿名访客同样能看到。
  const teacherUpload = { kind: "webpage", coverUrl: "/gallery/works/asset-3/media/cover", previewUrl: "/imported/demo/index.html" };
  assert.equal(resolveWorkCover(teacherUpload).layer, "cover");

  // 完全没有封面的视频：退到首帧。
  assert.equal(resolveWorkCover({ kind: "video", coverUrl: "", previewUrl: "/gallery/works/asset-5/media/preview" }).layer, "video-frame");
});

test("展厅卡片的介绍文案用 summary 而不是 prompt", () => {
  const work = { summary: "用三张幻灯片讲清水的循环。", prompt: "水的循环" };
  assert.equal(workIntroText(work), "用三张幻灯片讲清水的循环。");
  // 简介为空的存量作品（58 件历史数据）仍然有可读文案。
  assert.equal(workIntroText({ summary: "", prompt: "水的循环" }), "水的循环");
});
