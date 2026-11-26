import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

/**
 * 学生端两处下载原先是裸 <a href>，浏览器不会带 Authorization，后端必然 401。
 * 这里锁住「改用带令牌的 blob 下载」这条契约，防止有人图省事改回链接。
 */
const appRoot = new URL("../app/", import.meta.url);
const clientUrl = new URL("../src/api-client.ts", import.meta.url);

test("student course materials download with a bearer token instead of a bare link", async () => {
  const page = await readFile(new URL("courses/page.tsx", appRoot), "utf8");
  assert.doesNotMatch(page, /<a[^>]*href=\{courseMaterialDownloadUrl/);
  assert.match(page, /downloadCourseMaterial\(session\.accessToken, material\.materialId, material\.filename\)/);
  assert.match(page, /onClick=\{\(\) => void downloadMaterial\(material\)\}/);
  assert.match(page, /请先登录后再下载课件/);
});

test("inspiration attachments download with a bearer token instead of a bare link", async () => {
  const page = await readFile(new URL("inspiration/page.tsx", appRoot), "utf8");
  assert.doesNotMatch(page, /<a[^>]*href=\{inspirationAttachmentUrl/);
  assert.match(page, /downloadInspirationAttachment\(session\.accessToken, item\.caseId, item\.attachmentFilename\)/);
  assert.match(page, /onClick=\{\(\) => void downloadAttachment\(item\)\}/);
  assert.match(page, /请先登录后下载参考素材/);
});

test("attachment download helper sends the bearer token and reports failures", async () => {
  const client = await readFile(clientUrl, "utf8");
  assert.match(client, /export async function downloadInspirationAttachment/);
  assert.match(client, /fetch\(inspirationAttachmentUrl\(caseId\), \{ headers: \{ Authorization: `Bearer \$\{accessToken\}` \} \}\)/);
  assert.match(client, /参考素材下载失败/);
});
