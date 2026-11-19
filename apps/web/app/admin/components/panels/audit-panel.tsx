"use client";

import { useEffect, useState } from "react";

import { AdminSection } from "../admin-page-layout";
import { DataTable, type DataTableColumn } from "../data-table";
import { AuditRecord, currentSession, exportAuditRecords, listAuditRecords, platformReadiness } from "../../../../src/api-client";

/** 审计记录里的时间一律按中文习惯展示，避免出现 10/8/2026, 10:41:43 PM。 */
function formatTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN", { hour12: false });
}

/** 单次取多少条；接口上限 200，这里取 100 保持首屏轻。 */
const AUDIT_PAGE = 100;

export function AuditPanel() {
  const [records, setRecords] = useState<AuditRecord[]>([]);
  const [status, setStatus] = useState("正在检查平台运行状态…");
  const [recordsLoading, setRecordsLoading] = useState(true);
  const [recordsError, setRecordsError] = useState("");
  /** 上一批是否取满：取满说明后面还有，才显示「加载更多」。 */
  const [hasMore, setHasMore] = useState(false);

  /**
   * ``append = false`` 是重新从头取；``true`` 是在已有列表后面接着取。
   * 原先只取前 100 条却显示「N 条记录」，看起来像全部，实际上更早的记录谁都看不到。
   */
  const loadRecords = async (append = false) => {
    const session = currentSession();
    if (!session) { setRecordsLoading(false); return; }
    setRecordsLoading(true);
    setRecordsError("");
    try {
      const offset = append ? records.length : 0;
      const batch = await listAuditRecords(session.accessToken, { offset, limit: AUDIT_PAGE });
      setRecords((current) => append ? [...current, ...batch] : batch);
      setHasMore(batch.length >= AUDIT_PAGE);
    } catch (error) {
      setRecordsError(error instanceof Error ? error.message : "暂时无法读取审计记录。");
    } finally {
      setRecordsLoading(false);
    }
  };

  useEffect(() => {
    void platformReadiness().then(() => setStatus("平台存储运行正常，自动备份每天执行一次。"))
      .catch((error) => setStatus(error instanceof Error ? error.message : "平台存储检查失败"));
    void loadRecords();
    // 首帧取一次即可，后续翻页由按钮触发。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function exportRecords() {
    const session = currentSession();
    if (!session) return setStatus("请先登录管理员账号。");
    try {
      const blob = await exportAuditRecords(session.accessToken);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "audit-records.csv";
      link.click();
      URL.revokeObjectURL(url);
    } catch { setStatus("导出审计记录失败。"); }
  }

  const columns: Array<DataTableColumn<AuditRecord>> = [
    { key: "time", header: "时间", size: "minmax(0,1.1fr)", render: (row) => formatTime(row.created_at) },
    { key: "actor", header: "操作者", size: "minmax(0,1.1fr)", render: (row) => row.actor_id },
    { key: "action", header: "操作", size: "minmax(0,1.2fr)", render: (row) => row.action },
    {
      key: "target",
      header: "对象",
      size: "minmax(0,1.6fr)",
      render: (row) => (
        <span>
          {row.target_type}
          <small style={{ display: "block", color: "var(--adm-label-2)", fontSize: 11, marginTop: 2, wordBreak: "break-all" }}>
            {row.target_id}
          </small>
        </span>
      ),
    },
  ];

  return (
    <>
      <AdminSection
        title="运行保障"
        description="SQLite、课件与生成作品共用持久化数据卷。"
        toolbar={<span className="status-chip status-chip--good">● 已启用每日备份</span>}
      >
        <div className="settings-note">{status}</div>
      </AdminSection>

      <AdminSection
        title="管理员操作记录"
        description={`已加载 ${records.length} 条${hasMore ? "（还有更早的记录，点「加载更多」）" : "，已到底"}。模型配置、权限和关键资源修改都会显示在这里。`}
        toolbar={<>
          {hasMore && <button className="admin-secondary-button" type="button" disabled={recordsLoading} onClick={() => void loadRecords(true)}>{recordsLoading ? "读取中…" : "加载更多"}</button>}
          <button className="admin-primary-button" type="button" onClick={() => void exportRecords()}>导出全部 CSV</button>
        </>}
      >
        {recordsError && (
          <div className="admin-feedback admin-feedback--danger" role="alert">
            读取失败：{recordsError}
            <button className="admin-button--quiet" type="button" onClick={() => void loadRecords()}>重试</button>
          </div>
        )}
        <DataTable
          rows={records}
          columns={columns}
          rowKey={(row) => `${row.record_id}-${row.created_at}`}
          loading={recordsLoading}
          loadingText="正在读取审计记录…"
          rowActionsLabel="管理员操作记录"
          empty={<><strong>暂无记录</strong><span>管理员改动模型配置、权限或资源后会出现在这里。</span></>}
        />
      </AdminSection>
    </>
  );
}
