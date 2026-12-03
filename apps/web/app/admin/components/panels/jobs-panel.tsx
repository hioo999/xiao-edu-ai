"use client";

import { useEffect, useState } from "react";
import { AdminSection, AdminToolbar } from "../admin-page-layout";
import { DataTable, type DataTableColumn } from "../data-table";
import { currentSession, listMediaOperations, MediaOperation, retryMediaOperation } from "../../../../src/api-client";

const stateLabels: Record<string, string> = { queued: "排队中", retrying: "重试中", running: "生成中", succeeded: "已完成", failed: "失败", cancelled: "已取消" };
const kindLabels: Record<string, string> = { image: "图片", video: "视频", music: "音乐", voice: "语音" };

function stateClass(value: string): string | undefined {
  // 取消不标红：它不是故障，是账号不可用后主动止损，红字会让人以为系统坏了。
  if (value === "failed") return "admin-status--danger";
  if (value === "succeeded") return "admin-status--ok";
  if (value === "retrying") return "admin-status--warn";
  return undefined;
}

export function JobsPanel() {
  const [jobs, setJobs] = useState<MediaOperation[]>([]);
  const [state, setState] = useState("");
  const [kind, setKind] = useState("");
  const [status, setStatus] = useState("");

  async function refresh() {
    const session = currentSession();
    if (session) setJobs(await listMediaOperations(session.accessToken, { state: state || undefined, kind: kind || undefined }));
  }

  useEffect(() => { void refresh().catch((error) => setStatus(error instanceof Error ? error.message : "无法读取生成任务。")); }, [state, kind]);
  const jobCounts = { queued: jobs.filter((job) => job.state === "queued").length, retrying: jobs.filter((job) => job.state === "retrying").length, running: jobs.filter((job) => job.state === "running").length, failed: jobs.filter((job) => job.state === "failed").length, cancelled: jobs.filter((job) => job.state === "cancelled").length, succeeded: jobs.filter((job) => job.state === "succeeded").length };

  async function retry(job: MediaOperation) {
    const session = currentSession();
    if (!session) return;
    try {
      await retryMediaOperation(session.accessToken, job.jobId);
      setStatus(`任务 ${job.jobId} 已重新排队。`);
      await refresh();
    } catch (error) { setStatus(error instanceof Error ? error.message : "任务重试失败。"); }
  }

  const columns: Array<DataTableColumn<MediaOperation>> = [
    {
      key: "job",
      header: "任务",
      size: "minmax(0,1.8fr)",
      render: (row) => (<span>{row.jobId}{row.providerId ? <small>{` · ${row.providerId}`}</small> : ""}</span>),
    },
    {
      key: "kind",
      header: "类型 / 学生",
      size: "minmax(0,1.4fr)",
      render: (row) => (<span>{kindLabels[row.kind] ?? row.kind}<small>{` · ${row.ownerUserId}`}</small></span>),
    },
    {
      key: "state",
      header: "状态",
      size: "minmax(0,1.6fr)",
      render: (row) => (
        <span className={stateClass(row.state)}>
          {stateLabels[row.state] ?? row.state}
          {row.error && <small title={row.error}>{` · ${row.error}`}</small>}
        </span>
      ),
    },
    {
      key: "progress",
      header: "进度",
      size: "minmax(0,0.8fr)",
      render: (row) => (<span>{row.progress}%<small>{` · ${row.attempts} 次`}</small></span>),
    },
    {
      key: "actions",
      header: "操作",
      size: "72px",
      render: (row) => (
        <span>
          {(row.state === "failed" || row.state === "cancelled") && <button type="button" onClick={() => void retry(row)}>重新排队</button>}
          {row.assetId && <a href={`/works/${encodeURIComponent(row.assetId)}`}>查看作品</a>}
        </span>
      ),
    },
  ];

  return (
    <>
      {status && <div className="admin-feedback" role="status">{status}</div>}
      <div className="admin-metrics admin-metrics--triple">
        <article><span>排队中</span><strong>{jobCounts.queued}</strong><p>等待媒体 Worker 领取</p></article>
        <article><span>重试中</span><strong>{jobCounts.retrying}</strong><p>{jobCounts.retrying ? "失败后等待下一轮" : "暂无重试任务"}</p></article>
        <article><span>生成中</span><strong>{jobCounts.running}</strong><p>Worker 持续更新进度</p></article>
        <article>
          <span>失败待处理</span>
          <strong>{jobCounts.failed}</strong>
          <p>{jobCounts.failed ? <span className="admin-status--danger">需要手动重新排队</span> : "暂无失败任务"}</p>
        </article>
        <article>
          <span>已取消</span>
          <strong>{jobCounts.cancelled}</strong>
          <p>{jobCounts.cancelled ? "账号不可用，积分已退" : "没有取消的任务"}</p>
        </article>
        <article>
          <span>已完成</span>
          <strong>{jobCounts.succeeded}</strong>
          <p><span className="admin-status--ok">产物已生成</span></p>
        </article>
      </div>
      <AdminSection
        title="任务队列"
        description="失败任务可以重新排队；正在处理的任务由媒体 Worker 持续更新。"
        toolbar={
          <AdminToolbar>
            <label>状态<select aria-label="任务状态" value={state} onChange={(event) => setState(event.target.value)}><option value="">全部状态</option><option value="queued">排队中</option><option value="retrying">重试中</option><option value="running">生成中</option><option value="succeeded">已完成</option><option value="failed">失败</option><option value="cancelled">已取消</option></select></label>
            <label>类型<select aria-label="任务类型" value={kind} onChange={(event) => setKind(event.target.value)}><option value="">全部类型</option><option value="image">图片</option><option value="video">视频</option><option value="music">音乐</option><option value="voice">语音</option></select></label>
            <button className="admin-button--quiet" type="button" onClick={() => void refresh()}>刷新任务</button>
          </AdminToolbar>
        }
      >
        <DataTable
          rows={jobs}
          columns={columns}
          rowKey={(row) => row.jobId}
          rowActionsLabel="生成任务"
          empty={<><strong>暂无生成任务</strong><span>当前筛选条件下没有生成任务。</span></>}
        />
      </AdminSection>
    </>
  );
}
