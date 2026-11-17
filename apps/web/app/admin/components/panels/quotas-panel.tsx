"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import { AdminPageLayout, AdminSection, AdminToolbar } from "../admin-page-layout";
import { Drawer } from "../admin-ui-kit";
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

/** 账目配色：进项绿、出项深灰，刻意不采用行情的红涨绿跌约定。 */
const entryAmountStyle = (amount: number) => ({ fontWeight: 800, color: amount > 0 ? "#1f8a4c" : "#475569" });

function formatEntryTime(value: string): string {
  if (!value) return "—";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString("zh-CN", { hour12: false });
}

export function QuotasPanel() {
  const [metrics, setMetrics] = useState<UsageMetric[]>([]);
  const [drafts, setDrafts] = useState<Record<string, string>>({ text: "10000", image: "1000", video: "200", music: "500", storage: "100" });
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

  const loadEntries = useCallback(async () => {
    const activeSession = currentSession();
    if (!activeSession || !entryScopeId) { setEntries([]); return; }
    try {
      setEntries(await listUsageEntries(activeSession.accessToken, { scope: entryScope, scopeId: entryScopeId, metric: "credits", limit: LEDGER_PAGE_SIZE }));
      setEntryMessage("");
    } catch (error) {
      setEntries([]);
      setEntryMessage(error instanceof Error ? error.message : "无法读取积分流水。");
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
    if (!activeSession || !Number.isInteger(limit) || limit < 0) return setMessage("额度必须是大于或等于 0 的整数。");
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
  return (
    <AdminPageLayout eyebrow="USAGE & COST CENTER" title="额度与调用日志" description="可按机构、班级或学生配置额度；非平台管理员仅能管理本机构的总额度与积分。">
        {message && <div className="admin-feedback" role="status">{message}</div>}
        {riskMetrics.length > 0 && (
          <div className="quota-risk-banner" role="status">
            <strong>额度即将耗尽</strong>
            <span>{riskMetrics.map((metric) => metricLabels[metric]).join("、")}已使用或预留超过 80%，建议及时调整额度或检查调用策略。</span>
          </div>
        )}

        <AdminSection title="积分发放" description="积分用于学生按量使用文字与媒体创作；发放为累加，不会覆盖已有余额。">
          <div className="admin-toolbar">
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
          </div>
          {creditMessage && <div className="admin-feedback" role="status">{creditMessage}</div>}
          <div className="admin-log-table">
            <div className="admin-log-head"><span>学生</span><span>累计发放</span><span>已扣费</span><span>任务预留</span><span>可用余额</span></div>
            <div>
              <span>{studentId ? studentLabel : "请选择学生"}</span>
              <span>{credits?.granted ?? 0}</span>
              <span>{credits?.spent ?? 0}</span>
              <span>{credits?.reserved ?? 0}</span>
              <span style={{ fontWeight: 800, color: (credits?.balance ?? 0) > 0 ? "#1f8a4c" : "#475569" }}>{credits?.balance ?? 0}</span>
            </div>
          </div>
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
          <div className="admin-log-table">
            <div className="admin-log-head"><span>时间</span><span>类型</span><span>备注</span><span>金额</span><span>操作</span></div>
            {entries.length === 0 && <div><span>—</span><span>暂无流水</span><span>{entryScopeId ? "该作用域还没有积分流水" : "请先选择学生或填写作用域标识"}</span><span>0</span><span /></div>}
            {entries.map((entry) => {
              const refundable = entry.kind === "charge" ? Math.abs(entry.amount) - entry.refunded : 0;
              return (
                <div key={entry.entryId}>
                  <span>{formatEntryTime(entry.createdAt)}</span>
                  <span>{entryKindLabel(entry.kind)}</span>
                  <span>{entry.note || (entry.reference ? `关联 ${entry.reference}` : "—")}</span>
                  <span style={entryAmountStyle(entry.amount)}>{entry.amount > 0 ? `+${entry.amount}` : String(entry.amount)}</span>
                  <span>
                    {entry.kind === "charge" && refundable > 0
                      ? <button type="button" className="admin-button--quiet" disabled={busy} onClick={() => openRefund(entry)}>退款</button>
                      : <small>{entry.kind === "charge" ? "已全额退" : "不可退款"}</small>}
                  </span>
                </div>
              );
            })}
          </div>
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
          <div className="admin-log-table">
            <div className="admin-log-head"><span>名称</span><span>人数</span><span>已扣</span><span>已退</span><span>净额</span></div>
            {report && report.rows.length === 0 && <div><span>—</span><span>0</span><span>0</span><span>0</span><span>0</span></div>}
            {(report?.rows ?? []).map((row) => {
              const basisNote = reportRowBasisNote(row);
              return (
                <div key={row.key}>
                  <span>{row.name}{basisNote ? <small style={{ color: "#94a3b8" }}>{basisNote}</small> : null}</span>
                  <span>{formatCreditAmount(row.count)}</span>
                  <span>{formatCreditAmount(row.charged)}</span>
                  <span>{formatCreditAmount(row.refunded)}</span>
                  <span style={{ fontWeight: 800, color: "#475569" }}>{formatCreditAmount(row.net)}</span>
                </div>
              );
            })}
            <div>
              <span><strong>合计</strong></span>
              <span>{formatCreditAmount(reportHeadcount)}</span>
              <span>{formatCreditAmount(reportTotals.charged)}</span>
              <span>{formatCreditAmount(reportTotals.refunded)}</span>
              <span style={{ fontWeight: 800, color: "#475569" }}>{formatCreditAmount(reportTotals.net)}</span>
            </div>
          </div>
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
            </AdminToolbar>
          }
        >
          <div className="admin-log-table">
            <div className="admin-log-head"><span>能力</span><span>额度上限</span><span>已使用</span><span>任务预留</span><span>操作</span></div>
            {allMetrics.map((metric) => {
              const item = metricMap.get(metric);
              return (
                <div key={metric}>
                  <span>{metricLabels[metric]}</span>
                  <span><input aria-label={`${metric} limit`} type="number" min="0" value={drafts[metric] ?? ""} onChange={(event) => setDrafts((value) => ({ ...value, [metric]: event.target.value }))} /></span>
                  <span>{item?.used ?? 0}</span>
                  <span>{item?.reserved ?? 0}</span>
                  <span>
                    <button type="button" onClick={() => void save(metric)}>保存</button>
                    <small>剩余 {Math.max(0, Number(drafts[metric] ?? 0) - (item?.used ?? 0) - (item?.reserved ?? 0))}</small>
                  </span>
                </div>
              );
            })}
          </div>
        </AdminSection>

        <AdminSection title="模型调用汇总" description="用于观察失败、降级和调用量，不显示密钥内容。">
          <div className="admin-log-table">
            <div className="admin-log-head"><span>模型配置</span><span>能力</span><span>结果</span><span>次数</span><span /></div>
            {calls.map((call, index) => (
              <div key={`${call.providerId}-${index}`}>
                <span>{call.providerId}</span>
                <span>{call.capability}</span>
                <span className={call.outcome === "succeeded" ? "log-success" : "log-warning"}>{call.outcome}</span>
                <span>{call.count}</span>
                <span />
              </div>
            ))}
          </div>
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
      </AdminPageLayout>
    
  );
}
