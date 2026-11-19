"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { AdminSection, AdminToolbar } from "../admin-page-layout";
import { Drawer } from "../admin-ui-kit";
import { DataTable, type DataTableColumn } from "../data-table";
import {
  currentSession,
  getUsageReport,
  grantStudentCredits,
  listStudents,
  listUsageEntries,
  ManagedStudent,
  modelCallSummary,
  refundUsageCharge,
  setUsageLimit,
  StudentCredits,
  studentCreditDetail,
  UsageEntry,
  UsageMetric,
  UsageReport,
  UsageReportRow,
  usageSummary,
} from "../../../../src/api-client";
import {
  buildUsageReportCsv,
  formatCreditAmount,
  groupByForScope,
  reportRowBasisNote,
  summarizeUsageReportRows,
  usageReportFileName,
} from "../../../../src/usage-report";

const metricLabels: Record<string, string> = { text: "文字生成", image: "图片生成", video: "视频生成", music: "音乐生成", storage: "资源存储" };
const scopes = [{ id: "organization", label: "机构" }, { id: "class", label: "班级" }, { id: "student", label: "学生" }, { id: "platform", label: "平台" }];
const entryKindLabels: Record<string, string> = { grant: "发放", charge: "扣费", refund: "退款" };
const openingKindLabel = "期初结转";
/** 流水作用域：扣费会落在第一个已配置的作用域上，查账时必须能逐个切换。 */
const ledgerScopes = [{ id: "student", label: "学生" }, { id: "class", label: "班级" }, { id: "organization", label: "机构" }, { id: "platform", label: "平台" }];
const LEDGER_PAGE_SIZE = 50;
/** 成本归因只能按机构 / 班级 / 学生三级看，平台不是账本口径。 */
const reportScopes = [{ id: "organization", label: "机构" }, { id: "class", label: "班级" }, { id: "student", label: "学生" }];

/** 期初结转既不是发放也不是扣费，单独给出中文标注。 */
function entryKindLabel(kind: string): string {
  return kind === "opening" ? openingKindLabel : entryKindLabels[kind] ?? kind;
}

/**
 * 账目配色：进项绿、出项深灰。
 * 原硬编码 #1f8a4c / #475569 已换成 --adm-green / --adm-label-2，暗色模式自动适配；
 * 刻意不采用行情的红涨绿跌约定。
 */
const entryAmountStyle = (amount: number) => ({ fontWeight: 800, color: amount > 0 ? "var(--adm-green)" : "var(--adm-label-2)" });

function formatEntryTime(value: string): string {
  if (!value) return "—";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString("zh-CN", { hour12: false });
}

export function QuotasPanel() {
  const [metrics, setMetrics] = useState<UsageMetric[]>([]);
  /**
   * 额度草稿只保存「读回来的值」。原先预置了 10000/1000/200/500/100 五个数字，
   * 读取失败时点保存会把这组硬编码数字写成线上真实额度。空对象表示还没读到，
   * 输入框留空、保存被拦下。
   */
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [calls, setCalls] = useState<{ providerId: string; capability: string; outcome: string; count: number }[]>([]);
  const [scope, setScope] = useState("organization");
  const [scopeId, setScopeId] = useState("");
  const [message, setMessage] = useState("");
  const [students, setStudents] = useState<ManagedStudent[]>([]);
  const [studentId, setStudentId] = useState("");
  const [creditDraft, setCreditDraft] = useState("10");
  const [creditNote, setCreditNote] = useState("");
  const [credits, setCredits] = useState<StudentCredits | null>(null);
  const [entries, setEntries] = useState<UsageEntry[]>([]);
  /** 流水一次只取 50 条；上一批取满说明还有更早的账。 */
  const [hasMoreEntries, setHasMoreEntries] = useState(false);
  const [entriesLoading, setEntriesLoading] = useState(false);
  /**
   * 已加载条数用 ref 记，不能直接读 ``entries.length`` 塞进 useCallback 的依赖：
   * 那样每次追加都会换掉回调身份，触发 effect 重新拉取，翻页会自己把自己打回第一页。
   */
  const entriesCountRef = useRef(0);
  const [entryScope, setEntryScope] = useState("student");
  const [platformScopeId, setPlatformScopeId] = useState("");
  const [entryMessage, setEntryMessage] = useState("");
  const [creditMessage, setCreditMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [reportScope, setReportScope] = useState("organization");
  const [reportScopeId, setReportScopeId] = useState("");
  const [reportGroups, setReportGroups] = useState<"class" | "student">("class");
  const [reportFrom, setReportFrom] = useState("");
  const [reportTo, setReportTo] = useState("");
  const [report, setReport] = useState<UsageReport | null>(null);
  const [reportMessage, setReportMessage] = useState("");
  const [refundTarget, setRefundTarget] = useState<UsageEntry | null>(null);
  const [refundAmount, setRefundAmount] = useState("");
  const [refundReason, setRefundReason] = useState("生成失败退还");
  const session = typeof window === "undefined" ? null : currentSession();
  const isPlatformAdmin = session?.role === "platform_admin";
  const organizationId = session?.organizationId ?? "";
  const selectedStudent = useMemo(() => students.find((student) => student.userId === studentId), [students, studentId]);
  /** 流水表当前作用域的归属：学生取选中学生，班级取其班级，机构取会话机构。 */
  const entryScopeId = useMemo(() => {
    if (entryScope === "student") return studentId;
    if (entryScope === "class") return selectedStudent?.classId ?? "";
    if (entryScope === "organization") return organizationId;
    return platformScopeId.trim();
  }, [entryScope, organizationId, platformScopeId, selectedStudent, studentId]);

  const refresh = async () => {
    const activeSession = currentSession();
    if (!activeSession) return;
    const effectiveScopeId = scope === "organization" ? undefined : scopeId.trim() || undefined;
    const [nextMetrics, nextCalls] = await Promise.all([usageSummary(activeSession.accessToken, scope, effectiveScopeId), modelCallSummary(activeSession.accessToken)]);
    setMetrics(nextMetrics); setCalls(nextCalls);
    setDrafts((current) => ({ ...current, ...Object.fromEntries(nextMetrics.map((metric) => [metric.metric, String(metric.limit)])) }));
  };

  const loadCredits = useCallback(async (targetId: string) => {
    const activeSession = currentSession();
    if (!activeSession || !targetId) { setCredits(null); return; }
    setCredits(await studentCreditDetail(activeSession.accessToken, targetId));
  }, []);

  const loadEntries = useCallback(async (append = false) => {
    const activeSession = currentSession();
    if (!activeSession || !entryScopeId) { setEntries([]); entriesCountRef.current = 0; setHasMoreEntries(false); return; }
    if (append) setEntriesLoading(true);
    try {
      // 追加时从已加载条数往后取，避免只看得到最近 50 笔却以为账本就这么长。
      const offset = append ? entriesCountRef.current : 0;
      const batch = await listUsageEntries(activeSession.accessToken, { scope: entryScope, scopeId: entryScopeId, metric: "credits", limit: LEDGER_PAGE_SIZE, offset });
      setEntries((current) => {
        const next = append ? [...current, ...batch] : batch;
        entriesCountRef.current = next.length;
        return next;
      });
      setHasMoreEntries(batch.length >= LEDGER_PAGE_SIZE);
      setEntryMessage("");
    } catch (error) {
      if (!append) { setEntries([]); entriesCountRef.current = 0; }
      setEntryMessage(error instanceof Error ? error.message : "无法读取积分流水。");
    } finally {
      if (append) setEntriesLoading(false);
    }
  }, [entryScope, entryScopeId]);

  const loadReport = useCallback(async () => {
    const activeSession = currentSession();
    if (!activeSession) return;
    // 机构级报表不需要再选目标；班级 / 学生必须选了目标才值得发请求。
    if (reportScope !== "organization" && !reportScopeId) { setReport(null); return; }
    try {
      const next = await getUsageReport(activeSession.accessToken, {
        scope: reportScope,
        scopeId: reportScope === "organization" ? activeSession.organizationId : reportScopeId,
        from: reportFrom || undefined,
        to: reportTo || undefined,
        groupBy: reportGroups,
      });
      setReport(next);
      // 起止日期缺省由服务端决定（本月 1 日～今天），首屏回来后回填到控件上。
      setReportFrom((current) => current || next.from);
      setReportTo((current) => current || next.to);
      setReportMessage("");
    } catch (error) {
      setReport(null);
      setReportMessage(error instanceof Error ? error.message : "无法读取成本归因报表。");
    }
  }, [reportFrom, reportGroups, reportScope, reportScopeId, reportTo]);

  useEffect(() => { void refresh().catch(() => setMessage("暂无可读取的额度或调用数据。")); }, [scope, scopeId]);
  useEffect(() => {
    const activeSession = currentSession();
    if (!activeSession) return;
    void listStudents(activeSession.accessToken, activeSession.organizationId, { limit: 200 })
      .then((list) => { setStudents(list); setStudentId((current) => current || list[0]?.userId || ""); })
      .catch(() => setCreditMessage("无法读取学生账号，积分发放暂不可用。"));
  }, []);
  useEffect(() => { void loadCredits(studentId).catch(() => setCreditMessage("无法读取该学生的积分明细。")); }, [studentId, loadCredits]);
  useEffect(() => { void loadEntries(); }, [loadEntries]);
  useEffect(() => { void loadReport(); }, [loadReport]);

  async function save(metric: "text" | "image" | "video" | "music" | "storage") {
    const activeSession = currentSession(); const limit = Number(drafts[metric]); const effectiveScopeId = scope === "organization" ? undefined : scopeId.trim() || undefined;
    if (!activeSession) return;
    // 没读到当前额度时不许保存：空值 Number("") 是 0，会静默把能力关掉。
    if (drafts[metric] === undefined || drafts[metric].trim() === "") return setMessage("还没读到当前额度，先点「刷新额度」再改。");
    if (!Number.isInteger(limit) || limit < 0) return setMessage("额度必须是大于或等于 0 的整数。");
    if (scope !== "organization" && !effectiveScopeId) return setMessage("请填写班级、学生或平台范围标识。");
    try { await setUsageLimit(activeSession.accessToken, metric, limit, scope, effectiveScopeId); await refresh(); setMessage(`${metricLabels[metric]}额度已保存。`); } catch { setMessage("额度保存失败；机构管理员只能调整本机构的机构级额度。"); }
  }

  const studentLabel = selectedStudent ? selectedStudent.username : studentId;

  async function grantCredits() {
    const activeSession = currentSession();
    const amount = Number(creditDraft);
    if (!activeSession || !studentId) return setCreditMessage("请先选择要发放积分的学生。");
    if (!Number.isInteger(amount) || amount <= 0) return setCreditMessage("发放数量必须是大于 0 的整数。");
    setBusy(true);
    try {
      const result = await grantStudentCredits(activeSession.accessToken, studentId, amount, creditNote.trim());
      await loadCredits(studentId);
      await loadEntries();
      setCreditNote("");
      setCreditMessage(`已为 ${studentLabel} 发放 ${amount} 积分，当前余额 ${result.balance}。`);
    } catch {
      setCreditMessage("积分发放失败，请检查管理权限。");
    } finally {
      setBusy(false);
    }
  }

  function openRefund(entry: UsageEntry) {
    const refundable = Math.abs(entry.amount) - entry.refunded;
    if (refundable <= 0) return setCreditMessage("该笔扣费已经全部退款。");
    setRefundTarget(entry);
    setRefundAmount(String(refundable));
    setRefundReason("生成失败退还");
  }

  async function submitRefund() {
    const activeSession = currentSession();
    if (!activeSession || !refundTarget) return;
    const refundable = Math.abs(refundTarget.amount) - refundTarget.refunded;
    const amount = Number(refundAmount.trim());
    if (!Number.isInteger(amount) || amount <= 0 || amount > refundable) return setCreditMessage(`退款金额必须是 1 到 ${refundable} 之间的整数。`);
    // 原因留空等于没人对这笔退款负责，直接中止，不发请求。
    const reason = refundReason.trim();
    if (!reason) return setCreditMessage("退款原因不能为空，本次退款未提交。");
    setBusy(true);
    try {
      const result = await refundUsageCharge(activeSession.accessToken, refundTarget.entryId, amount, reason);
      await loadCredits(studentId);
      await loadEntries();
      setRefundTarget(null);
      setCreditMessage(`已退款 ${amount} 积分，当前余额 ${result.balance}。`);
    } catch (error) {
      setCreditMessage(error instanceof Error ? error.message : "退款失败，请稍后重试。");
    } finally {
      setBusy(false);
    }
  }

  const allMetrics = ["text", "image", "video", "music", "storage"] as const;
  const metricMap = new Map(metrics.map((metric) => [metric.metric, metric]));
  const riskMetrics = allMetrics.filter((metric) => { const item = metricMap.get(metric); return item && item.limit > 0 && (item.used + item.reserved) / item.limit >= 0.8; });
  const availableScopes = isPlatformAdmin ? scopes : scopes.slice(0, 1);
  const classOptions = useMemo(
    () => Array.from(new Set(students.map((student) => student.classId).filter((value): value is string => Boolean(value)))).sort(),
    [students],
  );
  /** 服务端合计是权威值；缺字段时按明细行重算，表格永远自洽。 */
  const reportTotals = report?.total ?? summarizeUsageReportRows(report?.rows ?? []);
  const reportHeadcount = (report?.rows ?? []).reduce((sum, row) => sum + (Number(row.count) || 0), 0);

  function exportReportCsv() {
    if (!report) return;
    const blob = new Blob([buildUsageReportCsv(report)], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    // 浏览器端导出没有服务端 Content-Disposition，UTF-8 文件名直接交给 download 属性。
    link.download = usageReportFileName(report);
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  }

  /* ------------------------------------------------ 表格列定义（复用现有 handler / 文案） */
  type BalanceRow = { key: string; student: string; granted: number; spent: number; reserved: number; balance: number };
  const balanceRows: BalanceRow[] = [{
    key: "current-student",
    student: studentId ? studentLabel : "请选择学生",
    granted: credits?.granted ?? 0,
    spent: credits?.spent ?? 0,
    reserved: credits?.reserved ?? 0,
    balance: credits?.balance ?? 0,
  }];
  const balanceColumns: Array<DataTableColumn<BalanceRow>> = [
    { key: "student", header: "学生", render: (row) => row.student },
    { key: "granted", header: "累计发放", end: true, render: (row) => row.granted },
    { key: "spent", header: "已扣费", end: true, render: (row) => row.spent },
    { key: "reserved", header: "任务预留", end: true, render: (row) => row.reserved },
    { key: "balance", header: "可用余额", end: true, render: (row) => <span style={{ fontWeight: 800, color: row.balance > 0 ? "var(--adm-green)" : "var(--adm-label-2)" }}>{row.balance}</span> },
  ];

  const entryColumns: Array<DataTableColumn<UsageEntry>> = [
    { key: "time", header: "时间", render: (entry) => formatEntryTime(entry.createdAt) },
    { key: "kind", header: "类型", render: (entry) => entryKindLabel(entry.kind) },
    { key: "note", header: "备注", render: (entry) => entry.note || (entry.reference ? `关联 ${entry.reference}` : "—") },
    { key: "amount", header: "金额", end: true, render: (entry) => <span style={entryAmountStyle(entry.amount)}>{entry.amount > 0 ? `+${entry.amount}` : String(entry.amount)}</span> },
    {
      key: "actions",
      header: "操作",
      render: (entry) => {
        const refundable = entry.kind === "charge" ? Math.abs(entry.amount) - entry.refunded : 0;
        return entry.kind === "charge" && refundable > 0
          ? <button type="button" className="admin-button--quiet" disabled={busy} onClick={() => openRefund(entry)}>退款</button>
          : <small>{entry.kind === "charge" ? "已全额退" : "不可退款"}</small>;
      },
    },
  ];

  type ReportRow = UsageReportRow & { isTotal?: boolean };
  /** 合计行随 rows 走，分页时落在最后一页底部，列宽与明细天然对齐。 */
  const reportRows: ReportRow[] = [
    ...(report?.rows ?? []),
    {
      key: "__total__",
      name: "合计",
      count: reportHeadcount,
      charged: reportTotals.charged,
      refunded: reportTotals.refunded,
      net: reportTotals.net,
      basis: "membership",
      isTotal: true,
    },
  ];
  const reportColumns: Array<DataTableColumn<ReportRow>> = [
    {
      key: "name",
      header: "名称",
      render: (row) => {
        const basisNote = reportRowBasisNote(row);
        return row.isTotal
          ? <strong>合计</strong>
          : <>{row.name}{basisNote ? <small style={{ color: "var(--adm-label-3)" }}>{basisNote}</small> : null}</>;
      },
    },
    { key: "count", header: "人数", end: true, render: (row) => formatCreditAmount(row.count) },
    { key: "charged", header: "已扣", end: true, render: (row) => formatCreditAmount(row.charged) },
    { key: "refunded", header: "已退", end: true, render: (row) => formatCreditAmount(row.refunded) },
    { key: "net", header: "净额", end: true, render: (row) => <span style={{ fontWeight: 800, color: "var(--adm-label-2)" }}>{formatCreditAmount(row.net)}</span> },
  ];

  const quotaRows = allMetrics.map((metric) => ({ metric, item: metricMap.get(metric) }));
  const quotaColumns: Array<DataTableColumn<(typeof quotaRows)[number]>> = [
    { key: "capability", header: "能力", render: (row) => metricLabels[row.metric] },
    {
      key: "limit",
      header: "额度上限",
      render: (row) => <input aria-label={`${row.metric} limit`} type="number" min="0" value={drafts[row.metric] ?? ""} onChange={(event) => setDrafts((value) => ({ ...value, [row.metric]: event.target.value }))} />,
    },
    { key: "used", header: "已使用", end: true, render: (row) => row.item?.used ?? 0 },
    { key: "reserved", header: "任务预留", end: true, render: (row) => row.item?.reserved ?? 0 },
    {
      key: "actions",
      header: "操作",
      render: (row) => <>
        <button type="button" onClick={() => void save(row.metric)}>保存</button>
        <small>剩余 {Math.max(0, Number(drafts[row.metric] ?? 0) - (row.item?.used ?? 0) - (row.item?.reserved ?? 0))}</small>
      </>,
    },
  ];

  type CallRow = { id: string; providerId: string; capability: string; outcome: string; count: number };
  const callRows: CallRow[] = calls.map((call, index) => ({ id: `${call.providerId}-${index}`, providerId: call.providerId, capability: call.capability, outcome: call.outcome, count: call.count }));
  const callColumns: Array<DataTableColumn<CallRow>> = [
    { key: "provider", header: "模型配置", render: (row) => row.providerId },
    { key: "capability", header: "能力", render: (row) => row.capability },
    { key: "outcome", header: "结果", render: (row) => <span className={row.outcome === "succeeded" ? "log-success" : "log-warning"}>{row.outcome}</span> },
    { key: "count", header: "次数", end: true, render: (row) => row.count },
  ];

  return (
    <>
      {message && <div className="admin-feedback" role="status">{message}</div>}
      {riskMetrics.length > 0 && (
        <div className="admin-feedback admin-feedback--warn" role="status">
          <strong>额度即将耗尽</strong>
          <span>{riskMetrics.map((metric) => metricLabels[metric]).join("、")}已使用或预留超过 80%，建议及时调整额度或检查调用策略。</span>
        </div>
      )}

      <AdminSection
        title="积分发放"
        description="积分用于学生按量使用文字与媒体创作；发放为累加，不会覆盖已有余额。"
        toolbar={
          <AdminToolbar>
            <label>
              学生
              <select aria-label="积分学生" value={studentId} onChange={(event) => setStudentId(event.target.value)}>
                {students.length === 0 && <option value="">暂无可选学生</option>}
                {students.map((student) => <option key={student.userId} value={student.userId}>{student.username}{student.classId ? `（${student.classId}）` : ""}</option>)}
              </select>
            </label>
            <label>
              发放数量
              <input aria-label="发放积分数量" type="number" min="1" value={creditDraft} onChange={(event) => setCreditDraft(event.target.value)} />
            </label>
            <label>
              备注
              <input aria-label="发放备注" value={creditNote} maxLength={200} placeholder="例如：期中项目补发" onChange={(event) => setCreditNote(event.target.value)} />
            </label>
            <button type="button" className="admin-primary-button" disabled={busy || !studentId} onClick={() => void grantCredits()}>发放积分</button>
          </AdminToolbar>
        }
      >
        {creditMessage && <div className="admin-feedback" role="status">{creditMessage}</div>}
        <DataTable
          rows={balanceRows}
          columns={balanceColumns}
          rowKey={(row) => row.key}
          empty={<><strong>请选择学生</strong><span>选择学生后显示其积分余额。</span></>}
          rowActionsLabel="学生积分余额"
        />
      </AdminSection>

      <AdminSection
        title="积分流水"
        description="每一笔发放、扣费、退款与期初结转都会留痕；流水只追加，不可修改或删除。"
        toolbar={
          <AdminToolbar>
            <label>作用域
              <select aria-label="流水作用域" value={entryScope} onChange={(event) => setEntryScope(event.target.value)}>
                {ledgerScopes.filter((item) => isPlatformAdmin || item.id !== "platform").map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
              </select>
            </label>
            {entryScope === "platform" && <label>平台标识<input aria-label="流水平台标识" value={platformScopeId} maxLength={80} placeholder="例如 org-1" onChange={(event) => setPlatformScopeId(event.target.value)} /></label>}
          </AdminToolbar>
        }
      >
        <small>文字扣费可能落在班级或机构作用域上（按第一个已配置作用域扣），核对账目时请逐个作用域查看。</small>
        {entryMessage && <div className="admin-feedback" role="status">{entryMessage}</div>}
        <DataTable
          rows={entries}
          columns={entryColumns}
          rowKey={(entry) => entry.entryId}
          pageSize={LEDGER_PAGE_SIZE}
          empty={<><strong>暂无流水</strong><span>{entryScopeId ? "该作用域还没有积分流水" : "请先选择学生或填写作用域标识"}</span></>}
          rowActionsLabel="积分流水"
        />
        {hasMoreEntries && (
          <div className="admin-inline-actions" style={{ marginTop: 10 }}>
            <button type="button" className="admin-secondary-button" disabled={entriesLoading} onClick={() => void loadEntries(true)}>
              {entriesLoading ? "读取中…" : "加载更多流水"}
            </button>
            <small style={{ color: "var(--adm-label-2)" }}>已加载最近 {entries.length} 条，账本只追加不删除，更早的账需要继续翻。</small>
          </div>
        )}
      </AdminSection>

      <AdminSection
        title="成本归因"
        description="按机构、班级或学生查看某段时间的积分消耗与退款净额；只统计积分账本，不含能力配额。"
        toolbar={
          <AdminToolbar>
            <label>范围
              <select aria-label="成本归因范围" value={reportScope} onChange={(event) => { const next = event.target.value; setReportScope(next); setReportGroups(groupByForScope(next)); setReportScopeId(""); }}>
                {reportScopes.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
              </select>
            </label>
            {reportScope === "class" && (
              <label>班级
                <select aria-label="成本归因班级" value={reportScopeId} onChange={(event) => setReportScopeId(event.target.value)}>
                  <option value="">请选择班级</option>
                  {classOptions.map((classId) => <option key={classId} value={classId}>{classId}</option>)}
                </select>
              </label>
            )}
            {reportScope === "student" && (
              <label>学生
                <select aria-label="成本归因学生" value={reportScopeId} onChange={(event) => setReportScopeId(event.target.value)}>
                  <option value="">请选择学生</option>
                  {students.map((student) => <option key={student.userId} value={student.userId}>{student.username}</option>)}
                </select>
              </label>
            )}
            <label>分组
              <select aria-label="成本归因分组" value={reportGroups} onChange={(event) => setReportGroups(event.target.value === "student" ? "student" : "class")}>
                <option value="class">按班级</option>
                <option value="student">按学生</option>
              </select>
            </label>
            <label>起始
              <input aria-label="成本归因起始日期" type="date" value={reportFrom} onChange={(event) => setReportFrom(event.target.value)} />
            </label>
            <label>截止
              <input aria-label="成本归因截止日期" type="date" value={reportTo} onChange={(event) => setReportTo(event.target.value)} />
            </label>
            <button type="button" className="admin-button--quiet" disabled={!report || report.rows.length === 0} onClick={exportReportCsv}>导出 CSV</button>
          </AdminToolbar>
        }
      >
        {reportMessage && <div className="admin-feedback" role="status">{reportMessage}</div>}
        <DataTable
          rows={reportRows}
          columns={reportColumns}
          rowKey={(row) => row.key}
          empty={<><strong>暂无成本数据</strong><span>调整范围或日期后重试。</span></>}
          rowActionsLabel="成本归因"
        />
        <small>扣费按发生日记入当期，退款按退款发生日计入退款当期，不追溯改写已经出账的原扣费期间；班级按记账当时所在班级回推，转班后的历史账不会跟着学生跑到新班级，查不到班级记录的学生归入「未分班」。</small>
        <small>标记「历史缺失，按当前班级」的行，表示该期间缺少成员变动记录，归属依据是学生当前所在班，仅供参考。</small>
        <small>本表只统计已结算的扣费与退款；已预留但未结算的额度不在本表内，学生积分变少时请同时核对任务预留。</small>
      </AdminSection>

      <AdminSection
        title="额度范围"
        description="配置为 0 即关闭对应范围的创作能力。"
        toolbar={
          <AdminToolbar>
            <label>范围
              <select aria-label="额度范围" value={scope} onChange={(event) => { setScope(event.target.value); setScopeId(""); }}>
                {availableScopes.map((item) => <option key={item.id} value={item.id}>{item.label}级</option>)}
              </select>
            </label>
            {scope !== "organization" && <label>范围标识<input value={scopeId} onChange={(event) => setScopeId(event.target.value)} placeholder="例如 class-3-2" /></label>}
            <button type="button" className="admin-button--quiet" onClick={() => void refresh().then(() => setMessage("额度已重新读取。")).catch(() => setMessage("暂无可读取的额度或调用数据。"))}>刷新额度</button>
          </AdminToolbar>
        }
      >
        <DataTable
          rows={quotaRows}
          columns={quotaColumns}
          rowKey={(row) => row.metric}
          empty={<><strong>暂无额度</strong><span>选择范围后配置额度上限。</span></>}
          rowActionsLabel="额度范围"
        />
      </AdminSection>

      <AdminSection title="模型调用汇总" description="用于观察失败、降级和调用量，不显示密钥内容。">
        <DataTable
          rows={callRows}
          columns={callColumns}
          rowKey={(row) => row.id}
          empty={<><strong>暂无调用汇总</strong><span>产生模型调用后会在这里出现。</span></>}
          rowActionsLabel="模型调用汇总"
        />
      </AdminSection>

      <Drawer
        open={refundTarget !== null}
        title="积分退款"
        description={
          refundTarget
            ? `该笔扣费 ${Math.abs(refundTarget.amount)} 积分，已退 ${refundTarget.refunded}，最多可退 ${Math.abs(refundTarget.amount) - refundTarget.refunded}。`
            : undefined
        }
        onClose={() => { if (!busy) setRefundTarget(null); }}
        footer={
          <>
            <button className="admin-secondary-button" type="button" disabled={busy} onClick={() => setRefundTarget(null)}>取消</button>
            <button className="admin-primary-button is-destructive" type="button" disabled={busy || !refundReason.trim()} onClick={() => void submitRefund()}>
              {busy ? "退款中…" : "确认退款"}
            </button>
          </>
        }
      >
        <label>
          退款金额
          <input type="number" min={1} value={refundAmount} onChange={(event) => setRefundAmount(event.target.value)} />
        </label>
        <label>
          退款原因（必填，写入不可修改的流水）
          <input value={refundReason} onChange={(event) => setRefundReason(event.target.value)} placeholder="例如：生成失败退还" />
        </label>
        <p style={{ margin: 0, color: "var(--adm-label-2)", fontSize: "var(--adm-fs-caption1)" }}>
          退款会立即回到对应作用域的余额，并生成一条退款流水，不可撤销。
        </p>
      </Drawer>
    </>
  );
}
