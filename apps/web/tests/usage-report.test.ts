import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";

import {
  buildUsageReportCsv,
  formatCreditAmount,
  groupByForScope,
  reportRowBasisNote,
  summarizeUsageReportRows,
  usageReportFileName,
} from "../src/usage-report.ts";

const rows = [
  { key: "class-a", name: "二(1)班", count: 12, charged: 80, refunded: 2, net: 78, basis: "membership" as const },
  { key: "unassigned", name: "未分班", count: 1, charged: 0, refunded: 0, net: 0, basis: "unassigned" as const },
];

test("empty attribution cells render as 0 instead of blank", () => {
  assert.equal(formatCreditAmount(0), "0");
  assert.equal(formatCreditAmount(undefined), "0");
  assert.equal(formatCreditAmount(null), "0");
  assert.equal(formatCreditAmount(Number.NaN), "0");
  assert.equal(formatCreditAmount(112), "112");
});

test("report totals are rebuilt from the attribution rows", () => {
  assert.deepEqual(summarizeUsageReportRows(rows), { charged: 80, refunded: 2, net: 78 });
  assert.deepEqual(summarizeUsageReportRows([]), { charged: 0, refunded: 0, net: 0 });
});

test("attribution defaults follow the scope: organization → class, class → student", () => {
  assert.equal(groupByForScope("organization"), "class");
  assert.equal(groupByForScope("class"), "student");
  assert.equal(groupByForScope("student"), "student");
});

test("csv export carries a BOM, the header, the rows and a total line", () => {
  const csv = buildUsageReportCsv({ rows, total: { charged: 80, refunded: 2, net: 78 } });
  assert.ok(csv.startsWith("\uFEFF"), "excel needs the BOM to read UTF-8");
  const lines = csv.replace("\uFEFF", "").trimEnd().split("\r\n");
  assert.equal(lines[0], "名称,人数,已扣,已退,净额");
  assert.equal(lines[1], "二(1)班,12,80,2,78");
  assert.equal(lines[2], "未分班,1,0,0,0");
  assert.equal(lines[3], "合计,13,80,2,78");
});

test("csv escapes commas and quotes inside names", () => {
  const csv = buildUsageReportCsv({
    rows: [{ key: "class-a", name: '二(1)班,"实验"', count: 1, charged: 1, refunded: 0, net: 1, basis: "membership" }],
    total: { charged: 1, refunded: 0, net: 1 },
  });
  assert.match(csv, /"二\(1\)班,""实验"""/);
});

test("a guessed class attribution is marked in the table and in the export", () => {
  assert.equal(reportRowBasisNote({ basis: "current_class" }), "（历史缺失，按当前班级）");
  assert.equal(reportRowBasisNote({ basis: "membership" }), "");
  assert.equal(reportRowBasisNote({ basis: "unassigned" }), "");

  const csv = buildUsageReportCsv({
    rows: [{ key: "class-b", name: "二(2)班", count: 3, charged: 9, refunded: 0, net: 9, basis: "current_class" }],
    total: { charged: 9, refunded: 0, net: 9 },
  });
  assert.match(csv, /二\(2\)班（历史缺失，按当前班级）,3,9,0,9/);
});

test("the download file name is readable and keeps the period", () => {
  assert.equal(usageReportFileName({ scope: "organization", from: "2026-11-01", to: "2026-11-06" }), "成本归因-机构-2026-11-01_2026-11-06.csv");
  assert.equal(usageReportFileName({ scope: "student", from: "2026-11-01", to: "2026-11-06" }), "成本归因-学生-2026-11-01_2026-11-06.csv");
});

test("the quota page renders the cost attribution block inside the existing page", async () => {
  const source = await readFile(new URL("../app/admin/components/panels/quotas-panel.tsx", import.meta.url), "utf8");
  assert.match(source, /成本归因/);
  assert.match(source, /getUsageReport/);
  assert.match(source, /导出 CSV/);
  assert.match(source, /班级按记账当时所在班级回推/);
  assert.match(source, /历史缺失，按当前班级/);
  assert.match(source, /已预留但未结算的额度不在本表内/);
  assert.match(source, /URL\.createObjectURL/);
  assert.match(source, /usageReportFileName/);
});
