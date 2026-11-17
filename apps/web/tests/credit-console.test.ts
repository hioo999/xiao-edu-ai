import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

test("admin quota console exposes credit grants, balance and ledger rows", async () => {
  const source = await readFile(new URL("../app/admin/components/panels/quotas-panel.tsx", import.meta.url), "utf8");
  assert.match(source, /发放/);
  assert.match(source, /退款/);
  assert.match(source, /grantStudentCredits/);
  assert.match(source, /studentCreditDetail/);
  assert.match(source, /listUsageEntries/);
  assert.match(source, /refundUsageCharge/);
  assert.match(source, /listStudents/);
  // 退款不再是原生 confirm：金额与原因进同一个抽屉，提交前二次确认由确认按钮承担。
  assert.match(source, /setRefundTarget\(entry\)/);
  assert.match(source, /确认退款/);
  assert.match(source, /entryKindLabels: Record<string, string> = \{ grant: "发放", charge: "扣费", refund: "退款" \}/);
});

test("credit amounts use an accounting palette instead of market colours", async () => {
  const source = await readFile(new URL("../app/admin/components/panels/quotas-panel.tsx", import.meta.url), "utf8");
  assert.match(source, /进项绿、出项深灰/);
  assert.match(source, /#1f8a4c/);
  assert.doesNotMatch(source, /#dc2626|#ef4444|#f43f5e|#e11d48|color:\s*red\b/);
});

test("credit ledger can be filtered by student, class, organization and platform scope", async () => {
  const source = await readFile(new URL("../app/admin/components/panels/quotas-panel.tsx", import.meta.url), "utf8");
  assert.match(source, /流水作用域/);
  assert.match(source, /ledgerScopes = \[\{ id: "student", label: "学生" \}, \{ id: "class", label: "班级" \}, \{ id: "organization", label: "机构" \}, \{ id: "platform", label: "平台" \}\]/);
  assert.match(source, /scope: entryScope/);
  assert.match(source, /scopeId: entryScopeId/);
  assert.match(source, /期初结转/);
});

test("a refund cannot be submitted without a reason", async () => {
  const source = await readFile(new URL("../app/admin/components/panels/quotas-panel.tsx", import.meta.url), "utf8");
  assert.match(source, /退款原因不能为空/);
  assert.match(source, /const reason = refundReason\.trim\(\);/);
  assert.match(source, /if \(!reason\) return setCreditMessage/);
});

test("api client wires the credit ledger endpoints", async () => {
  const source = await readFile(new URL("../src/api-client.ts", import.meta.url), "utf8");
  assert.match(source, /interface UsageEntry/);
  assert.match(source, /interface StudentCredits/);
  assert.match(source, /export async function grantStudentCredits/);
  assert.match(source, /export async function listUsageEntries/);
  assert.match(source, /export async function refundUsageCharge/);
  assert.match(source, /export async function myCredits/);
  assert.match(source, /export async function myCreditEntries/);
  assert.match(source, /\/usage\/entries\?/);
  assert.match(source, /\/usage\/credits\/mine\/entries/);
  assert.match(source, /\/usage\/entries\/\$\{encodeURIComponent\(entryId\)\}\/refund/);
});

test("student report page shows my credits only when the meter is configured", async () => {
  const source = await readFile(new URL("../app/student/reports/page.tsx", import.meta.url), "utf8");
  assert.match(source, /我的积分/);
  assert.match(source, /myCredits/);
  assert.match(source, /myCreditEntries/);
  assert.match(source, /credits\?\.configured &&/);
  assert.match(source, /最近 10 条积分流水/);
});
