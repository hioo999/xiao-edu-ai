"use client";

import { useEffect, useMemo, useRef, useState } from "react";

import { AdminPageLayout, AdminSection } from "../components/admin-page-layout";
import { DataTable, type DataTableColumn } from "../components/data-table";
import { Drawer, Tabs, useAdminToast, useConfirm } from "../components/admin-ui-kit";
import { useTabFromQuery } from "../components/use-query-tab";
import {
  currentSession,
  deleteInspirationCase,
  importInspirationCase,
  inspirationAttachmentUrl,
  listManageableInspirationCases,
  updateInspirationCase,
  type InspirationCase,
} from "../../../src/api-client";

const CAPABILITIES: Array<{ value: InspirationCase["capability"]; label: string }> = [
  { value: "html", label: "网页" },
  { value: "text", label: "文字" },
  { value: "image", label: "图片" },
  { value: "music", label: "音乐" },
  { value: "video", label: "视频" },
];
const CAPABILITY_LABEL = Object.fromEntries(CAPABILITIES.map((item) => [item.value, item.label])) as Record<InspirationCase["capability"], string>;
const DIFFICULTIES = ["入门", "进阶", "挑战"];
const GRADES = [1, 2, 3, 4, 5, 6, 7, 8, 9];
const PLATFORM_SCOPE = "*";

type CaseDraft = {
  title: string;
  prompt: string;
  capability: InspirationCase["capability"];
  gradeMin: number;
  gradeMax: number;
  difficulty: string;
  durationMinutes: number;
  interests: string;
};

const EMPTY_DRAFT: CaseDraft = { title: "", prompt: "", capability: "html", gradeMin: 3, gradeMax: 6, difficulty: "入门", durationMinutes: 20, interests: "创意" };

function splitInterests(value: string): string[] {
  return value.split(/[,，]/).map((item) => item.trim()).filter(Boolean);
}

export default function InspirationAdminPage() {
  const [tab, setTab] = useState<"list" | "create">("list");
  useTabFromQuery<"list" | "create">(["list", "create"] as const, setTab, "list");
  const [draft, setDraft] = useState<CaseDraft>(EMPTY_DRAFT);
  const [cases, setCases] = useState<InspirationCase[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState<InspirationCase | null>(null);
  const [editDraft, setEditDraft] = useState<CaseDraft>(EMPTY_DRAFT);
  const [editBusy, setEditBusy] = useState(false);
  const [editError, setEditError] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);
  const toast = useAdminToast();
  const confirm = useConfirm();

  async function refresh() {
    const session = currentSession();
    if (!session) { setLoading(false); return; }
    setError("");
    try {
      setCases(await listManageableInspirationCases(session.accessToken));
    } catch (err) {
      setError(err instanceof Error ? err.message : "无法读取灵感卡列表。");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void refresh(); }, []);

  const filtered = useMemo(() => {
    const keyword = search.trim();
    if (!keyword) return cases;
    return cases.filter((item) => item.title.includes(keyword) || item.caseId.includes(keyword) || item.interests.some((tag) => tag.includes(keyword)));
  }, [cases, search]);

  function resetDraft() {
    setDraft(EMPTY_DRAFT);
    if (fileRef.current) fileRef.current.value = "";
  }

  async function submit() {
    const session = currentSession();
    if (!session) return;
    if (!draft.title.trim() || !draft.prompt.trim()) return setStatus("请填写灵感标题和给学生的提示词。");
    if (draft.gradeMin > draft.gradeMax) return setStatus("年级下限不能大于上限。");
    setBusy(true);
    setStatus("");
    try {
      await importInspirationCase(session.accessToken, {
        title: draft.title,
        prompt: draft.prompt,
        capability: draft.capability,
        gradeMin: draft.gradeMin,
        gradeMax: draft.gradeMax,
        difficulty: draft.difficulty,
        durationMinutes: draft.durationMinutes,
        interests: draft.interests,
        file: fileRef.current?.files?.[0],
      });
      resetDraft();
      await refresh();
      setTab("list");
      toast.show("灵感卡已发布，学生现在可以收藏并开始创作");
    } catch {
      setStatus("灵感素材上传失败，请检查登录状态和文件大小。");
    } finally {
      setBusy(false);
    }
  }

  function openEditor(item: InspirationCase) {
    setEditDraft({
      title: item.title,
      prompt: item.prompt,
      capability: item.capability,
      gradeMin: item.gradeRange[0] ?? 3,
      gradeMax: item.gradeRange[1] ?? 6,
      difficulty: item.difficulty,
      durationMinutes: item.durationMinutes,
      interests: item.interests.join(","),
    });
    setEditError("");
    setEditing(item);
  }

  async function saveEdit() {
    const session = currentSession();
    if (!session || !editing) return;
    if (!editDraft.title.trim() || !editDraft.prompt.trim()) return setEditError("标题和提示词都不能空着。");
    if (editDraft.gradeMin > editDraft.gradeMax) return setEditError("年级下限不能大于上限。");
    setEditBusy(true);
    setEditError("");
    try {
      const saved = await updateInspirationCase(session.accessToken, editing.caseId, {
        title: editDraft.title.trim(),
        prompt: editDraft.prompt.trim(),
        capability: editDraft.capability,
        gradeMin: editDraft.gradeMin,
        gradeMax: editDraft.gradeMax,
        difficulty: editDraft.difficulty,
        durationMinutes: editDraft.durationMinutes,
        interests: splitInterests(editDraft.interests),
      });
      setCases((items) => items.map((item) => item.caseId === saved.caseId ? saved : item));
      setEditing(null);
      toast.show("灵感卡已更新，学生端立即生效");
    } catch (err) {
      setEditError(err instanceof Error ? err.message : "保存失败，请稍后重试。");
    } finally {
      setEditBusy(false);
    }
  }

  function remove(item: InspirationCase) {
    const session = currentSession();
    if (!session) return;
    confirm.ask({
      title: `删除灵感卡「${item.title}」？`,
      description: "删除后学生端立即看不到这张卡，已收藏的记录也会消失，且无法恢复。需要暂时不展示请改提示词或先留着。",
      confirmText: "删除",
      destructive: true,
      run: async () => {
        try {
          await deleteInspirationCase(session.accessToken, item.caseId);
          setCases((items) => items.filter((row) => row.caseId !== item.caseId));
          toast.show("灵感卡已删除");
        } catch (err) {
          setStatus(err instanceof Error ? err.message : "删除失败。");
        }
      },
    });
  }

  const columns: Array<DataTableColumn<InspirationCase>> = [
    {
      key: "title",
      header: "灵感卡",
      size: "minmax(0,2.2fr)",
      render: (row) => (
        <span>
          <strong style={{ fontWeight: 500 }}>{row.title}</strong>
          <small style={{ display: "block", color: "var(--adm-label-2)", fontSize: 12 }}>
            {row.caseId} · {row.interests.join(" / ") || "无标签"}
          </small>
        </span>
      ),
    },
    { key: "capability", header: "类型", size: "minmax(0,.7fr)", render: (row) => CAPABILITY_LABEL[row.capability] ?? row.capability },
    { key: "grade", header: "年级", size: "minmax(0,.8fr)", render: (row) => `${row.gradeRange[0]}–${row.gradeRange[1]} 年级` },
    { key: "level", header: "难度 / 时长", size: "minmax(0,1fr)", render: (row) => `${row.difficulty} · 约 ${row.durationMinutes} 分钟` },
    {
      key: "scope",
      header: "可见范围",
      size: "minmax(0,.9fr)",
      render: (row) => (
        <span className={`status-chip ${row.organizationIds?.includes(PLATFORM_SCOPE) ? "status-chip--good" : "status-chip--muted"}`}>
          {row.organizationIds?.includes(PLATFORM_SCOPE) ? "全平台" : "本机构"}
        </span>
      ),
    },
    {
      key: "actions",
      header: "操作",
      size: "104px",
      render: (row) => (
        <>
          <button type="button" onClick={() => openEditor(row)}>编辑</button>
          {row.attachmentId && <a className="admin-button--quiet" href={inspirationAttachmentUrl(row.caseId)} target="_blank" rel="noreferrer">素材</a>}
          <button type="button" className="is-danger" onClick={() => remove(row)}>删除</button>
        </>
      ),
    },
  ];

  return (
    <>
      <AdminPageLayout
        eyebrow="INSPIRATION LIBRARY"
        title="灵感卡"
        description="把案例、参考素材和提示词打包成学生可以直接开始的灵感卡。发布后按年级与兴趣标签推荐给学生。"
        actions={<button className="admin-primary-button" type="button" onClick={() => { setTab("create"); setStatus(""); }}>发布灵感卡</button>}
      >
        <Tabs<"list" | "create"> variant="nav"
          tabs={[{ value: "list", label: "灵感卡列表", count: cases.length }, { value: "create", label: "发布灵感卡" }]}
          value={tab}
          onChange={setTab}
        />

        {status && <div className="admin-feedback" role="status">{status}</div>}
        {error && (
          <div className="admin-feedback admin-feedback--danger" role="alert">
            读取失败：{error}
            <button className="admin-button--quiet" type="button" onClick={() => void refresh()}>重试</button>
          </div>
        )}

        {tab === "create" && (
          <div className="admin-split">
            <AdminSection title="发布灵感卡" description="标题和提示词会原样展示给学生；素材用于帮助学生理解创作方向。">
              <form className="settings-form" onSubmit={(event) => { event.preventDefault(); void submit(); }}>
                <label>灵感标题<input value={draft.title} onChange={(event) => setDraft({ ...draft, title: event.target.value })} placeholder="例如：会讲故事的星空网页" /></label>
                <label>创作类型<select value={draft.capability} onChange={(event) => setDraft({ ...draft, capability: event.target.value as InspirationCase["capability"] })}>{CAPABILITIES.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}</select></label>
                <label>年级下限<select value={draft.gradeMin} onChange={(event) => setDraft({ ...draft, gradeMin: Number(event.target.value) })}>{GRADES.map((grade) => <option key={grade} value={grade}>{grade} 年级</option>)}</select></label>
                <label>年级上限<select value={draft.gradeMax} onChange={(event) => setDraft({ ...draft, gradeMax: Number(event.target.value) })}>{GRADES.map((grade) => <option key={grade} value={grade}>{grade} 年级</option>)}</select></label>
                <label>难度<select value={draft.difficulty} onChange={(event) => setDraft({ ...draft, difficulty: event.target.value })}>{DIFFICULTIES.map((item) => <option key={item} value={item}>{item}</option>)}</select></label>
                <label>预计时长（分钟）<input type="number" min={5} max={120} value={draft.durationMinutes} onChange={(event) => setDraft({ ...draft, durationMinutes: Number(event.target.value) || 20 })} /></label>
                <label>兴趣标签<input value={draft.interests} onChange={(event) => setDraft({ ...draft, interests: event.target.value })} placeholder="用逗号分隔，例如 创意,科学" /></label>
                <label>参考素材（可选）<input ref={fileRef} type="file" accept="image/*,audio/*,video/*,.html,.pdf,.zip" /></label>
                <label className="admin-wide-field">给学生的提示词<textarea rows={6} value={draft.prompt} onChange={(event) => setDraft({ ...draft, prompt: event.target.value })} placeholder="描述这张灵感卡要怎么开始创作" /></label>
                <div className="admin-wide-field admin-heading-actions">
                  <button className="admin-primary-button" type="submit" disabled={busy}>{busy ? "正在发布…" : "发布灵感卡"}</button>
                  <button className="admin-secondary-button" type="button" disabled={busy} onClick={resetDraft}>清空</button>
                </div>
              </form>
            </AdminSection>

            <AdminSection title="学生端预览" description="发布后学生看到的样子，随表单实时更新。">
              <div style={{ display: "grid", gap: 8 }}>
                <span className="status-chip status-chip--good" style={{ justifySelf: "start" }}>{CAPABILITY_LABEL[draft.capability]}</span>
                <strong style={{ fontSize: "var(--adm-fs-body)", fontWeight: 600, lineHeight: 1.35 }}>{draft.title.trim() || "灵感标题会显示在这里"}</strong>
                <p style={{ margin: 0, color: "var(--adm-label-2)", fontSize: "var(--adm-fs-caption1)" }}>{draft.gradeMin}–{draft.gradeMax} 年级 · {draft.difficulty} · 约 {draft.durationMinutes} 分钟</p>
                <p style={{ margin: 0, color: "var(--adm-label-2)", fontSize: "var(--adm-fs-caption1)" }}>标签：{draft.interests.trim() || "未填写"}</p>
                <p style={{ margin: "6px 0 0", fontSize: "var(--adm-fs-caption1)", lineHeight: 1.6, color: "var(--adm-label)" }}>{draft.prompt.trim() || "提示词会显示在这里，告诉学生第一步做什么。"}</p>
              </div>
            </AdminSection>
          </div>
        )}

        {tab === "list" && (
          <AdminSection
            title="已发布的灵感卡"
            description={loading ? "正在读取…" : `${filtered.length} 张卡匹配当前条件，共 ${cases.length} 张。学生端按年级与兴趣从这里推荐。`}
            toolbar={
              <input
                className="admin-toolbar__select"
                style={{ minWidth: 200 }}
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="搜索标题、编号或标签"
                aria-label="搜索灵感卡"
              />
            }
          >
            <DataTable
              rows={filtered}
              columns={columns}
              rowKey={(row) => row.caseId}
              loading={loading}
              loadingText="正在读取灵感卡…"
              rowActionsLabel="灵感卡列表"
              empty={<><strong>还没有灵感卡</strong><span>点右上角「发布灵感卡」，填好标题与提示词就能上线。</span></>}
            />
          </AdminSection>
        )}
      </AdminPageLayout>

      <Drawer
        open={editing !== null}
        title={editing ? `编辑「${editing.title}」` : "编辑灵感卡"}
        description="保存后学生端立即按新内容展示；已上传的素材不会被替换。"
        onClose={() => { if (!editBusy) setEditing(null); }}
        footer={<>
          <button className="admin-secondary-button" type="button" disabled={editBusy} onClick={() => setEditing(null)}>取消</button>
          <button className="admin-primary-button" type="button" disabled={editBusy} onClick={() => void saveEdit()}>{editBusy ? "保存中…" : "保存修改"}</button>
        </>}
      >
        {editError && <div className="admin-feedback admin-feedback--danger" role="alert" style={{ marginBottom: 12 }}>{editError}</div>}
        <div className="settings-form">
          <label className="admin-wide-field">灵感标题<input value={editDraft.title} onChange={(event) => setEditDraft({ ...editDraft, title: event.target.value })} /></label>
          <label>创作类型<select value={editDraft.capability} onChange={(event) => setEditDraft({ ...editDraft, capability: event.target.value as InspirationCase["capability"] })}>{CAPABILITIES.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}</select></label>
          <label>难度<select value={editDraft.difficulty} onChange={(event) => setEditDraft({ ...editDraft, difficulty: event.target.value })}>{DIFFICULTIES.map((item) => <option key={item} value={item}>{item}</option>)}</select></label>
          <label>年级下限<select value={editDraft.gradeMin} onChange={(event) => setEditDraft({ ...editDraft, gradeMin: Number(event.target.value) })}>{GRADES.map((grade) => <option key={grade} value={grade}>{grade} 年级</option>)}</select></label>
          <label>年级上限<select value={editDraft.gradeMax} onChange={(event) => setEditDraft({ ...editDraft, gradeMax: Number(event.target.value) })}>{GRADES.map((grade) => <option key={grade} value={grade}>{grade} 年级</option>)}</select></label>
          <label>预计时长（分钟）<input type="number" min={5} max={120} value={editDraft.durationMinutes} onChange={(event) => setEditDraft({ ...editDraft, durationMinutes: Number(event.target.value) || 20 })} /></label>
          <label className="admin-wide-field">兴趣标签<input value={editDraft.interests} onChange={(event) => setEditDraft({ ...editDraft, interests: event.target.value })} placeholder="用逗号分隔" /></label>
          <label className="admin-wide-field">给学生的提示词<textarea rows={6} value={editDraft.prompt} onChange={(event) => setEditDraft({ ...editDraft, prompt: event.target.value })} /></label>
        </div>
      </Drawer>

      {confirm.node}
      {toast.node}
    </>
  );
}
