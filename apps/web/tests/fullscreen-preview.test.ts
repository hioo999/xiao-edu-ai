import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const galleryPage = new URL("../app/gallery/[id]/page.tsx", import.meta.url);
const worksPage = new URL("../app/works/[id]/page.tsx", import.meta.url);
const galleryStyles = new URL("../app/gallery/gallery.module.css", import.meta.url);
const islandStyles = new URL("../app/creative-island.css", import.meta.url);
const fullscreenModule = new URL("../app/components/fullscreen-preview.tsx", import.meta.url);

test("detail pages use an in-page fullscreen button instead of a new window", async () => {
  const [gallery, works] = await Promise.all([readFile(galleryPage, "utf8"), readFile(worksPage, "utf8")]);
  assert.match(gallery, /全屏玩/);
  assert.match(gallery, /全屏查看/);
  assert.match(works, /全屏玩/);
  assert.match(works, /全屏查看/);
  assert.match(gallery, /想全屏玩，点预览条里的「全屏」按钮/);
  assert.doesNotMatch(gallery, /target="_blank"/);
  assert.doesNotMatch(works, /target="_blank"/);
  assert.doesNotMatch(gallery, /在新窗口打开/);
  assert.doesNotMatch(gallery, /查看原图/);
  assert.doesNotMatch(works, /打开游戏/);
  assert.match(gallery, /ref=\{containerRef\}/);
  assert.match(works, /ref=\{containerRef\}/);
});

test("fullscreen hook toggles the container and degrades silently", async () => {
  const source = await readFile(fullscreenModule, "utf8");
  assert.match(source, /requestFullscreen\(\)/);
  assert.match(source, /exitFullscreen\(\)/);
  assert.match(source, /fullscreenchange/);
  assert.match(source, /document\.fullscreenElement/);
  assert.match(source, /退出全屏/);
  assert.match(source, /aria-pressed/);
  assert.match(source, /\.catch\(\(\) => \{\}\)/);
});

test("game iframes keep their sandbox and enable fullscreen via Permissions Policy", async () => {
  const [gallery, works] = await Promise.all([readFile(galleryPage, "utf8"), readFile(worksPage, "utf8")]);
  assert.match(gallery, /allow-scripts allow-forms allow-popups allow-modals"/);
  assert.match(gallery, /allow-scripts allow-same-origin allow-forms allow-popups allow-modals"/);
  assert.match(gallery, /allow="fullscreen"/);
  assert.equal((works.match(/allow="fullscreen"/g) ?? []).length, 2);
  assert.match(works, /sandbox="allow-scripts" srcDoc=\{html\}/);
  assert.doesNotMatch(works, /sandbox="allow-scripts allow-same-origin"/);
  // allow-fullscreen 不是合法的 sandbox token，浏览器会报错并忽略它。
  assert.doesNotMatch(gallery, /allow-fullscreen/);
  assert.doesNotMatch(works, /allow-fullscreen/);
  // 音乐作品保持原有 audio 结构，不接入全屏容器。
  assert.match(works, /<div className="work-detail__audio">/);
});

test("fullscreen CSS fills the viewport and keeps a visible exit control", async () => {
  const [moduleCss, islandCss] = await Promise.all([readFile(galleryStyles, "utf8"), readFile(islandStyles, "utf8")]);
  assert.match(moduleCss, /\.preview:fullscreen/);
  assert.match(moduleCss, /100vw/);
  assert.match(moduleCss, /100vh/);
  assert.match(moduleCss, /#20263d/);
  assert.match(moduleCss, /object-fit: contain/);
  assert.match(moduleCss, /#6f63da/);
  assert.match(moduleCss, /cursor: pointer/);
  assert.match(moduleCss, /:focus-visible/);
  assert.match(moduleCss, /\[aria-pressed="true"\]/);
  assert.match(moduleCss, /\.preview:fullscreen \.previewBar/);

  assert.match(islandCss, /\.work-detail__player:fullscreen/);
  assert.match(islandCss, /\.work-detail__player:fullscreen > \.work-detail__iframe/);
  assert.match(islandCss, /object-fit:contain/);
  assert.match(islandCss, /#6f63da/);
  assert.match(islandCss, /cursor:pointer/);
  assert.match(islandCss, /:focus-visible/);
  assert.match(islandCss, /\[aria-pressed="true"\]/);
  assert.match(islandCss, /\.work-detail__player-bar/);
});
