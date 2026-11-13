"use client";

import { FormEvent, useEffect, useState } from "react";

import { AdminShell } from "../components/admin-shell";
import { AdminPageLayout, AdminSection } from "../components/admin-page-layout";
import { batchReviewWorks, CreativeWork, currentSession, getOrganizationSettings, OrganizationSettings, reviewWork, saveOrganizationSettings, updateWorkMetadata, uploadWorkMedia } from "../../../src/api-client";
import { listReviewWorks } from "../../../src/api-client";

const defaults: OrganizationSettings = { displayName: "星芽 AI 创作岛", studentHomeEnabled: true, maintenanceMessage: "", showcaseColumns: 4, showcaseRows: 2, showcaseSort: "featured", showcaseKind: "all", videoDurationSeconds: 5 };

export default function ShowcaseAdminPage() {
  const [works, setWorks] = useState<CreativeWork[]>([]);
  const [settings, setSettings] = useState<OrganizationSettings>(defaults);
  const [status, setStatus] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [editing, setEditing] = useState<CreativeWork | null>(null);
  const [worksLoading, setWorksLoading] = useState(true);
  const [worksError, setWorksError] = useState("");
  const [saveError, setSaveError] = useState("");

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

  useEffect(() => {
    const session = currentSession();
    if (!session) return;
    const editAssetId = new URLSearchParams(window.location.search).get("edit");
    void loadWorks().then((nextWorks) => {
      const target = editAssetId ? nextWorks.find((work) => work.assetId === editAssetId) : null;
      if (target) { setEditing(target); setStatus(`已打开「${target.title}」的资料编辑，保存后即完成发布准备。`); }
      else if (editAssetId) setStatus(`未找到编号 ${editAssetId} 的作品，请从列表中选择「编辑资料」。`);
    });
    void getOrganizationSettings(session.accessToken).then(setSettings).catch(() => setStatus("暂时无法读取展示配置。"));
  }, []);

  async function saveRules() {
    const session = currentSession();
    if (!session) return;
    try {
      setSettings(await saveOrganizationSettings(session.accessToken, settings));
      setStatus("首页展示规则已保存。");
    } catch { setStatus("展示规则保存失败。"); }
  }

  async function review(assetId: string, state: "approved" | "rejected", featured: boolean) {
    const session = currentSession();
    if (!session) return setStatus("请先使用教师或管理员账号登录。");
    try {
      const saved = await reviewWork(session.accessToken, assetId, state, featured);
      setWorks((items) => items.map((work) => work.assetId === assetId ? saved : work));
    } catch (error) { setStatus(error instanceof Error ? error.message : "审核失败。"); }
  }

  async function batchReview(state: "approved" | "rejected", featured: boolean) {
    const session = currentSession();
    if (!session || selected.length === 0) return setStatus("请先勾选要审核的作品。");
    try {
      const result = await batchReviewWorks(session.accessToken, selected, state, featured);
      const changed = new Map(result.works.map((work) => [work.assetId, work]));
      setWorks((items) => items.map((work) => changed.get(work.assetId) ?? work));
      setSelected([]);
      setStatus(`已批量${state === "approved" ? "通过" : "退回"} ${result.reviewed} 件作品。`);
    } catch (error) { setStatus(error instanceof Error ? error.message : "批量审核失败。"); }
  }

  function toggleSelected(assetId: string) {
    setSelected((items) => items.includes(assetId) ? items.filter((id) => id !== assetId) : [...items, assetId]);
  }

  async function saveMetadata(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const session = currentSession();
    if (!session || !editing) return;
    const form = new FormData(event.currentTarget);
    setSaveError("");
    try {
      let saved = await updateWorkMetadata(session.accessToken, editing.assetId, {
        title: String(form.get("title") ?? ""),
        previewUrl: String(form.get("previewUrl") ?? ""),
        coverUrl: String(form.get("coverUrl") ?? ""),
        // 简介手改后后端会自动置 summary_source=manual + summary_locked=true，
        // 避免下一次自动生成把老师刚写的字覆盖掉。
        summary: String(form.get("summary") ?? ""),
        coverLocked: form.get("coverLocked") === "on",
        summaryLocked: form.get("summaryLocked") === "on",
        processSteps: String(form.get("steps") ?? "").split("\n").map((step) => step.trim()).filter(Boolean),
        gradeMin: Number(form.get("gradeMin")), gradeMax: Number(form.get("gradeMax")),
        visibility: String(form.get("visibility")) as "organization" | "private",
        isExample: form.get("isExample") === "on",
      });
      const coverFile = form.get("coverFile");
      const previewFile = form.get("previewFile");
      if (coverFile instanceof File && coverFile.size > 0) saved = (await uploadWorkMedia(session.accessToken, editing.assetId, "cover", coverFile)).work;
      if (previewFile instanceof File && previewFile.size > 0) saved = (await uploadWorkMedia(session.accessToken, editing.assetId, "preview", previewFile)).work;
      setWorks((items) => items.map((work) => work.assetId === saved.assetId ? saved : work));
      setEditing(null);
      setStatus("作品资料已保存，学生端会立即按新信息展示。");
    } catch (error) { setSaveError(error instanceof Error ? error.message : "作品资料保存失败。"); setStatus(""); }
  }

  return (
    <AdminShell active="/admin/showcase">
      <AdminPageLayout eyebrow="WORKS LIBRARY" title="作品管理" description="由管理员加入和维护平台作品，设置分类、展示范围并控制发布状态。" actions={<><a href="/admin/assets">添加作品</a><a className="admin-button--quiet" href="/showcase">查看作品墙</a></>}><AdminSection title="展示规则" description="规则会保存为机构级配置，并供作品展示页读取。" toolbar={<button className="admin-primary-button" type="button" onClick={() => void saveRules()}>保存展示规则</button>}><div className="showcase-admin__grid"><label>每行作品数<select value={settings.showcaseColumns} onChange={(event) => setSettings({ ...settings, showcaseColumns: Number(event.target.value) })}><option value="3">3</option><option value="4">4</option><option value="5">5</option><option value="6">6</option></select></label><label>展示行数<select value={settings.showcaseRows} onChange={(event) => setSettings({ ...settings, showcaseRows: Number(event.target.value) })}><option value="1">1</option><option value="2">2</option><option value="3">3</option></select></label><label>排序方式<select value={settings.showcaseSort} onChange={(event) => setSettings({ ...settings, showcaseSort: event.target.value as OrganizationSettings["showcaseSort"] })}><option value="featured">精选优先</option><option value="newest">最新加入</option><option value="popular">最受欢迎</option></select></label><label>展示类型<select value={settings.showcaseKind} onChange={(event) => setSettings({ ...settings, showcaseKind: event.target.value as OrganizationSettings["showcaseKind"] })}><option value="all">全部</option><option value="webpage">网页</option><option value="image">图片</option><option value="music">音乐</option><option value="video">视频</option></select></label></div></AdminSection><AdminSection title="平台作品" description="管理员可以编辑资料、替换封面和预览文件，并控制作品是否展示。" toolbar={<div className="admin-heading-actions">{selected.length > 0 && <><button className="admin-primary-button" type="button" onClick={() => void batchReview("approved", true)}>批量发布({selected.length})</button><button className="admin-button--quiet" type="button" onClick={() => void batchReview("rejected", false)}>批量下架({selected.length})</button></>}</div>}>{status && <div className="admin-feedback" role="status">{status}</div>}<div className="admin-log-table"><div className="admin-log-head"><span>作品</span><span>类型</span><span>来源</span><span>状态</span><span>操作</span></div>{worksLoading ? <div><span>正在读取作品列表…</span><span>—</span><span>—</span><span>—</span><span>—</span></div> : worksError ? <div className="admin-empty-action"><span>读取失败：{worksError}</span><button type="button" onClick={() => void loadWorks()}>重试</button></div> : works.map((work) => <div key={work.assetId}><span><input type="checkbox" checked={selected.includes(work.assetId)} onChange={() => toggleSelected(work.assetId)} /> {work.title}</span><span>{work.kind}</span><span>{work.ownerUserId}</span><span>{work.reviewState === "approved" ? "已发布" : work.reviewState === "rejected" ? "已下架" : "待处理"}</span><span><button type="button" onClick={() => setEditing(work)}>编辑资料</button><button type="button" onClick={() => void review(work.assetId, "approved", true)}>发布并精选</button><button type="button" onClick={() => void review(work.assetId, "rejected", false)}>下架</button></span></div>)}{!worksLoading && !worksError && works.length === 0 && <div className="admin-empty-action"><span>暂无作品，先去添加一件吧</span><a href="/admin/assets">去添加作品 →</a></div>}</div></AdminSection>{editing && <AdminSection title="编辑作品资料" description="修改标题、年级、展示范围和作品文件。" toolbar={<div className="admin-heading-actions"><a className="admin-button--quiet" href="/admin/assets">返回添加作品</a><button className="admin-button--quiet" type="button" onClick={() => setEditing(null)}>取消</button></div>}>{saveError && <div className="admin-feedback" role="alert">{saveError}</div>}{editing.coverError && <div className="admin-feedback" role="alert">最近一次自动生成封面失败：{editing.coverError}。可以点「上传封面图」手工补一张，或在作品资源页重试。</div>}<form className="showcase-admin__grid" onSubmit={(event) => void saveMetadata(event)}><label>作品名称<input name="title" required defaultValue={editing.title} /></label><label>作品预览地址<input name="previewUrl" defaultValue={editing.previewUrl} placeholder="预览文件地址" /></label><label>封面图片地址<input name="coverUrl" defaultValue={editing.coverUrl} placeholder="封面图地址" /></label><label>上传封面图<input name="coverFile" type="file" accept="image/png,image/jpeg,image/webp,image/gif" /></label><label>上传预览文件<input name="previewFile" type="file" accept={editing.kind === "video" ? "video/mp4,video/webm" : editing.kind === "music" ? "audio/mpeg,audio/wav,audio/x-m4a" : "image/png,image/jpeg,image/webp,image/gif"} /></label><label>展示范围<select name="visibility" defaultValue={editing.visibility}><option value="organization">机构作品墙</option><option value="private">仅作者和老师</option></select></label><label>起始年级<select name="gradeMin" defaultValue={editing.gradeMin}>{[3, 4, 5, 6].map((grade) => <option key={grade} value={grade}>{grade} 年级</option>)}</select></label><label>结束年级<select name="gradeMax" defaultValue={editing.gradeMax}>{[3, 4, 5, 6].map((grade) => <option key={grade} value={grade}>{grade} 年级</option>)}</select></label><label className="admin-checkbox-row"><input name="isExample" type="checkbox" defaultChecked={editing.isExample} /> 设为示例作品</label><label className="admin-wide-field">作品简介<textarea name="summary" rows={4} maxLength={600} defaultValue={editing.summary ?? ""} placeholder="一句话说清这件作品是什么、孩子做了什么；展厅卡片和详情页都会显示这段文字" /></label><label className="admin-checkbox-row"><input name="coverLocked" type="checkbox" defaultChecked={Boolean(editing.coverLocked)} /> 锁定封面：自动生成不会覆盖现有封面</label><label className="admin-checkbox-row"><input name="summaryLocked" type="checkbox" defaultChecked={Boolean(editing.summaryLocked)} /> 锁定简介：自动生成不会覆盖现有简介</label><label className="admin-wide-field">作品说明（每行一步）<textarea name="steps" rows={5} defaultValue={editing.processSteps.join("\n")} placeholder="作品主题\n作品亮点\n使用说明" /></label><div><button className="admin-primary-button" type="submit">保存作品资料</button></div></form></AdminSection>}</AdminPageLayout>
    </AdminShell>
  );
}
