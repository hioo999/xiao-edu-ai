/**
 * Pure helpers for the cost-attribution block on /admin/quotas.
 *
 * Kept out of the page component so the money formatting and the CSV export can
 * be tested without a browser: `apps/web/tests/usage-report.test.ts` imports
 * this module directly.
 */
import type { UsageReport, UsageReportRow, UsageReportTotals } from "./api-client.ts";

/** Attribution default: organization → class, class → student. */
export function groupByForScope(scope: string): "class" | "student" {
  return scope === "organization" ? "class" : "student";
}

/** An empty bucket is a real zero, never a blank cell. */
export function formatCreditAmount(value: number | null | undefined): string {
  const amount = Number(value ?? 0);
  return Number.isFinite(amount) ? String(amount) : "0";
}

/**
 * 归属依据的可见标记。`current_class` 是「历史记录缺失、按学生当前班级兜底」，
 * 必须能和对账时的精确回推区分开，否则被质疑的某笔账没法自证。
 */
export function reportRowBasisNote(row: Pick<UsageReportRow, "basis">): string {
  return row.basis === "current_class" ? "（历史缺失，按当前班级）" : "";
}

/** Totals recomputed from the rows, so a partially rendered table still adds up. */
export function summarizeUsageReportRows(rows: UsageReportRow[]): UsageReportTotals {
  return rows.reduce<UsageReportTotals>(
    (total, row) => ({
      charged: total.charged + (Number(row.charged) || 0),
      refunded: total.refunded + (Number(row.refunded) || 0),
      net: total.net + (Number(row.net) || 0),
    }),
    { charged: 0, refunded: 0, net: 0 },
  );
}

function csvCell(value: string | number): string {
  const text = String(value ?? "");
  return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

/** RFC 4180-ish CSV with a UTF-8 BOM so Excel opens Chinese names correctly. */
export function buildUsageReportCsv(report: Pick<UsageReport, "rows" | "total">): string {
  const lines = [["名称", "人数", "已扣", "已退", "净额"].join(",")];
  for (const row of report.rows) {
    lines.push([
      csvCell(`${row.name}${reportRowBasisNote(row)}`),
      formatCreditAmount(row.count),
      formatCreditAmount(row.charged),
      formatCreditAmount(row.refunded),
      formatCreditAmount(row.net),
    ].join(","));
  }
  lines.push([
    csvCell("合计"),
    formatCreditAmount(report.rows.reduce((sum, row) => sum + (Number(row.count) || 0), 0)),
    formatCreditAmount(report.total?.charged),
    formatCreditAmount(report.total?.refunded),
    formatCreditAmount(report.total?.net),
  ].join(","));
  return `\uFEFF${lines.join("\r\n")}\r\n`;
}

/** Stable, human-readable file name: 成本归因-机构-2026-11-01_2026-11-06.csv
 *
 * The export runs in the browser, so there is no server Content-Disposition
 * header to carry `filename*=UTF-8''…`; the equivalent is the anchor's
 * `download` attribute, which takes the UTF-8 name as-is.
 */
export function usageReportFileName(report: Pick<UsageReport, "scope" | "from" | "to">): string {
  const scopeLabels: Record<string, string> = { organization: "机构", class: "班级", student: "学生" };
  const scope = scopeLabels[report.scope] ?? report.scope;
  return `成本归因-${scope}-${report.from}_${report.to}.csv`;
}
