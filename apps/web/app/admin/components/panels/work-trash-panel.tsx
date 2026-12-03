"use client";

import { useEffect, useState } from "react";

import { AdminSection } from "../admin-page-layout";
import { DataTable, type DataTableColumn } from "../data-table";
import { useConfirm } from "../admin-ui-kit";
import {
  CreativeWork,
  currentSession,
  listTrashedWorks,
  purgeWork,
  restoreWork,
} from "../../../../src/api-client";

/** 回收站单批取多少件。接口上限 500，取 200 兼顾首屏与翻页次数。 */
const TRASH_PAGE = 200;

/**
 * 回收站独立面板。
 *
 * 原先它只挂在「批量导入」页的底部：管理员在作品库删掉一件作品后，
 * 回到作品库怎么都找不到恢复入口，等于 30 天保留期形同虚设。
 */
export function WorkTrashPanel({ onChanged }: { onChanged?: () => void }) {
  const [trashed, setTrashed] = useState<CreativeWork[]>([]);
  const [retentionDays, setRetentionDays] = useState(30);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const confirm = useConfirm();

  const refreshTrash = async (append = false) => {
    const session = currentSession();
    if (!session) { setLoading(false); return; }
    if (append) setLoadingMore(true);
    setError("");
    try {
      const trash = await listTrashedWorks(session.accessToken, { offset: append ? trashed.length : 0, limit: TRASH_PAGE });
      setTrashed((current) => append ? [...current, ...trash.works] : trash.works);
      setRetentionDays(trash.retentionDays);
      setHasMore(trash.works.length >= TRASH_PAGE);
    } catch (err) {
      setError(err instanceof Error ? err.message : "无法读取回收站。");
    } finally {
      setLoading(false);
      if (append) setLoadingMore(false);
    }
  };

  useEffect(() => { void refreshTrash(); }, []);

  function restore(work: CreativeWork) {
    const session = currentSession();
    if (!session) return;
    confirm.ask({
      title: `恢复「${work.title}」？`,
      description: "恢复后会回到作品列表，展厅与分享链接重新可见。",
      confirmText: "恢复作品",
      run: async () => {
        try {
          await restoreWork(session.accessToken, work.assetId);
          setTrashed((items) => items.filter((item) => item.assetId !== work.assetId));
          setStatus(`已恢复「${work.title}」，可以在作品列表里重新发布。`);
          onChanged?.();
        } catch { setStatus("恢复失败，请确认管理员权限。"); }
      },
    });
  }

  function purge(work: CreativeWork) {
    const session = currentSession();
    if (!session) return;
    confirm.ask({
      title: `彻底删除「${work.title}」？`,
      description: "作品文件、封面、部署记录、评论和分享链接都会被永久删除，回收站里也无法找回，只能依赖备份。仅平台管理员可以执行。",
      confirmText: "彻底删除",
      destructive: true,
      run: async () => {
        try {
          await purgeWork(session.accessToken, work.assetId);
          setTrashed((items) => items.filter((item) => item.assetId !== work.assetId));
          setStatus("作品已彻底删除。");
        } catch { setStatus("彻底删除失败，仅平台管理员可以执行。"); }
      },
    });
  }

  /** 已保留天数，用于提醒「超过保留期可以彻底删了」。 */
  function retainedDays(work: CreativeWork): number {
    if (!work.deletedAt) return 0;
    const elapsed = (Date.now() - new Date(work.deletedAt).getTime()) / 86_400_000;
    if (!Number.isFinite(elapsed)) return 0;
    return Math.min(Math.max(Math.floor(elapsed), 0), retentionDays);
  }

  const columns: Array<DataTableColumn<CreativeWork>> = [
    { key: "work", header: "作品", size: "minmax(0,2.4fr)", render: (work) => work.title },
    { key: "deletedAt", header: "删除时间", size: "minmax(0,1fr)", render: (work) => work.deletedAt ? new Date(work.deletedAt).toLocaleString("zh-CN") : "—" },
    { key: "deletedBy", header: "删除人", size: "minmax(0,1.2fr)", render: (work) => `${work.deletedBy || "—"}${work.deletedReason ? ` · ${work.deletedReason}` : ""}` },
    { key: "retention", header: "保留期", size: "minmax(0,1fr)", render: (work) => retainedDays(work) >= retentionDays ? `已超过 ${retentionDays} 天，可彻底删除` : `已保留 ${retainedDays(work)}/${retentionDays} 天` },
    {
      key: "actions",
      header: "操作",
      size: "128px",
      render: (work) => (
        <>
          <button type="button" onClick={() => restore(work)}>恢复</button>
          <button type="button" className="is-danger" onClick={() => purge(work)}>彻底删除</button>
        </>
      ),
    },
  ];

  return (
    <>
      <AdminSection
        title="回收站"
        description={`已删除的作品在这里保留 ${retentionDays} 天，期间可以随时恢复；超过保留期后建议彻底删除。${hasMore ? `已加载最近 ${trashed.length} 件，更早删的还在后面。` : ""}`}
        toolbar={<button className="admin-secondary-button" type="button" onClick={() => void refreshTrash()}>刷新</button>}
      >
        {error && <div className="admin-feedback admin-feedback--danger" role="alert">{error}</div>}
        {status && <div className="admin-feedback" role="status">{status}</div>}
        <DataTable
          rows={trashed}
          columns={columns}
          rowKey={(work) => work.assetId}
          pageSize={10}
          loading={loading}
          loadingText="正在读取回收站…"
          rowActionsLabel="回收站"
          empty={<><strong>回收站是空的</strong><span>在作品列表里删除的作品会先进这里，30 天内都能恢复。</span></>}
        />
        {hasMore && (
          <div className="admin-inline-actions" style={{ marginTop: 10 }}>
            <button className="admin-secondary-button" type="button" disabled={loadingMore} onClick={() => void refreshTrash(true)}>
              {loadingMore ? "读取中…" : "加载更多已删除作品"}
            </button>
            <small style={{ color: "var(--adm-label-2)" }}>回收站按删除时间倒序，30 天后由后台任务清理。</small>
          </div>
        )}
      </AdminSection>
      {confirm.node}
    </>
  );
}
