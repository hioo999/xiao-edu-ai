"use client";

import { useEffect, useMemo, useState } from "react";
import { Plus } from "lucide-react";

import { AdminPageLayout, AdminSection } from "../components/admin-page-layout";
import { DataTable, type DataTableColumn } from "../components/data-table";
import { Drawer, useAdminToast, useConfirm } from "../components/admin-ui-kit";
import { currentSession, deleteAgent, listAgents, ManagedAgent, saveAgent } from "../../../src/api-client";

// 「输出形式」不是另一套生成流程，它只是追在提示词后面的一段交付要求：
// 文字 / 网页 / 画面描述 / 视频脚本 / 歌词，全部以文字返回，由提示词决定内容。
const CAPABILITIES: Array<{ value: ManagedAgent["capability"]; label: string; hint: string }> = [
  { value: "text", label: "文字回答", hint: "作文、解题、讲解、问答应答。" },
  { value: "html", label: "网页代码", hint: "返回可以直接打开的单文件网页或小游戏。" },
  { value: "image", label: "画面描述", hint: "返回可直接拿去 AI 绘图的画面描述，不生成图片。" },
  { value: "video", label: "视频脚本", hint: "返回分镜脚本，不生成视频。" },
  { value: "music", label: "歌词", hint: "返回完整歌词，不生成音频。" },
];

const CAPABILITY_LABEL = Object.fromEntries(CAPABILITIES.map((item) => [item.value, item.label])) as Record<ManagedAgent["capability"], string>;

const PROMPT_PLACEHOLDER = "例：你是小学语文老师，只写记叙文。先问清题目和字数，再列三段式提纲，然后写 400 字以内的正文，最后给两条修改建议。语言要适合三到六年级。";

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
  const [icon, setIcon] = useState("🤖");
  const [description, setDescription] = useState("");
  const [instructions, setInstructions] = useState("");
  const [capability, setCapability] = useState<ManagedAgent["capability"]>("text");
  const [gradeRange, setGradeRange] = useState("3-6");
  const [sortOrder, setSortOrder] = useState(100);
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
    setAgentId(""); setName(""); setIcon("🤖"); setDescription(""); setInstructions("");
    setCapability("text"); setGradeRange("3-6"); setSortOrder(100); setPublished(false);
    setFormOpen(true);
    setStatus("");
  }

  function openEdit(agent: ManagedAgent) {
    setAgentId(agent.agentId); setName(agent.name); setIcon(agent.icon || "🤖");
    setDescription(agent.description ?? ""); setInstructions(agent.instructions ?? "");
    setCapability(agent.capability); setGradeRange(agent.gradeRange);
    setSortOrder(agent.sortOrder ?? 100); setPublished(agent.published);
    setFormOpen(true);
    setStatus("");
  }

  async function submit() {
    const session = currentSession();
    if (!session) return;
    if (!agentId.trim() || !name.trim()) return setStatus("智能体标识和名称都不能为空。");
    if (!instructions.trim()) return setStatus("提示词不能为空 —— 智能体能做什么，完全由这段提示词决定。");
    setSaving(true);
    try {
      await saveAgent(session.accessToken, {
        agentId: agentId.trim(), name: name.trim(), capability, gradeRange: gradeRange.trim() || "3-6",
        published, description: description.trim(), icon: icon.trim() || "🤖", sortOrder,
        instructions: instructions.trim(),
      });
      await load();
      setFormOpen(false);
      toast.show(published ? "智能体已保存并发布，学生端立即可用" : "智能体已保存为草稿，发布后学生才看得到");
    } catch (error) {
      setStatus(error instanceof Error && /[\u4e00-\u9fff]/.test(error.message) ? error.message : "保存失败：标识只能使用小写字母、数字和连字符，例如 essay-coach。");
    } finally {
      setSaving(false);
    }
  }

  async function toggle(agent: ManagedAgent) {
    const session = currentSession();
    if (!session) return;
    try {
      await saveAgent(session.accessToken, { ...agent, instructions: agent.instructions ?? "", published: !agent.published });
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
      description: "删除后学生端不再可见，已产生的对话不受影响。内置智能体不允许删除，可改为下线。",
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
      header: "智能体",
      size: "minmax(0,1.4fr)",
      render: (row) => (
        <span>
          <strong style={{ fontWeight: 500 }}><span aria-hidden="true" style={{ marginRight: 6 }}>{row.icon || "🤖"}</span>{row.name}</strong>
          <small style={{ display: "block", color: "var(--adm-label-2)", fontSize: 12, marginTop: 2 }}>{row.agentId}</small>
        </span>
      ),
    },
    { key: "capability", header: "输出形式", size: "96px", render: (row) => CAPABILITY_LABEL[row.capability] ?? row.capability },
    {
      key: "instructions",
      header: "提示词",
      size: "minmax(0,2fr)",
      render: (row) => (
        <span title={row.instructions || "（未填写，学生端无法使用）"} style={{ display: "block", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", color: row.instructions ? "var(--adm-label-2)" : "var(--adm-danger, #b42318)", fontSize: 12 }}>
          {row.instructions ? row.instructions.slice(0, 46) + (row.instructions.length > 46 ? "…" : "") : "未填写提示词"}
        </span>
      ),
    },
    { key: "grade", header: "年级", size: "72px", render: (row) => `${row.gradeRange}` },
    {
      key: "state",
      header: "状态",
      size: "88px",
      render: (row) => (
        <span className={`status-chip ${row.published ? "status-chip--good" : "status-chip--muted"}`}>
          {row.published ? "已发布" : "草稿"}
        </span>
      ),
    },
    {
      key: "actions",
      header: "操作",
      size: "190px",
      end: true,
      render: (row) => (
        <>
          <button type="button" onClick={() => openEdit(row)}>编辑</button>
          <button type="button" onClick={() => void toggle(row)}>{row.published ? "下线" : "发布"}</button>
          <button type="button" className="is-danger" onClick={() => remove(row)}>删除</button>
        </>
      ),
    },
  ];

  const currentCapability = CAPABILITIES.find((item) => item.value === capability);

  return (
    <>
      <AdminPageLayout
        eyebrow="AGENTS & TOOLS"
        title="智能体"
        description="在这里只写一段提示词，就得到一个智能体：写作文、算术、画面描述……学生点开就能用。模型在「AI 能力中心」配置，这里决定它是什么、怎么答。"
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
          title="智能体清单"
          description={`${agents.length} 个智能体 · ${agents.filter((item) => item.published).length} 个已发布。草稿状态学生看不到。`}
          toolbar={
            <select
              className="admin-toolbar__select"
              value={capabilityFilter}
              onChange={(event) => setCapabilityFilter(event.target.value as "all" | ManagedAgent["capability"])}
              aria-label="按输出形式筛选"
            >
              <option value="all">全部形式</option>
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
            rowActionsLabel="智能体清单"
            empty={
              <>
                <strong>{agents.length === 0 ? "还没有智能体" : "没有匹配的智能体"}</strong>
                <span>{agents.length === 0 ? "点右上角「新建智能体」，写一段提示词就能创建，比如「写作文智能体」「算术小教练」。" : "换一个输出形式试试。"}</span>
              </>
            }
          />
        </AdminSection>
      </AdminPageLayout>

      <Drawer
        open={formOpen}
        title={agents.some((item) => item.agentId === agentId) ? "编辑智能体" : "新建智能体"}
        description="提示词决定这个智能体的身份、范围和输出格式；留空则学生端无法使用。"
        onClose={() => { if (!saving) setFormOpen(false); }}
        footer={
          <>
            <button className="admin-secondary-button" type="button" disabled={saving} onClick={() => setFormOpen(false)}>取消</button>
            <button className="admin-primary-button" type="button" disabled={saving || !agentId.trim() || !name.trim() || !instructions.trim()} onClick={() => void submit()}>
              {saving ? "保存中…" : "保存智能体"}
            </button>
          </>
        }
      >
        <label>
          智能体标识
          <input value={agentId} onChange={(event) => setAgentId(event.target.value)} placeholder="essay-coach" autoFocus />
          <small>小写字母、数字和连字符，创建后学生端链接靠它定位，不建议再改。</small>
        </label>
        <label>
          显示名称
          <input value={name} onChange={(event) => setName(event.target.value)} placeholder="写作文智能体" maxLength={80} />
        </label>
        <label>
          图标
          <input value={icon} onChange={(event) => setIcon(event.target.value)} placeholder="✍️" maxLength={8} />
        </label>
        <label>
          提示词（决定智能体会什么）
          <textarea
            value={instructions}
            onChange={(event) => setInstructions(event.target.value)}
            placeholder={PROMPT_PLACEHOLDER}
            rows={9}
            maxLength={4000}
            style={{ resize: "vertical", lineHeight: 1.7 }}
          />
          <small>{instructions.trim().length} / 4000 字。写清身份、步骤和输出格式，效果比一句话更稳。</small>
        </label>
        <label>
          简介（学生端卡片上的一句话）
          <input value={description} onChange={(event) => setDescription(event.target.value)} placeholder="从提纲到成稿，带你写完一篇作文。" maxLength={200} />
        </label>
        <label>
          输出形式
          <select value={capability} onChange={(event) => setCapability(event.target.value as ManagedAgent["capability"])}>
            {CAPABILITIES.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
          </select>
          <small>{currentCapability?.hint}</small>
        </label>
        <label>
          适用年级
          <input value={gradeRange} onChange={(event) => setGradeRange(event.target.value)} placeholder="3-6" />
        </label>
        <label>
          排序（数字小的排前面）
          <input type="number" min={0} max={9999} value={sortOrder} onChange={(event) => setSortOrder(Number(event.target.value))} />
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
    </>
  );
}
