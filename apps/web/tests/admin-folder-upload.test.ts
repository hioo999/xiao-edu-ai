import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

/**
 * 「上传整个文件夹」的守门断言。
 *
 * 这条链有三段容易各自退化：前端把相对路径压平（子目录同名文件互相覆盖）、
 * 预览地址忘了补 API 基址或令牌（iframe 白屏 / 404）、
 * 详情页给整包预览开了 allow-same-origin（上传的脚本能读到登录令牌）。
 */

const apiClient = await readFile(new URL("../src/api-client.ts", import.meta.url), "utf8");
const panel = await readFile(new URL("../app/admin/components/panels/assets-panel.tsx", import.meta.url), "utf8");
const detail = await readFile(new URL("../app/works/[id]/page.tsx", import.meta.url), "utf8");
const showcaseAdmin = await readFile(new URL("../app/admin/showcase/page.tsx", import.meta.url), "utf8");
const showcasePage = await readFile(new URL("../app/showcase/page.tsx", import.meta.url), "utf8");
const sharePage = await readFile(new URL("../app/share/[token]/page.tsx", import.meta.url), "utf8");

test("folder upload keeps each file's relative path", async () => {
  assert.match(apiClient, /export async function uploadWorkFolder/);
  assert.match(apiClient, /webkitRelativePath/);
  // 逐文件重复 append 两个字段，顺序必须一一对应
  assert.match(apiClient, /body\.append\("files", file\)/);
  assert.match(apiClient, /body\.append\("paths", relative/);
  assert.match(apiClient, /apiUrl\("\/works\/upload-folder"\)/);
});

test("preview url only prefixes the api base; the signature lives in the path", async () => {
  assert.match(apiClient, /export function publicWorkPreviewUrl/);
  assert.match(apiClient, /previewUrl\.startsWith\("\/public-works\/"\)/);
  // 签名由后端算进路径。前端若再拼 `?t=`，子资源请求继承不到令牌，
  // 未发布作品就是「首页能开、css/js 全 404」的半张图。
  const start = apiClient.indexOf("export function publicWorkPreviewUrl");
  const body = apiClient.slice(start, start + 600);
  assert.doesNotMatch(body, /t=\$\{encodeURIComponent/);
  assert.match(apiClient, /export function isFolderWork/);
});

test("every folder-work iframe goes through the api-base helper", async () => {
  // 展示墙自动封面与分享页都会自己塞 previewUrl 进 iframe，
  // 漏掉补基址就是一片空白，所以这两处也必须走同一个函数。
  assert.match(showcasePage, /publicWorkPreviewUrl\(work\.previewUrl\)/);
  assert.match(sharePage, /publicWorkPreviewUrl\(url\)/);
  // 整包作品跑的是上传上来的脚本，封面 iframe 也不能给 allow-same-origin
  assert.match(showcasePage, /isFolderWork\(work\.previewUrl\) \? "allow-scripts" : "allow-scripts allow-same-origin"/);
});

test("the panel offers a real directory picker", async () => {
  assert.match(panel, /uploadWorkFolder/);
  assert.match(panel, /webkitdirectory/);
  assert.match(panel, /上传整个文件夹/);
  // 没填标题时用顶层目录名当作品名
  assert.match(panel, /folderName/);
});

test("folder previews never get allow-same-origin", async () => {
  assert.match(detail, /publicWorkPreviewUrl\(/);
  assert.match(detail, /isFolderWork\(work\.previewUrl\)/);
  assert.match(detail, /sandbox=\{folder \? "allow-forms allow-modals allow-popups allow-scripts"/);
});

test("editing a work still exposes name, summary, description and cover", async () => {
  assert.match(showcaseAdmin, /作品名称<input name="title"/);
  assert.match(showcaseAdmin, /简介（一句话，展厅卡片上显示）/);
  assert.match(showcaseAdmin, /作品描述（每行一条，详情页按条列出）/);
  assert.match(showcaseAdmin, /上传封面图<input name="coverFile"/);
});
