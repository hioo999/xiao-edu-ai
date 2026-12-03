"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";

import { AdminPageLayout, AdminSection } from "../components/admin-page-layout";
import { Drawer, Tabs, useAdminToast, useConfirm } from "../components/admin-ui-kit";
import { DataTable, type DataTableColumn } from "../components/data-table";
import { AssetsImportPanel } from "../components/panels/assets-panel";
import { WorkTrashPanel } from "../components/panels/work-trash-panel";
import { useQueryValue, useTabFromQuery } from "../components/use-query-tab";
import { batchReviewWorks, CreativeWork, WORK_PURPOSES, WORK_SUBJECTS, currentSession, deleteWork, getOrganizationSettings, OrganizationSettings, resubmitWork, reviewWork, saveOrganizationSettings, updateWorkMetadata, uploadWorkMedia } from "../../../src/api-client";
import { listReviewWorks } from "../../../src/api-client";

const kindLabels: Record<string, string> = { webpage: "网页", image: "图片", video: "视频", music: "音乐", html: "网页" };
const stateLabels: Record<string, string> = { approved: "已发布", pending: "待处理", rejected: "已下架" };

export default function ShowcaseAdminPage() {
  const [tab, setTab] = useState<"library" | "import" | "trash">("library");
  useTabFromQuery<"library" | "import" | "trash">(["library", "import", "trash"] as const, setTab, "library");
  const [works, setWorks] = useState<CreativeWork[]>([]);
  /** ``null`` = 还没读到，规则表单不渲染，避免把硬编码默认值保存回线上。 */
  const [settings, setSettings] = useState<OrganizationSettings | null>(null);
  const [status, setStatus] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [editing, setEditing] = useState<CreativeWork | null>(null);
  const [worksLoading, setWorksLoading] = useState(true);
  const [worksError, setWorksError] = useState("");
  const [saveError, setSaveError] = useState("");
  const [savingWork, setSavingWork] = useState(false);
  const [search, setSearch] = useState("");
  const [stateFilter, setStateFilter] = useState<"all" | "approved" | "pending" | "rejected">("all");
  /** 下架（驳回）目标：单件是一条，批量是多条。理由必填，写进作品备注给学生看。 */
  const [rejectIds, setRejectIds] = useState<string[] | null>(null);
  const [rejectNote, setRejectNote] = useState("");
  const [rulesOpen, setRulesOpen] = useState(false);
  const toast = useAdminToast();
  const confirm = useConfirm();

  const loadWorks = async (): Promise<CreativeWork[]> => {
    const session = currentSession();
    if (!session) { setWorksLoading(false); return []; }
    setWorksLoading(true);
    setWorksError("");
    try {
      const nextWorks = await listReviewWorks(session.accessToken);
      setWorks(nextWorks);
      setWorksLoading(false);
      return nextWorks;
    } catch (error) {
      setWorksLoading(false);
      setWorksError(error instanceof Error ? error.message : "无法读取作品列表。");
      return [];
    }
  };

  async function loadSettings() {
    const session = currentSession();
    if (!session) return;
    try {
      setSettings(await getOrganizationSettings(session.accessToken));
    } catch { setStatus("暂时无法读取展示配置，规则暂不可编辑。"); }
  }

  const editAssetIdParam = useQueryValue("edit");
  /** 工作台「待审作品」跳过来时带 ?state=pending，直接筛出该状态，省一次手点。 */
  const stateParam = useQueryValue("state");

  useEffect(() => {
    if (stateParam && ["approved", "pending", "rejected"].includes(stateParam)) {
      setStateFilter(stateParam as "approved" | "pending" | "rejected");
      setTab("library");
    }
  }, [stateParam]);

  useEffect(() => {
    const session = currentSession();
    if (!session) return;
    void loadWorks().then((nextWorks) => {
      const target = editAssetIdParam ? nextWorks.find((work) => work.assetId === editAssetIdParam) : null;
      if (target) setEditing(target);
      else if (editAssetIdParam) setStatus(`未找到编号 ${editAssetIdParam} 的作品，请从列表中选择「编辑资料」。`);
    });
    void loadSettings();
  }, [editAssetIdParam]);

  async function saveRules() {
    const session = currentSession();
    if (!session || !settings) return;
    try {
      setSettings(await saveOrganizationSettings(session.accessToken, settings));
      toast.show("展示规则已保存");
    } catch { toast.show("展示规则保存失败", "error"); }
  }

  async function review(assetId: string, state: "approved" | "rejected", featured: boolean, reviewNote = ""): Promise<boolean> {
    const session = currentSession();
    if (!session) { setStatus("请先使用教师或管理员账号登录。"); return false; }
    try {
      const saved = await reviewWork(session.accessToken, assetId, state, featured, reviewNote);
      setWorks((items) => items.map((work) => work.assetId === assetId ? saved : work));
      toast.show(state === "approved" ? "作品已发布" : "作品已下架");
      return true;
    } catch (error) { setStatus(error instanceof Error ? error.message : "审核失败。"); return false; }
  }

  function openReject(ids: string[]) {
    setRejectNote("");
    setRejectIds(ids);
  }

  /** 被驳回的作品重新进「待处理」：M6 → M2 由后端一次完成，不用先删再传。 */
  async function resubmit(assetId: string) {
    const session = currentSession();
    if (!session) return setStatus("请先使用教师或管理员账号登录。");
    try {
      const saved = await resubmitWork(session.accessToken, assetId);
      setWorks((items) => items.map((work) => work.assetId === assetId ? saved : work));
      toast.show("已重新送审，可再次发布");
    } catch (error) { setStatus(error instanceof Error ? error.message : "重新送审失败。"); }
  }

  async function batchReview(state: "approved" | "rejected", featured: boolean, reviewNote = ""): Promise<boolean> {
    const session = currentSession();
    if (!session || selected.length === 0) { setStatus("请先勾选要审核的作品。"); return false; }
    try {
      const result = await batchReviewWorks(session.accessToken, selected, state, featured, reviewNote);
      const changed = new Map(result.works.map((work) => [work.assetId, work]));
      setWorks((items) => items.map((work) => changed.get(work.assetId) ?? work));
      setSelected([]);
      toast.show(`已批量${state === "approved" ? "发布" : "下架"} ${result.reviewed} 件作品`);
      return true;
    } catch (error) { setStatus(error instanceof Error ? error.message : "批量审核失败。"); return false; }
  }

  /** 提交下架：单件与批量同一个入口，理由随请求一起写进作品备注。 */
  async function submitReject() {
    const ids = rejectIds ?? [];
    const note = rejectNote.trim();
    if (ids.length === 0) return;
    if (!note) return setStatus("下架必须写明原因，学生按这句话改。");
    const ok = ids.length === 1
      ? await review(ids[0], "rejected", false, note)
      : await batchReview("rejected", false, note);
    // 失败时抽屉不关，理由还留在框里，不用重打一遍。
    if (!ok) return;
    setSelected((prev) => prev.filter((id) => !ids.includes(id)));
    setRejectIds(null);
    setRejectNote("");
  }

  /**
   * 删除作品：移入回收站（软删），30 天内可恢复。
   *
   * 作品库是管理员看全部作品的那一页，删除放这里才符合直觉 —— 之前只有
   * 「作品管理」页（/admin/assets）才有删除，从作品库进去根本找不到。
   * 彻底删除仍留在回收站里做，避免在这一页误操作掉文件与评论。
   */
  function remove(work: CreativeWork) {
    const session = currentSession();
    if (!session) return setStatus("请先使用教师或管理员账号登录。");
    confirm.ask({
      title: `删除「${work.title}」？`,
      description: "作品会移入回收站，30 天内可以恢复；展厅与分享链接会立即失效。",
      confirmText: "移入回收站",
      destructive: true,
      run: async () => {
        try {
          await deleteWork(session.accessToken, work.assetId, "管理员在作品库删除");
          setWorks((items) => items.filter((item) => item.assetId !== work.assetId));
          setSelected((prev) => prev.filter((id) => id !== work.assetId));
          toast.show("作品已移入回收站");
        } catch (error) {
          setStatus(error instanceof Error ? error.message : "删除失败，请确认管理员权限。");
        }
      },
    });
  }

  async function saveMetadata(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const session = currentSession();
    if (!session || !editing) return;
    const form = new FormData(event.currentTarget);
    setSaveError("");
    setSavingWork(true);
    try {
      let saved = await updateWorkMetadata(session.accessToken, editing.assetId, {
        title: String(form.get("title") ?? ""),
        previewUrl: String(form.get("previewUrl") ?? ""),
        coverUrl: String(form.get("coverUrl") ?? ""),
        summary: String(form.get("summary") ?? ""),
        coverLocked: form.get("coverLocked") === "on",
        summaryLocked: form.get("summaryLocked") === "on",
        processSteps: String(form.get("steps") ?? "").split("\n").map((step) => step.trim()).filter(Boolean),
        gradeMin: Number(form.get("gradeMin")), gradeMax: Number(form.get("gradeMax")),
        visibility: String(form.get("visibility")) as "organization" | "private",
        isExample: form.get("isExample") === "on",
        subject: String(form.get("subject") ?? ""),
        purpose: form.getAll("purpose").map(String).join(","),
      });
      const coverFile = form.get("coverFile");
      const previewFile = form.get("previewFile");
      if (coverFile instanceof File && coverFile.size > 0) saved = (await uploadWorkMedia(session.accessToken, editing.assetId, "cover", coverFile)).work;
      if (previewFile instanceof File && previewFile.size > 0) saved = (await uploadWorkMedia(session.accessToken, editing.assetId, "preview", previewFile)).work;
      setWorks((items) => items.map((work) => work.assetId === saved.assetId ? saved : work));
      setEditing(null);
      toast.show("作品资料已保存");
    } catch (error) { setSaveError(error instanceof Error ? error.message : "作品资料保存失败。"); }
    finally { setSavingWork(false); }
  }

  const filtered = useMemo(() => {
    const keyword = search.trim();
    return works.filter((work) => {
      if (stateFilter !== "all" && work.reviewState !== stateFilter) return false;
      if (!keyword) return true;
      return work.title.includes(keyword) || work.assetId.includes(keyword) || (work.ownerUserId ?? "").includes(keyword);
    });
  }, [works, search, stateFilter]);

  const columns: Array<DataTableColumn<CreativeWork>> = [
    {
      key: "title",
      header: "作品",
      size: "minmax(0,2.4fr)",
      render: (work) => (
        <span>
          <strong style={{ fontWeight: 500 }}>{work.title}</strong>
          <small style={{ display: "block", color: "var(--adm-label-2)", fontSize: 12 }}>{work.assetId}</small>
        </span>
      ),
    },
    { key: "kind", header: "类型", size: "minmax(0,.7fr)", render: (work) => kindLabels[work.kind] ?? work.kind },
    { key: "owner", header: "来源", size: "minmax(0,1.1fr)", render: (work) => work.ownerUserId ?? "—" },
    {
      key: "state",
      header: "状态",
      size: "minmax(0,.8fr)",
      render: (work) => (
        <span>
          <span className={`status-chip ${work.reviewState === "approved" ? "status-chip--good" : work.reviewState === "rejected" ? "status-chip--muted" : "status-chip--warn"}`}>
            {stateLabels[work.reviewState] ?? work.reviewState}
          </span>
          {work.reviewState === "rejected" && work.reviewNote
            ? <small style={{ display: "block", marginTop: 4, color: "var(--adm-label-2)", fontSize: 12 }} title={work.reviewNote}>下架原因：{work.reviewNote}</small>
            : null}
        </span>
      ),
    },
    {
      key: "actions",
      header: "操作",
      size: "184px",
      render: (work) => (
        <>
          <button type="button" onClick={() => setEditing(work)}>编辑资料</button>
          {work.reviewState === "approved"
            ? <button type="button" className="is-danger" onClick={() => openReject([work.assetId])}>下架</button>
            : work.reviewState === "rejected"
              ? <button type="button" onClick={() => void resubmit(work.assetId)}>重新送审</button>
              : <>
                {/* 发布不再写死 featured=true：精选会把作品顶到作品墙最前面，
                    要不要置顶是编辑决定，不能藏在「发布」按钮里顺手做掉。 */}
                <button type="button" onClick={() => void review(work.assetId, "approved", work.featured)}>发布</button>
                <button type="button" onClick={() => void review(work.assetId, "approved", true)}>发布并精选</button>
              </>}
          <button type="button" className="is-danger" onClick={() => remove(work)}>删除</button>
        </>
      ),
    },
  ];

  return (
    <>
      <AdminPageLayout
        eyebrow="WORKS LIBRARY"
        title="作品库"
        description="管理员加入和维护平台作品，设置分类、展示范围与发布状态。"
        actions={<><button className="admin-primary-button" type="button" onClick={() => setTab("import")}>添加作品</button><a className="admin-button--quiet" href="/showcase">查看作品墙</a></>}
      >
        <Tabs<"library" | "import" | "trash"> variant="nav"
          tabs={[{ value: "library", label: "作品列表", count: works.length }, { value: "import", label: "批量导入" }, { value: "trash", label: "回收站" }]}
          value={tab}
          onChange={setTab}
        />

        {status && <div className="admin-feedback" role="status">{status}</div>}
        {worksError && (
          <div className="admin-feedback admin-feedback--danger" role="alert">
            读取失败：{worksError}
            <button className="admin-button--quiet" type="button" onClick={() => void loadWorks()}>重试</button>
          </div>
        )}

        {tab === "import" && <div className="admin-embedded"><AssetsImportPanel /></div>}
        {tab === "trash" && <div className="admin-embedded"><WorkTrashPanel onChanged={() => void loadWorks()} /></div>}

        {tab === "library" && <>
          <AdminSection
            title="首页展示规则"
            description="控制作品墙每行数量、展示行数、排序与类型。"
            toolbar={settings ? <>
              <button className="admin-button--quiet" type="button" onClick={() => setRulesOpen((value) => !value)}>{rulesOpen ? "收起" : "编辑规则"}</button>
              {rulesOpen && <button className="admin-primary-button" type="button" onClick={() => void saveRules()}>保存规则</button>}
            </> : <button className="admin-button--quiet" type="button" onClick={() => void loadSettings()}>重新读取</button>}
          >
            {!settings ? (
              <div className="admin-feedback admin-feedback--danger" role="alert">还没读到当前规则，暂不可编辑，避免把默认值写回线上。点右上角「重新读取」重试。</div>
            ) : rulesOpen ? (
              <div className="showcase-admin__grid">
                <label>每行作品数<select value={settings.showcaseColumns} onChange={(event) => setSettings({ ...settings, showcaseColumns: Number(event.target.value) })}><option value="3">3</option><option value="4">4</option><option value="5">5</option><option value="6">6</option></select></label>
                <label>展示行数<select value={settings.showcaseRows} onChange={(event) => setSettings({ ...settings, showcaseRows: Number(event.target.value) })}><option value="1">1</option><option value="2">2</option><option value="3">3</option></select></label>
                <label>排序方式<select value={settings.showcaseSort} onChange={(event) => setSettings({ ...settings, showcaseSort: event.target.value as OrganizationSettings["showcaseSort"] })}><option value="featured">精选优先</option><option value="newest">最新加入</option><option value="popular">最受欢迎</option></select></label>
                <label>展示类型<select value={settings.showcaseKind} onChange={(event) => setSettings({ ...settings, showcaseKind: event.target.value as OrganizationSettings["showcaseKind"] })}><option value="all">全部</option><option value="webpage">网页</option><option value="image">图片</option><option value="music">音乐</option><option value="video">视频</option></select></label>
              </div>
            ) : (
              <div className="admin-heading-actions">
                <span className="status-chip status-chip--muted">每行 {settings.showcaseColumns} 件</span>
                <span className="status-chip status-chip--muted">共 {settings.showcaseRows} 行</span>
                <span className="status-chip status-chip--muted">{settings.showcaseSort === "featured" ? "精选优先" : settings.showcaseSort === "newest" ? "最新加入" : "最受欢迎"}</span>
                <span className="status-chip status-chip--muted">{settings.showcaseKind === "all" ? "全部类型" : kindLabels[settings.showcaseKind] ?? settings.showcaseKind}</span>
              </div>
            )}
          </AdminSection>

          <AdminSection
            title="平台作品"
            description={`${filtered.length} 件作品匹配当前条件`}
            toolbar={<div className="admin-toolbar-group">
              <select className="admin-toolbar__select" value={stateFilter} onChange={(event) => setStateFilter(event.target.value as typeof stateFilter)} aria-label="按状态筛选">
                <option value="all">全部状态</option>
                <option value="approved">已发布</option>
                <option value="pending">待处理</option>
                <option value="rejected">已下架</option>
              </select>
              <input className="admin-toolbar__select" style={{ minWidth: 180 }} value={search} onChange={(event) => setSearch(event.target.value)} placeholder="搜索作品标题或编号" aria-label="搜索作品" />
            </div>}
          >
            {selected.length > 0 && (
              <div className="admin-heading-actions" style={{ marginBottom: 10 }}>
                <span style={{ color: "var(--adm-label-2)", fontSize: 12 }}>已选 {selected.length} 件</span>
                <button className="admin-secondary-button" type="button" onClick={() => void batchReview("approved", true)}>批量发布</button>
                <button className="admin-secondary-button" type="button" onClick={() => openReject(selected)}>批量下架</button>
              </div>
            )}
            <DataTable
              rows={filtered}
              columns={columns}
              rowKey={(work) => work.assetId}
              loading={worksLoading}
              loadingText="正在读取作品列表…"
              selectable
              selected={selected}
              onSelectedChange={setSelected}
              empty={<><strong>还没有作品</strong><span>切到「批量导入」上传第一件，或在作品墙添加学生作品。</span></>}
              rowActionsLabel="作品列表"
            />
          </AdminSection>
        </>}
      </AdminPageLayout>

      <Drawer
        open={editing !== null}
        title={editing ? `编辑「${editing.title}」` : "编辑作品"}
        description="保存后学生端立即按新信息展示。"
        onClose={() => { setEditing(null); setSaveError(""); }}
        width={560}
        footer={<>
          <button className="admin-secondary-button" type="button" onClick={() => { setEditing(null); setSaveError(""); }}>取消</button>
          <button className="admin-primary-button" type="submit" form="work-edit-form" disabled={savingWork}>{savingWork ? "保存中…" : "保存资料"}</button>
        </>}
      >
        {saveError && <div className="admin-feedback admin-feedback--danger" role="alert" style={{ marginBottom: 12 }}>{saveError}</div>}
        {editing?.coverError && <div className="admin-feedback admin-feedback--danger" style={{ marginBottom: 12 }}>最近一次自动生成封面失败：{editing.coverError}。可以上传封面图手工补一张。</div>}
        {editing && <p style={{ margin: "0 0 12px", fontSize: "var(--adm-fs-caption1)" }}>
          <a className="admin-button--quiet" href={`/works/${editing.assetId}`} target="_blank" rel="noreferrer">在新窗口打开这件作品 →</a>
          <span style={{ marginLeft: 8, color: "var(--adm-label-2)" }}>整包上传的作品在这里能直接看到运行效果，不必先发布。</span>
        </p>}
        {editing && (
          <form id="work-edit-form" className="showcase-admin__grid" onSubmit={saveMetadata} key={editing.assetId}>
            <label className="admin-wide-field">作品名称<input name="title" required defaultValue={editing.title} /></label>
            <label className="admin-wide-field">简介（一句话，展厅卡片上显示）<textarea name="summary" rows={2} maxLength={600} defaultValue={editing.summary ?? ""} placeholder="一句话说清这件作品是什么；展厅卡片和详情页都会显示" /></label>
            <label className="admin-wide-field">作品描述（每行一条，详情页按条列出）<textarea name="steps" rows={4} defaultValue={editing.processSteps.join("\n")} placeholder={"作品主题\n作品亮点\n使用说明"} /></label>

            <label className="admin-wide-field">作品预览地址<input name="previewUrl" defaultValue={editing.previewUrl} placeholder="预览文件地址" /></label>
            <label className="admin-wide-field">封面图片地址<input name="coverUrl" defaultValue={editing.coverUrl} placeholder="封面图地址" /></label>
            <label>上传封面图<input name="coverFile" type="file" accept="image/png,image/jpeg,image/webp,image/gif" /></label>
            <label>上传预览文件<input name="previewFile" type="file" accept={editing.kind === "video" ? "video/mp4,video/webm" : editing.kind === "music" ? "audio/mpeg,audio/wav,audio/x-m4a" : "image/png,image/jpeg,image/webp,image/gif"} /></label>

            <label>展示范围<select name="visibility" defaultValue={editing.visibility}><option value="organization">机构作品墙</option><option value="private">仅作者和老师</option></select></label>
            <label>学科分类<select name="subject" defaultValue={editing.subject ?? ""}><option value="">未分类</option>{WORK_SUBJECTS.map((item) => <option key={item} value={item}>{item}</option>)}</select></label>
            <label>起始年级<select name="gradeMin" defaultValue={editing.gradeMin}>{[3, 4, 5, 6].map((grade) => <option key={grade} value={grade}>{grade} 年级</option>)}</select></label>
            <label>结束年级<select name="gradeMax" defaultValue={editing.gradeMax}>{[3, 4, 5, 6].map((grade) => <option key={grade} value={grade}>{grade} 年级</option>)}</select></label>

            <fieldset className="admin-wide-field" style={{ border: 0, padding: 0, margin: 0 }}>
              <legend style={{ color: "var(--adm-label-2)", fontSize: 12, marginBottom: 6 }}>用途分类（可多选）</legend>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 12 }}>
                {WORK_PURPOSES.map((item) => (
                  <label key={item} className="admin-checkbox-row" style={{ width: "auto" }}>
                    <input type="checkbox" name="purpose" value={item} defaultChecked={(editing.purpose ?? "").split(",").includes(item)} /> {item}
                  </label>
                ))}
              </div>
            </fieldset>

            <label className="admin-checkbox-row"><input type="checkbox" name="isExample" defaultChecked={editing.isExample} /> 设为示例作品</label>
            <div />
            <label className="admin-checkbox-row"><input type="checkbox" name="coverLocked" defaultChecked={Boolean(editing.coverLocked)} /> 锁定封面</label>
            <label className="admin-checkbox-row"><input type="checkbox" name="summaryLocked" defaultChecked={Boolean(editing.summaryLocked)} /> 锁定简介</label>
          </form>
        )}
      </Drawer>

      <Drawer
        open={rejectIds !== null}
        title={(rejectIds?.length ?? 0) > 1 ? `下架 ${rejectIds?.length} 件作品` : "下架作品"}
        description="下架原因会写进作品备注，学生改稿时看到的就是这句话。作品本身不会被删除。"
        onClose={() => { setRejectIds(null); setRejectNote(""); }}
        width={520}
        footer={<>
          <button className="admin-secondary-button" type="button" onClick={() => { setRejectIds(null); setRejectNote(""); }}>取消</button>
          <button className="admin-primary-button is-destructive" type="button" disabled={!rejectNote.trim()} onClick={() => void submitReject()}>确认下架</button>
        </>}
      >
        <label>
          下架原因（必填）
          <textarea rows={4} maxLength={400} value={rejectNote} onChange={(event) => setRejectNote(event.target.value)} placeholder="例如：作品主体与标题不符，补齐简介后再送审" />
        </label>
      </Drawer>
      {toast.node}
      {/* 确认框节点必须挂上去，否则 confirm.ask() 只是设了状态、页面什么都不弹（点删除像没反应）。 */}
      {confirm.node}
    </>
  );
}
