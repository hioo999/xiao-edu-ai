"use client";

import { useEffect, useMemo, useState } from "react";
import { Plus } from "lucide-react";

import { AdminShell } from "../components/admin-shell";
import { AdminPageLayout, AdminSection } from "../components/admin-page-layout";
import { DataTable, type DataTableColumn } from "../components/data-table";
import { Drawer, useAdminToast, useConfirm } from "../components/admin-ui-kit";
import { currentSession, deleteAgent, listAgents, ManagedAgent, saveAgent } from "../../../src/api-client";

const CAPABILITIES: Array<{ value: ManagedAgent["capability"]; label: string }> = [
  { value: "text", label: "文字" },
  { value: "image", label: "图片" },
  { value: "video", label: "视频" },
  { value: "music", label: "音乐" },
  { value: "html", label: "网页" },
];

const CAPABILITY_LABEL = Object.fromEntries(CAPABILITIES.map((item) => [item.value, item.label])) as Record<ManagedAgent["capability"], string>;

export default function AgentsAdminPage() {
  const [agents, setAgents] = useState<ManagedAgent[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [status, setStatus] = useState("");
  const [capabilityFilter, setCapabilityFilter] = useState<"all" | ManagedAgent["capability"]>("all");
  const [formOpen, setFormOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [agentId, setAgentId] = useState("");
  const [name, setName] = useState("");
  const [capability, setCapability] = useState<ManagedAgent["capability"]>("text");
  const [gradeRange, setGradeRange] = useState("3-6");
  const [published, setPublished] = useState(false);
  const toast = useAdminToast();
  const confirm = useConfirm();

  async function load() {
    const session = currentSession();
    if (!session) { setLoading(false); return; }
    setLoading(true);
    setLoadError("");
    try {
      setAgents(await listAgents(session.accessToken));
    } catch (error) {
      setLoadError(error instanceof Error ? error.message : "无法读取智能体。");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void load(); }, []);

  const filtered = useMemo(
    () => capabilityFilter === "all" ? agents : agents.filter((item) => item.capability === capabilityFilter),
    [agents, capabilityFilter],
  );

  function openCreate() {
    setAgentId(""); setName(""); setCapability("text"); setGradeRange("3-6"); setPublished(false);
    setFormOpen(true);
    setStatus("");
  }

  async function submit() {
    const session = currentSession();
    if (!session) return;
    if (!agentId.trim() || !name.trim()) return setStatus("智能体标识和名称都不能为空。");
    setSaving(true);
    try {
      await saveAgent(session.accessToken, { agentId: agentId.trim(), name: name.trim(), capability, gradeRange: gradeRange.trim() || "3-6", published });
      await load();
      setFormOpen(false);
      toast.show("智能体已保存，发布后学生端将立即可见");
    } catch {
      setStatus("保存失败：标识只能使用小写字母、数字和连字符，例如 story-coach。");
    } finally {
      setSaving(false);
    }
  }

  async function toggle(agent: ManagedAgent) {
    const session = currentSession();
    if (!session) return;
    try {
      await saveAgent(session.accessToken, { ...agent, published: !agent.published });
      await load();
      toast.show(agent.published ? `「${agent.name}」已下线` : `「${agent.name}」已发布`);
    } catch {
      toast.show("更新发布状态失败", "error");
    }
  }

  function remove(agent: ManagedAgent) {
    const session = currentSession();
    if (!session) return;
    confirm.ask({
      title: `删除智能体「${agent.name}」？`,
      description: "删除后学生端不再可见，已产生的内容不受影响。内置智能体不允许删除，可改为下线。",
      confirmText: "删除智能体",
      destructive: true,
      run: async () => {
        try {
          await deleteAgent(session.accessToken, agent.agentId);
          await load();
          toast.show("智能体已删除");
        } catch {
          toast.show("内置智能体不能删除，请改用下线", "error");
        }
      },
    });
  }

  const columns: Array<DataTableColumn<ManagedAgent>> = [
    {
      key: "name",
      header: "名称",
      size: "minmax(0,1.6fr)",
      render: (row) => (
        <span>
          <strong style={{ fontWeight: 500 }}>{row.name}</strong>
          <small style={{ display: "block", color: "var(--adm-label-2)", fontSize: 11, marginTop: 2 }}>{row.agentId}</small>
        </span>
      ),
    },
    { key: "capability", header: "创作能力", size: "100px", render: (row) => CAPABILITY_LABEL[row.capability] ?? row.capability },
    { key: "grade", header: "适用年级", size: "96px", render: (row) => `${row.gradeRange} 年级` },
    {
      key: "state",
      header: "状态",
      size: "96px",
      render: (row) => (
        <span className={`status-chip ${row.published ? "status-chip--good" : "status-chip--muted"}`}>
          {row.published ? "已发布" : "草稿"}
        </span>
      ),
    },
    {
      key: "actions",
      header: "操作",
      size: "148px",
      end: true,
      render: (row) => (
        <>
          <button type="button" onClick={() => void toggle(row)}>{row.published ? "下线" : "发布"}</button>
          <button type="button" className="is-danger" onClick={() => remove(row)}>删除</button>
        </>
      ),
    },
  ];

  return (
    <AdminShell active="/admin/agents">
      <AdminPageLayout
        eyebrow="AGENTS & TOOLS"
        title="智能体"
        description="管理学生可直接选择的 AI 伙伴。模型与供应商在「AI 能力中心」配置，这里只决定学生看到哪些伙伴。"
        actions={
          <button className="admin-primary-button" type="button" onClick={openCreate}>
            <Plus size={14} aria-hidden="true" /> 新建智能体
          </button>
        }
      >
        {status && <div className="admin-feedback" role="status">{status}</div>}
        {loadError && (
          <div className="admin-feedback" role="alert">
            {loadError}
            <button className="admin-button--quiet" type="button" onClick={() => void load()}>重试</button>
          </div>
        )}

        <AdminSection
          title="AI 伙伴清单"
          description={`${agents.length} 个智能体 · ${agents.filter((item) => item.published).length} 个已发布。草稿状态学生看不到。`}
          toolbar={
            <select
              className="admin-toolbar__select"
              value={capabilityFilter}
              onChange={(event) => setCapabilityFilter(event.target.value as "all" | ManagedAgent["capability"])}
              aria-label="按创作能力筛选"
            >
              <option value="all">全部能力</option>
              {CAPABILITIES.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
            </select>
          }
        >
          <DataTable
            rows={filtered}
            columns={columns}
            rowKey={(row) => row.agentId}
            loading={loading}
            loadingText="正在读取智能体…"
            rowActionsLabel="AI 伙伴清单"
            empty={
              <>
                <strong>{agents.length === 0 ? "还没有智能体" : "没有匹配的智能体"}</strong>
                <span>{agents.length === 0 ? "点右上角「新建智能体」，先保存草稿再用「发布」开放给学生。" : "换一个创作能力试试。"}</span>
              </>
            }
          />
        </AdminSection>
      </AdminPageLayout>

      <Drawer
        open={formOpen}
        title="新建智能体"
        description="用清晰的能力范围和年级约束，避免学生选择到不适合的伙伴。"
        onClose={() => { if (!saving) setFormOpen(false); }}
        footer={
          <>
            <button className="admin-secondary-button" type="button" disabled={saving} onClick={() => setFormOpen(false)}>取消</button>
            <button className="admin-primary-button" type="button" disabled={saving || !agentId.trim() || !name.trim()} onClick={() => void submit()}>
              {saving ? "保存中…" : "保存智能体"}
            </button>
          </>
        }
      >
        <label>
          智能体标识
          <input value={agentId} onChange={(event) => setAgentId(event.target.value)} placeholder="story-coach" autoFocus />
        </label>
        <label>
          显示名称
          <input value={name} onChange={(event) => setName(event.target.value)} placeholder="故事小导演" />
        </label>
        <label>
          创作能力
          <select value={capability} onChange={(event) => setCapability(event.target.value as ManagedAgent["capability"])}>
            {CAPABILITIES.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
          </select>
        </label>
        <label>
          适用年级
          <input value={gradeRange} onChange={(event) => setGradeRange(event.target.value)} placeholder="3-6" />
        </label>
        <label>
          学生端可见性
          <select value={published ? "yes" : "no"} onChange={(event) => setPublished(event.target.value === "yes")}>
            <option value="no">先保存为草稿</option>
            <option value="yes">立即发布</option>
          </select>
        </label>
      </Drawer>

      {confirm.node}
      {toast.node}
    </AdminShell>
  );
}
