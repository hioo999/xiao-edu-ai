"use client";

import { useEffect, useState } from "react";

import { AdminSection, AdminToolbar } from "../admin-page-layout";
import { DataTable, type DataTableColumn } from "../data-table";
import {
  agentReadiness,
  AgentReadiness,
  currentSession,
  DeadLetterJob,
  listDeadLetters,
  listMediaOperations,
  MediaOperation,
  mediaWorkerReadiness,
  platformReadiness,
  retryDeadLetter,
} from "../../../../src/api-client";

type AgentCheck = AgentReadiness["checks"][number];

export function OperationsPanel() {
  const [storage, setStorage] = useState("正在检查…");
  const [agents, setAgents] = useState("正在检查…");
  const [agentChecks, setAgentChecks] = useState<AgentReadiness["checks"]>([]);
  const [worker, setWorker] = useState("正在检查…");
  const [jobs, setJobs] = useState<MediaOperation[]>([]);
  const [deadLetters, setDeadLetters] = useState<DeadLetterJob[]>([]);
  const [status, setStatus] = useState("");

  async function refresh() {
    const session = currentSession();
    void platformReadiness().then((ready) => setStorage(ready.storage === "ok" ? "正常" : ready.storage)).catch(() => setStorage("异常"));
    void agentReadiness().then((ready) => {
      setAgents(ready.mode === "gateway" ? "Gateway 模式（可用）" : ready.ready ? "AgentScope 已就绪" : ready.reason);
      setAgentChecks(ready.checks);
    }).catch(() => { setAgents("未配置"); setAgentChecks([]); });
    void mediaWorkerReadiness().then((ready) => setWorker(ready.workerReady ? "运行中" : ready.reason ?? "未运行")).catch(() => setWorker("未配置"));
    if (session) {
      try { setJobs(await listMediaOperations(session.accessToken, {})); } catch { setJobs([]); }
      try { setDeadLetters(await listDeadLetters(session.accessToken)); } catch { setDeadLetters([]); }
    }
  }

  useEffect(() => { void refresh(); }, []);

  async function retry(jobId: string) {
    const session = currentSession();
    if (!session) return setStatus("请先登录管理员账号。");
    try {
      await retryDeadLetter(session.accessToken, jobId);
      setStatus(`任务 ${jobId} 已重新入队。`);
      await refresh();
    } catch {
      setStatus("重试失败任务失败。");
    }
  }

  const checkColumns: Array<DataTableColumn<AgentCheck>> = [
    { key: "id", header: "AgentScope 预检项", size: "minmax(0,0.9fr)", render: (row) => row.id },
    {
      key: "ready",
      header: "状态",
      size: "minmax(0,0.7fr)",
      render: (row) => <span className={row.ready ? "admin-status--ok" : "admin-status--warn"}>{row.ready ? "已就绪" : "待配置"}</span>,
    },
    { key: "detail", header: "说明", size: "minmax(0,2fr)", render: (row) => row.detail },
  ];

  const jobColumns: Array<DataTableColumn<MediaOperation>> = [
    { key: "job", header: "任务", size: "minmax(0,1.6fr)", render: (row) => row.jobId },
    { key: "kind", header: "类型", size: "minmax(0,0.8fr)", render: (row) => row.kind },
    {
      key: "state",
      header: "状态",
      size: "minmax(0,1fr)",
      render: (row) => (
        <span className={row.state === "succeeded" ? "admin-status--ok" : row.state === "failed" ? "admin-status--danger" : undefined}>
          {row.state}
        </span>
      ),
    },
    { key: "progress", header: "进度", size: "minmax(0,0.6fr)", render: (row) => row.progress },
    { key: "error", header: "失败信息", size: "minmax(0,1.6fr)", render: (row) => row.error ?? "—" },
  ];

  const deadLetterColumns: Array<DataTableColumn<DeadLetterJob>> = [
    { key: "job", header: "任务", size: "minmax(0,1.6fr)", render: (row) => row.jobId },
    { key: "kind", header: "类型", size: "minmax(0,0.8fr)", render: (row) => row.kind },
    { key: "state", header: "状态", size: "minmax(0,1fr)", render: (row) => <span className="admin-status--danger">{row.state}</span> },
    { key: "error", header: "失败信息", size: "minmax(0,1.6fr)", render: (row) => row.error ?? "—" },
    {
      key: "actions",
      header: "操作",
      size: "auto",
      render: (row) => <button type="button" onClick={() => void retry(row.jobId)}>重试</button>,
    },
  ];

  return (
    <>
      <AdminSection
        title="运行保障"
        description="生产环境依赖 SQLite 数据卷与外部 AI 服务。"
        toolbar={
          <AdminToolbar>
            <button className="admin-primary-button" type="button" onClick={() => void refresh()}>刷新状态</button>
            <span className="status-chip status-chip--good">● 每日备份已启用</span>
          </AdminToolbar>
        }
      >
        <div className="settings-note">存储状态：{storage} · 智能体运行时：{agents} · 生成队列：{worker}</div>
        {agentChecks.length > 0 && (
          <DataTable
            rows={agentChecks}
            columns={checkColumns}
            rowKey={(row) => row.id}
            rowActionsLabel="AgentScope 预检项"
            empty={<><strong>暂无预检项</strong><span>智能体运行时未返回预检信息。</span></>}
          />
        )}
        {status && <div className="admin-feedback">{status}</div>}
      </AdminSection>

      <AdminSection title="生成任务" description="查看机构内图片、音乐、视频生成任务的最新状态。">
        <DataTable
          rows={jobs}
          columns={jobColumns}
          rowKey={(row) => row.jobId}
          rowActionsLabel="生成任务"
          empty={<><strong>暂无生成任务</strong><span>当前没有生成任务记录。</span></>}
        />
      </AdminSection>

      <AdminSection title="失败任务重试" description="Redis 队列启用后，可在此查看并重试进入死信队列的任务。">
        <DataTable
          rows={deadLetters}
          columns={deadLetterColumns}
          rowKey={(row) => row.jobId}
          rowActionsLabel="失败任务重试"
          empty={<><strong>暂无死信任务</strong><span>当前没有进入死信队列的任务。</span></>}
        />
      </AdminSection>
    </>
  );
}
