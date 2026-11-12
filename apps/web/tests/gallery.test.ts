import assert from "node:assert/strict";
import test from "node:test";

import { galleryMediaUrl } from "../src/gallery.ts";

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
