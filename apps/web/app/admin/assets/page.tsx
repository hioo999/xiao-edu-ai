"use client";

import { useEffect, useRef, useState } from "react";

import { AdminShell } from "../components/admin-shell";
import { AdminPageLayout, AdminSection } from "../components/admin-page-layout";
import { CreativeWork, currentSession, deleteWork, listReviewWorks, listStudents, ManagedStudent, listWorkDeployments, listTrashedWorks, publishWorkDeployment, purgeWork, restoreWork, reviewWork, uploadExternalWork, WorkDeployment, WorkOrigin } from "../../../src/api-client";

/** 「来源」列的展示文案：先说清出处，再补归属人。 */
const ORIGIN_LABELS: Record<string, string> = { student: "学生创作", teacher_upload: "教师上传", platform: "平台示例" };

function workOriginLabel(work: CreativeWork): string {
  const origin = work.origin ?? "student";
  return ORIGIN_LABELS[origin] ?? origin;
}

function workOriginFilterValue(work: CreativeWork): string {
  return work.origin ?? "student";
}

export default function AssetsAdminPage() {
  const [works, setWorks] = useState<CreativeWork[]>([]);
  const [status, setStatus] = useState("");
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState("all");
  const [originFilter, setOriginFilter] = useState<WorkOrigin | "all">("all");
  const [uploadTitle, setUploadTitle] = useState("");
  const [targetStudentId, setTargetStudentId] = useState("");
  const [students, setStudents] = useState<ManagedStudent[]>([]);
  const [studentQuery, setStudentQuery] = useState("");
  const [uploading, setUploading] = useState(false);
  const [publishExample, setPublishExample] = useState(false);
  const [deployments, setDeployments] = useState<WorkDeployment[]>([]);
  const [publishUrls, setPublishUrls] = useState<Record<string, string>>({});
  const [trashed, setTrashed] = useState<CreativeWork[]>([]);
  const [retentionDays, setRetentionDays] = useState(30);
  const [uploadError, setUploadError] = useState("");
  const [lastUploaded, setLastUploaded] = useState<{ assetId: string; title: string } | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const refreshTrash = async () => {
    const session = currentSession();
    if (!session) return;
    const trash = await listTrashedWorks(session.accessToken);
    setTrashed(trash.works);
    setRetentionDays(trash.retentionDays);
  };

  const refresh = async () => {
    const session = currentSession();
    if (!session) return;
    const nextWorks = await listReviewWorks(session.accessToken);
    setWorks(nextWorks);
    const records = await Promise.all(nextWorks.filter((work) => work.kind === "webpage").map(async (work) => {
      try { return await listWorkDeployments(session.accessToken, work.assetId); } catch { return []; }
    }));
    setDeployments(records.flat());
    await refreshTrash();
  };

  useEffect(() => { void refresh().catch((error) => setStatus(error instanceof Error ? error.message : "无法读取作品资源。请刷新后重试。")).finally(() => setLoading(false)); }, []);
  useEffect(() => {
    const session = currentSession();
    if (!session) return;
    void listStudents(session.accessToken, session.organizationId, { enabled: true, limit: 100 }).then(setStudents).catch(() => setStudents([]));
  }, []);

  async function remove(work: CreativeWork) {
    const session = currentSession();
    if (!session || !window.confirm(`确定删除作品“${work.title}”吗？作品会移入回收站，30 天内可恢复。`)) return;
    try {
      await deleteWork(session.accessToken, work.assetId, "管理员在作品库删除");
      await refresh();
      setStatus("作品已移入回收站，30 天内可以恢复。");
    } catch { setStatus("删除失败，请确认管理员权限。"); }
  }

  async function restore(work: CreativeWork) {
    const session = currentSession();
    if (!session || !window.confirm(`确定恢复作品“${work.title}”吗？恢复后会回到原来的作品列表。`)) return;
    try {
      await restoreWork(session.accessToken, work.assetId);
      setTrashed((items) => items.filter((item) => item.assetId !== work.assetId));
      await refresh();
      setStatus("作品已恢复。");
    } catch { setStatus("恢复失败，请确认管理员权限。"); }
  }

  async function purge(work: CreativeWork) {
    const session = currentSession();
    if (!session || !window.confirm(`彻底删除作品“${work.title}”？此操作不可恢复：作品文件、封面、部署记录、评论和分享链接都会被永久删除，也不占用回收站保留期。`)) return;
    if (!window.confirm(`请再次确认：作品“${work.title}”彻底删除后无法找回，只能依赖备份。继续吗？`)) return;
    try {
      await purgeWork(session.accessToken, work.assetId);
      setTrashed((items) => items.filter((item) => item.assetId !== work.assetId));
      setStatus("作品已彻底删除。");
    } catch { setStatus("彻底删除失败，仅平台管理员可以执行。"); }
  }

  function retainedDays(work: CreativeWork): number {
    if (!work.deletedAt) return 0;
    const elapsed = (Date.now() - new Date(work.deletedAt).getTime()) / 86_400_000;
    if (!Number.isFinite(elapsed)) return 0;
    return Math.min(Math.max(Math.floor(elapsed), 0), retentionDays);
  }

  async function upload() {
    const session = currentSession();
    const files = Array.from(fileInput.current?.files ?? []);
    if (!session || files.length === 0) return setStatus("请先选择一个 .html 文件或 .zip 网站工程包。");
    setUploading(true);
    setUploadError("");
    setLastUploaded(null);
    try {
      let done = 0;
      let firstUploaded: { assetId: string; title: string } | null = null;
      const prepared: WorkDeployment[] = [];
      for (const file of files) {
        const result = await uploadExternalWork(session.accessToken, file, uploadTitle, targetStudentId);
        if (!firstUploaded) firstUploaded = { assetId: result.assetId, title: result.title || file.name };
        if (publishExample && !targetStudentId) await reviewWork(session.accessToken, result.assetId, "approved", true);
        if (result.deployment) prepared.push(result.deployment);
        done += 1;
      }
      setDeployments((current) => [...prepared, ...current]);
      setStatus(`${done} 件${targetStudentId ? "学生作品" : "平台作品"}已导入${publishExample && !targetStudentId ? "并已精选上架到作品墙。" : "，保存后可在作品管理中编辑和发布。"}`);
      setLastUploaded(firstUploaded);
      setUploadTitle("");
      if (fileInput.current) fileInput.current.value = "";
      await refresh();
    } catch (error) { setUploadError(error instanceof Error ? error.message : "作品导入失败。"); }
    finally { setUploading(false); }
  }

  async function publishDeployment(deployment: WorkDeployment) {
    const session = currentSession();
    const previewUrl = (publishUrls[deployment.deploymentId] ?? deployment.publishedUrl).trim();
    if (!session || !previewUrl) return setStatus("请先填写已部署网站的 HTTPS 访问地址。");
    try {
      const result = await publishWorkDeployment(session.accessToken, deployment.assetId, deployment.deploymentId, previewUrl);
      setDeployments((items) => items.map((item) => item.deploymentId === deployment.deploymentId ? result.deployment : item));
      setWorks((items) => items.map((work) => work.assetId === result.work.assetId ? result.work : work));
      setStatus("部署地址已登记，作品详情可安全预览该网站。");
    } catch (error) { setStatus(error instanceof Error ? error.message : "部署地址保存失败。请确认是 HTTPS 地址。"); }
  }

  const visibleStudents = students.filter((student) => !studentQuery.trim() || student.username.includes(studentQuery.trim()) || student.userId.includes(studentQuery.trim())).slice(0, 50);
  const visibleWorks = (filter === "all" ? works : works.filter((work) => work.kind === filter)).filter((work) => originFilter === "all" || workOriginFilterValue(work) === originFilter);
  const visibleDeployments = deployments.filter((deployment) => works.some((work) => work.assetId === deployment.assetId) || !works.length).slice(0, 30);

  return (
    <AdminShell active="/admin/assets">
      <AdminPageLayout eyebrow="ADD WORKS" title="添加作品" description="将管理员准备的作品文件加入平台，再到作品管理中编辑、发布和下架。" actions={<a className="admin-primary-button" href="/admin/courses">上传课件</a>}>
        <AdminSection title="添加作品文件" description="HTML 用于静态网页，ZIP 用于保存含数据库或后端的 Web 工程。导入后可以归属学生或作为平台作品。"><div className="settings-form"><label>作品名称（可选）<input value={uploadTitle} onChange={(event) => setUploadTitle(event.target.value)} placeholder="例如：太阳系探索网站" /></label><label>归属学生（可选，可搜索选择）<input value={studentQuery} onChange={(event) => setStudentQuery(event.target.value)} placeholder="输入学生账号或用户 ID 搜索" /><select value={targetStudentId} onChange={(event) => setTargetStudentId(event.target.value)}><option value="">不归属：作为平台作品</option>{visibleStudents.map((student) => <option key={student.userId} value={student.userId}>{student.username} · {student.classId ?? "未分班"}</option>)}</select></label><label className="api-editor__switches"><input type="checkbox" checked={publishExample} disabled={Boolean(targetStudentId)} onChange={(event) => setPublishExample(event.target.checked)} /> 作为平台作品：导入后直接精选上架到学生作品墙</label><label>选择文件（可多选）<input ref={fileInput} type="file" multiple accept=".html,.htm,.zip,text/html,application/zip" /></label><button type="button" className="admin-primary-button" disabled={uploading} onClick={() => void upload()}>{uploading ? "正在上传…" : "添加到作品库"}</button></div>{uploadError && <div className="admin-feedback" role="alert">{uploadError}</div>}{lastUploaded && <div className="admin-empty-action"><span>下一步：为「{lastUploaded.title}」补全标题、封面、年级和展示范围。</span><a className="admin-primary-button" href={`/admin/showcase?edit=${encodeURIComponent(lastUploaded.assetId)}`}>去编辑这件作品的资料 →</a></div>}</AdminSection>
        {visibleDeployments.length > 0 && <AdminSection title="作品预览登记" description="ZIP 包只做安全保存和解析，不会在平台服务器直接执行。请在独立沙箱或云服务部署，再登记 HTTPS 预览地址。"><div className="admin-log-table"><div className="admin-log-head"><span>作品</span><span>工程类型</span><span>依赖</span><span>环境变量模板</span><span>数据库</span><span>发布</span></div>{visibleDeployments.map((deployment) => <div key={deployment.deploymentId}><span>{works.find((work) => work.assetId === deployment.assetId)?.title ?? deployment.assetId}</span><span>{deployment.projectType}</span><span>{deployment.manifest.dependencies.length} 项</span><span>{Object.keys(deployment.envTemplate).slice(0, 3).join(", ") || "—"}</span><span>{deployment.manifest.hasDatabaseHint ? "需要" : "无"}</span><span><small>{deployment.state === "published" ? "已发布" : "待登记"}</small><input aria-label={`${deployment.deploymentId} HTTPS 预览地址`} value={publishUrls[deployment.deploymentId] ?? deployment.publishedUrl} onChange={(event) => setPublishUrls((current) => ({ ...current, [deployment.deploymentId]: event.target.value }))} placeholder="https://example.com" /><button type="button" onClick={() => void publishDeployment(deployment)}>{deployment.state === "published" ? "更新地址" : "登记发布"}</button></span></div>)}</div></AdminSection>}
        <AdminSection title="作品库" description="作品可在作品管理中发布和维护；删除会把作品移入下面的回收站，30 天内可恢复。" toolbar={<><label className="admin-toolbar__select">类型筛选<select value={filter} disabled={loading} onChange={(event) => setFilter(event.target.value)}><option value="all">全部类型</option><option value="webpage">网页</option><option value="image">图片</option><option value="music">音乐</option><option value="video">视频</option><option value="text">文字</option></select></label><label className="admin-toolbar__select">来源筛选<select value={originFilter} disabled={loading} onChange={(event) => setOriginFilter(event.target.value as WorkOrigin | "all")}><option value="all">全部来源</option><option value="student">学生创作</option><option value="teacher_upload">教师上传</option><option value="platform">平台示例</option></select></label></>}>{status && <div className="admin-feedback" role="status">{status}</div>}<div className="admin-log-table"><div className="admin-log-head"><span>作品</span><span>类型</span><span>来源</span><span>发布状态</span><span>操作</span></div>{loading ? <div><span>正在读取作品库…</span><span>—</span><span>—</span><span>—</span><span>—</span></div> : visibleWorks.map((work) => <div key={work.assetId}><span>{work.title}</span><span>{work.kind}</span><span>{workOriginLabel(work)} · {work.ownerUserId}{work.originRef ? ` · ${work.originRef}` : ""}</span><span>{work.reviewState === "approved" ? "已发布" : work.reviewState === "rejected" ? "已下架" : "待处理"}{work.featured ? " · 精选" : ""}</span><span><a href="/admin/showcase">作品管理</a><button type="button" onClick={() => void remove(work)}>删除</button></span></div>)}{!loading && visibleWorks.length === 0 && <div className="admin-empty-action"><span>暂无符合条件的作品</span><a href="/admin/showcase">去作品管理 →</a></div>}</div></AdminSection>
        <AdminSection title="回收站" description={`已删除的作品会在这里保留 ${retentionDays} 天，期间可以随时恢复；超过保留期后建议彻底删除。`}><div className="admin-log-table"><div className="admin-log-head"><span>作品</span><span>删除时间</span><span>删除人</span><span>保留期</span><span>操作</span></div>{trashed.map((work) => <div key={work.assetId}><span>{work.title}</span><span>{work.deletedAt ? new Date(work.deletedAt).toLocaleString("zh-CN") : "—"}</span><span>{work.deletedBy || "—"}{work.deletedReason ? ` · ${work.deletedReason}` : ""}</span><span>{retainedDays(work) >= retentionDays ? `已超过 ${retentionDays} 天，可彻底删除` : `已保留 ${retainedDays(work)}/${retentionDays} 天`}</span><span><button type="button" onClick={() => void restore(work)}>恢复</button><button type="button" onClick={() => void purge(work)}>彻底删除</button></span></div>)}{trashed.length === 0 && <div className="admin-empty-action"><span>回收站是空的</span><a href="/admin/showcase">去作品管理 →</a></div>}</div></AdminSection>
      </AdminPageLayout>
    </AdminShell>
  );
}
