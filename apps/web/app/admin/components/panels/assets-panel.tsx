"use client";

import { useEffect, useRef, useState } from "react";

import { AdminPageLayout, AdminSection } from "../admin-page-layout";
import { useConfirm } from "../admin-ui-kit";
import { useWorkMediaUrl } from "../../../components/use-work-media-url";
import {
  batchEnrichment,
  CreativeWork,
  currentSession,
  deleteWork,
  EnrichmentJobList,
  EnrichmentMode,
  EnrichmentStats,
  getEnrichmentStats,
  listEnrichmentJobs,
  listReviewWorks,
  listStudents,
  ManagedStudent,
  listWorkDeployments,
  listTrashedWorks,
  normalizeWorkTitle,
  publishWorkDeployment,
  purgeWork,
  regenerateWorkCover,
  regenerateWorkSummary,
  restoreWork,
  uploadExternalWork,
  WorkDeployment,
  WorkOrigin,
} from "../../../../src/api-client";
import { resolveWorkCover } from "../../../../src/work-cover";
import styles from "../../assets/assets.module.css";

/** 「来源」列的展示文案：先说清出处，再补归属人。 */
const ORIGIN_LABELS: Record<string, string> = { student: "学生创作", teacher_upload: "教师上传", platform: "平台示例" };
/** 封面来源徽标。 */
const COVER_SOURCE_LABELS: Record<string, string> = { none: "无封面", manual: "手传封面", ai: "AI 生成", origin: "原图首帧", doc_embed: "课件首图", video_frame: "视频首帧" };
/** 标题来源徽标。 */
const TITLE_SOURCE_LABELS: Record<string, string> = { legacy: "历史标题", manual: "人工命名", filename_clean: "文件名规范化", fallback: "自动兜底" };
/** 一张 AI 生图的成本估算，仅用于批量操作前的确认弹窗。 */
const COVER_COST_YUAN = 0.2;
const KIND_ICONS: Record<string, string> = { webpage: "⌘", image: "◉", music: "♫", video: "▶", document: "▤", text: "✎" };

function workOriginLabel(work: CreativeWork): string {
  const origin = work.origin ?? "student";
  return ORIGIN_LABELS[origin] ?? origin;
}

function workOriginFilterValue(work: CreativeWork): string {
  return work.origin ?? "student";
}

function titleSourceOf(work: CreativeWork): string {
  return work.titleSource || "legacy";
}

function hasCover(work: CreativeWork): boolean {
  return Boolean((work.coverMediaUrl || work.coverUrl || "").trim()) || (work.coverSource ?? "none") !== "none";
}

/** 48×36 缩略图：与展厅同一套四级回退，管理端看到的和访客看到的是同一张图。 */
function WorkThumb({ work }: { work: CreativeWork }) {
  const source = useWorkMediaUrl(resolveWorkCover(work).source);
  if (source) return <img className={styles.thumb} src={source} alt={`${work.title}封面缩略图`} loading="lazy" />;
  return <span className={styles.thumbFallback} aria-hidden="true">{KIND_ICONS[work.kind] ?? "✦"}</span>;
}

export function AssetsImportPanel() {
  const [works, setWorks] = useState<CreativeWork[]>([]);
  const [status, setStatus] = useState("");
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState("all");
  const [originFilter, setOriginFilter] = useState<WorkOrigin | "all">("all");
  const [coverFilter, setCoverFilter] = useState<"all" | "has" | "missing">("all");
  const [summaryFilter, setSummaryFilter] = useState<"all" | "has" | "missing">("all");
  const [titleFilter, setTitleFilter] = useState("all");
  const [stats, setStats] = useState<EnrichmentStats | null>(null);
  const [jobs, setJobs] = useState<EnrichmentJobList | null>(null);
  const [busyWorkId, setBusyWorkId] = useState("");
  const [batchBusy, setBatchBusy] = useState<EnrichmentMode | "">("");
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
  const confirm = useConfirm();

  const refreshTrash = async () => {
    const session = currentSession();
    if (!session) return;
    const trash = await listTrashedWorks(session.accessToken);
    setTrashed(trash.works);
    setRetentionDays(trash.retentionDays);
  };

  const refreshStats = async () => {
    const session = currentSession();
    if (!session) return;
    try { setStats(await getEnrichmentStats(session.accessToken)); } catch { setStats(null); }
  };

  const refreshJobs = async () => {
    const session = currentSession();
    if (!session) return;
    try { setJobs(await listEnrichmentJobs(session.accessToken, { limit: 20 })); } catch { setJobs(null); }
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
    await refreshStats();
    await refreshJobs();
  };

  useEffect(() => { void refresh().catch((error) => setStatus(error instanceof Error ? error.message : "无法读取作品资源。请刷新后重试。")).finally(() => setLoading(false)); }, []);
  useEffect(() => {
    const session = currentSession();
    if (!session) return;
    void listStudents(session.accessToken, session.organizationId, { enabled: true, limit: 100 }).then(setStudents).catch(() => setStudents([]));
  }, []);

  function remove(work: CreativeWork) {
    const session = currentSession();
    if (!session) return;
    confirm.ask({
      title: `删除「${work.title}」？`,
      description: "作品会移入回收站，30 天内可以恢复；展厅与分享链接会立即失效。",
      confirmText: "移入回收站",
      destructive: true,
      run: async () => {
        try {
          await deleteWork(session.accessToken, work.assetId, "管理员在作品库删除");
          await refresh();
          setStatus("作品已移入回收站，30 天内可以恢复。");
        } catch { setStatus("删除失败，请确认管理员权限。"); }
      },
    });
  }

  function restore(work: CreativeWork) {
    const session = currentSession();
    if (!session) return;
    confirm.ask({
      title: `恢复「${work.title}」？`,
      description: "恢复后会回到原来的作品列表，展厅与分享链接重新可见。",
      confirmText: "恢复作品",
      run: async () => {
        try {
          await restoreWork(session.accessToken, work.assetId);
          setTrashed((items) => items.filter((item) => item.assetId !== work.assetId));
          await refresh();
          setStatus("作品已恢复。");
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

  function retainedDays(work: CreativeWork): number {
    if (!work.deletedAt) return 0;
    const elapsed = (Date.now() - new Date(work.deletedAt).getTime()) / 86_400_000;
    if (!Number.isFinite(elapsed)) return 0;
    return Math.min(Math.max(Math.floor(elapsed), 0), retentionDays);
  }

  /** 单件重生成封面。已锁定的封面要先确认，避免一键覆盖掉老师手传的图。 */
  function regenerateCover(work: CreativeWork) {
    const session = currentSession();
    if (!session) return;
    const force = Boolean(work.coverLocked);
    const run = async () => {
      setBusyWorkId(work.assetId);
      setStatus("");
      try {
        const accepted = await regenerateWorkCover(session.accessToken, work.assetId, { force });
        setStatus(accepted.deduplicated ? `「${work.title}」已在生成队列里，稍等片刻就会出现在展厅。` : `已为「${work.title}」排入封面生成，作业 ${accepted.jobId.slice(0, 8)}…`);
        await refresh();
      } catch (error) { setStatus(error instanceof Error ? error.message : "封面生成请求失败。"); }
      finally { setBusyWorkId(""); }
    };
    if (!force) { void run(); return; }
    confirm.ask({
      title: "覆盖已锁定的封面？",
      description: `「${work.title}」的封面已被锁定（通常是老师手传）。继续会覆盖现有封面并生成一张新图，约 ${COVER_COST_YUAN} 元。`,
      confirmText: "覆盖并生成",
      destructive: true,
      run,
    });
  }

  /** 单件重生成简介。 */
  function regenerateSummary(work: CreativeWork) {
    const session = currentSession();
    if (!session) return;
    const force = Boolean(work.summaryLocked);
    const run = async () => {
      setBusyWorkId(work.assetId);
      setStatus("");
      try {
        const accepted = await regenerateWorkSummary(session.accessToken, work.assetId, { force });
        setStatus(accepted.deduplicated ? `「${work.title}」已在生成队列里，稍等片刻就能看到简介。` : `已为「${work.title}」排入简介生成，作业 ${accepted.jobId.slice(0, 8)}…`);
        await refresh();
      } catch (error) { setStatus(error instanceof Error ? error.message : "简介生成请求失败。"); }
      finally { setBusyWorkId(""); }
    };
    if (!force) { void run(); return; }
    confirm.ask({
      title: "覆盖已锁定的简介？",
      description: `「${work.title}」的简介已被锁定（通常是人工润色过的）。继续会覆盖现有简介，不额外计费。`,
      confirmText: "覆盖并生成",
      destructive: true,
      run,
    });
  }

  /** 规范化标题：先预览会改成什么，再确认落库。 */
  async function normalizeTitle(work: CreativeWork) {
    const session = currentSession();
    if (!session) return;
    setBusyWorkId(work.assetId);
    setStatus("");
    try {
      const preview = await normalizeWorkTitle(session.accessToken, work.assetId, false);
      if (!preview.looksLikeFilename && preview.after === work.title) {
        setStatus(`「${work.title}」的标题已经是人写的，不需要规范化。`);
        return;
      }
      confirm.ask({
        title: "规范化标题？",
        description: `「${preview.before}」将改为「${preview.after}」。`,
        confirmText: "确认修改",
        run: async () => {
          try {
            const applied = await normalizeWorkTitle(session.accessToken, work.assetId, true);
            setStatus(applied.applied ? `标题已改为「${applied.after}」。` : "标题没有变化。");
            await refresh();
          } catch (error) { setStatus(error instanceof Error ? error.message : "标题规范化失败。"); }
        },
      });
    } catch (error) { setStatus(error instanceof Error ? error.message : "标题规范化失败。"); }
    finally { setBusyWorkId(""); }
  }

  /**
   * 批量操作：先 dryRun 拿到「会影响多少件」，把成本写在确认弹窗里，
   * 老师确认之后才真正排队——生图是花钱的动作，不能点一下就跑。
   */
  async function runBatch(mode: EnrichmentMode) {
    const session = currentSession();
    if (!session) return;
    setBatchBusy(mode);
    setStatus("");
    try {
      const preview = await batchEnrichment(session.accessToken, { mode, limit: 50, dryRun: true });
      if (preview.queued === 0) {
        setStatus(mode === "title" ? "没有需要规范化的标题。" : "没有需要补封面/简介的作品，作品库已经齐了。");
        return;
      }
      const description = mode === "cover"
        ? `本次预计 ${preview.queued} 张生图 ≈ ${(preview.queued * COVER_COST_YUAN).toFixed(1)} 元，确认开始生成吗？`
        : mode === "summary"
          ? `本次预计为 ${preview.queued} 件作品生成简介（不生成图片，不额外计费），确认开始吗？`
          : `本次预计规范化 ${preview.queued} 个标题，确认继续吗？`;
      confirm.ask({
        title: mode === "cover" ? "批量生成封面" : mode === "summary" ? "批量生成简介" : "批量规范化标题",
        description,
        confirmText: "开始处理",
        destructive: mode === "cover",
        run: async () => {
          try {
            const result = await batchEnrichment(session.accessToken, { mode, limit: 50 });
            setStatus(`已排队 ${result.queued} 件${result.skipped ? `，跳过 ${result.skipped} 件（已锁定或次数用满）` : ""}。生成完成后刷新页面即可看到结果。`);
            await refresh();
          } catch (error) { setStatus(error instanceof Error ? error.message : "批量处理失败。"); }
        },
      });
    } catch (error) { setStatus(error instanceof Error ? error.message : "批量处理失败。"); }
    finally { setBatchBusy(""); }
  }

  async function upload() {
    const session = currentSession();
    const files = Array.from(fileInput.current?.files ?? []);
    if (!session || files.length === 0) return setStatus("请先选择一个 .html / .zip 作品文件，或 .pdf / .docx / .pptx 课件。");
    setUploading(true);
    setUploadError("");
    setLastUploaded(null);
    try {
      let done = 0;
      let documents = 0;
      let firstUploaded: { assetId: string; title: string } | null = null;
      const prepared: WorkDeployment[] = [];
      for (const file of files) {
        const result = await uploadExternalWork(session.accessToken, file, uploadTitle, targetStudentId, publishExample && !targetStudentId);
        if (!firstUploaded) firstUploaded = { assetId: result.assetId, title: result.title || file.name };
        if (result.deployment) prepared.push(result.deployment);
        if (result.uploadMode === "document") documents += 1;
        done += 1;
      }
      setDeployments((current) => [...prepared, ...current]);
      const audience = targetStudentId ? "学生作品" : "平台作品";
      const extra = documents > 0 ? `其中 ${documents} 份课件已自动排入封面与简介生成，稍后会出现在展厅。` : (publishExample && !targetStudentId ? "并已精选上架到作品墙。" : "，保存后可在作品管理中编辑和发布。");
      setStatus(`${done} 件${audience}已导入${extra}`);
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
  const visibleWorks = (filter === "all" ? works : works.filter((work) => work.kind === filter))
    .filter((work) => originFilter === "all" || workOriginFilterValue(work) === originFilter)
    .filter((work) => coverFilter === "all" || (coverFilter === "has" ? hasCover(work) : !hasCover(work)))
    .filter((work) => summaryFilter === "all" || (summaryFilter === "has" ? Boolean(work.summary) : !work.summary))
    .filter((work) => titleFilter === "all" || titleSourceOf(work) === titleFilter);
  const visibleDeployments = deployments.filter((deployment) => works.some((work) => work.assetId === deployment.assetId) || !works.length).slice(0, 30);
  const pendingJobs = jobs?.jobs.filter((job) => job.state === "queued" || job.state === "running").length ?? 0;
  const failedJobs = jobs?.jobs.filter((job) => job.state === "failed").length ?? 0;

  return (
    <>
    <AdminPageLayout eyebrow="ADD WORKS" title="添加作品" description="将管理员准备的作品文件加入平台，再到作品管理中编辑、发布和下架。" actions={<a className="admin-primary-button" href="/admin/courses">上传课件</a>}>
        <AdminSection title="封面与简介覆盖情况" description="自动生成由后台队列异步执行；失败只写备注，不会影响作品本身的发布状态。" toolbar={<div className={styles.actions}><button type="button" onClick={() => { void refreshStats(); void refreshJobs(); }}>刷新统计</button></div>}>
          <div className={styles.statsBar}>
            <div className={styles.statItem}><strong>{stats?.total ?? works.length}</strong><span>作品总数</span></div>
            <div className={styles.statItem} data-warn={Boolean(stats?.missingCover)}><strong>{stats?.missingCover ?? "—"}</strong><span>缺封面</span></div>
            <div className={styles.statItem} data-warn={Boolean(stats?.missingSummary)}><strong>{stats?.missingSummary ?? "—"}</strong><span>简介缺失</span></div>
            <div className={styles.statItem} data-alert={Boolean(stats && stats.todayCoverCalls >= stats.dailyLimit)}><strong>{stats ? `${stats.todayCoverCalls}/${stats.dailyLimit}` : "—"}</strong><span>今日封面 / 上限</span></div>
            <div className={styles.statItem}><strong>{pendingJobs}</strong><span>排队中</span></div>
            <div className={styles.statItem} data-alert={failedJobs > 0}><strong>{failedJobs}</strong><span>生成失败</span></div>
          </div>
          {(stats?.lastError || failedJobs > 0) && <p className={styles.filterHint}>最近一次失败原因：{stats?.lastError || jobs?.jobs.find((job) => job.state === "failed")?.error || "—"}</p>}
          <div className={styles.batchBar}>
            <strong>批量处理</strong>
            <button type="button" disabled={Boolean(batchBusy)} onClick={() => void runBatch("cover")}>{batchBusy === "cover" ? "正在排队…" : "批量补封面"}</button>
            <button type="button" disabled={Boolean(batchBusy)} onClick={() => void runBatch("summary")}>{batchBusy === "summary" ? "正在排队…" : "批量补简介"}</button>
            <button type="button" disabled={Boolean(batchBusy)} onClick={() => void runBatch("title")}>{batchBusy === "title" ? "正在排队…" : "批量规范化标题"}</button>
            <small>只处理缺封面 / 缺简介的作品；已锁定的会跳过。生成前会先算出预计数量与成本。</small>
          </div>
          {jobs && jobs.jobs.length > 0 && <div className={styles.jobBar}>
            <span>最近生成进度（{jobs.jobs.length} 条）</span>
            <span>排队 {jobs.jobs.filter((job) => job.state === "queued").length}</span>
            <span>生成中 {jobs.jobs.filter((job) => job.state === "running").length}</span>
            <span>已完成 {jobs.jobs.filter((job) => job.state === "succeeded").length}</span>
            <span className={styles.failed}>失败 {failedJobs}</span>
          </div>}
        </AdminSection>

        <AdminSection title="添加作品文件" description="HTML 用于静态网页，ZIP 用于保存含数据库或后端的 Web 工程；PDF / DOCX / PPTX 作为课件进展厅，导入后会自动生成封面与简介。"><div className="settings-form"><label>作品名称（可选）<input value={uploadTitle} onChange={(event) => setUploadTitle(event.target.value)} placeholder="例如：太阳系探索网站" /></label><label>归属学生（可选，可搜索选择）<input value={studentQuery} onChange={(event) => setStudentQuery(event.target.value)} placeholder="输入学生账号或用户 ID 搜索" /><select value={targetStudentId} onChange={(event) => setTargetStudentId(event.target.value)}><option value="">不归属：作为平台作品</option>{visibleStudents.map((student) => <option key={student.userId} value={student.userId}>{student.username} · {student.classId ?? "未分班"}</option>)}</select></label><label className="api-editor__switches"><input type="checkbox" checked={publishExample} disabled={Boolean(targetStudentId)} onChange={(event) => setPublishExample(event.target.checked)} /> 作为平台作品：导入后直接精选上架到学生作品墙</label><label>选择文件（可多选）<input ref={fileInput} type="file" multiple accept=".html,.htm,.zip,.pdf,.docx,.pptx,text/html,application/zip,application/pdf" /></label><button type="button" className="admin-primary-button" disabled={uploading} onClick={() => void upload()}>{uploading ? "正在上传…" : "添加到作品库"}</button></div>{uploadError && <div className="admin-feedback" role="alert">{uploadError}</div>}{lastUploaded && <div className="admin-empty-action"><span>下一步：为「{lastUploaded.title}」补全标题、封面、年级和展示范围。</span><a className="admin-primary-button" href={`/admin/showcase?edit=${encodeURIComponent(lastUploaded.assetId)}`}>去编辑这件作品的资料 →</a></div>}</AdminSection>

        {visibleDeployments.length > 0 && <AdminSection title="作品预览登记" description="ZIP 包只做安全保存和解析，不会在平台服务器直接执行。请在独立沙箱或云服务部署，再登记 HTTPS 预览地址。"><div className="admin-log-table" data-cols="6"><div className="admin-log-head"><span>作品</span><span>工程类型</span><span>依赖</span><span>环境变量模板</span><span>数据库</span><span>发布</span></div>{visibleDeployments.map((deployment) => <div key={deployment.deploymentId}><span>{works.find((work) => work.assetId === deployment.assetId)?.title ?? deployment.assetId}</span><span>{deployment.projectType}</span><span>{deployment.manifest.dependencies.length} 项</span><span>{Object.keys(deployment.envTemplate).slice(0, 3).join(", ") || "—"}</span><span>{deployment.manifest.hasDatabaseHint ? "需要" : "无"}</span><span><small>{deployment.state === "published" ? "已发布" : "待登记"}</small><input aria-label={`${deployment.deploymentId} HTTPS 预览地址`} value={publishUrls[deployment.deploymentId] ?? deployment.publishedUrl} onChange={(event) => setPublishUrls((current) => ({ ...current, [deployment.deploymentId]: event.target.value }))} placeholder="https://example.com" /><button type="button" onClick={() => void publishDeployment(deployment)}>{deployment.state === "published" ? "更新地址" : "登记发布"}</button></span></div>)}</div></AdminSection>}

        <AdminSection
          title="作品库"
          description="作品可在作品管理中发布和维护；删除会把作品移入下面的回收站，30 天内可恢复。"
          toolbar={<>
            <label className="admin-toolbar__select">类型筛选<select value={filter} disabled={loading} onChange={(event) => setFilter(event.target.value)}><option value="all">全部类型</option><option value="webpage">网页</option><option value="image">图片</option><option value="music">音乐</option><option value="video">视频</option><option value="document">课件</option><option value="text">文字</option></select></label>
            <label className="admin-toolbar__select">来源筛选<select value={originFilter} disabled={loading} onChange={(event) => setOriginFilter(event.target.value as WorkOrigin | "all")}><option value="all">全部来源</option><option value="student">学生创作</option><option value="teacher_upload">教师上传</option><option value="platform">平台示例</option></select></label>
            <label className="admin-toolbar__select">封面<select value={coverFilter} disabled={loading} onChange={(event) => setCoverFilter(event.target.value as "all" | "has" | "missing")}><option value="all">全部封面状态</option><option value="has">已有封面</option><option value="missing">缺封面</option></select></label>
            <label className="admin-toolbar__select">简介<select value={summaryFilter} disabled={loading} onChange={(event) => setSummaryFilter(event.target.value as "all" | "has" | "missing")}><option value="all">全部简介状态</option><option value="has">已有简介</option><option value="missing">简介缺失</option></select></label>
            <label className="admin-toolbar__select">标题来源<select value={titleFilter} disabled={loading} onChange={(event) => setTitleFilter(event.target.value)}><option value="all">全部标题来源</option><option value="legacy">历史标题</option><option value="manual">人工命名</option><option value="filename_clean">文件名规范化</option><option value="fallback">自动兜底</option></select></label>
          </>}
        >
          {status && <div className="admin-feedback" role="status">{status}</div>}
          <div className="admin-log-table">
            <div className="admin-log-head"><span>作品</span><span>类型</span><span>来源</span><span>发布状态</span><span>操作</span></div>
            {loading ? <div><span>正在读取作品库…</span><span>—</span><span>—</span><span>—</span><span>—</span></div> : visibleWorks.map((work) => (
              <div key={work.assetId}>
                <span className={styles.workCell}>
                  <WorkThumb work={work} />
                  <span className={styles.cellText}>
                    <span className={styles.workTitle}>{work.title}</span>
                    <span className={styles.tagRow}>
                      <span className={styles.tag}>{COVER_SOURCE_LABELS[work.coverSource ?? "none"] ?? work.coverSource}</span>
                      <span className={styles.tag}>{work.summary ? "有简介" : "缺简介"}</span>
                      <span className={styles.tag}>{TITLE_SOURCE_LABELS[titleSourceOf(work)] ?? titleSourceOf(work)}</span>
                      {work.coverLocked && <span className={`${styles.tag} ${styles.tagLocked}`}>封面已锁定</span>}
                      {work.summaryLocked && <span className={`${styles.tag} ${styles.tagLocked}`}>简介已锁定</span>}
                      {work.coverError && <span className={`${styles.tag} ${styles.tagError}`} title={work.coverError}>封面生成失败</span>}
                    </span>
                  </span>
                </span>
                <span>{work.kind}</span>
                <span>{workOriginLabel(work)} · {work.ownerUserId}{work.originRef ? ` · ${work.originRef}` : ""}</span>
                <span>{work.reviewState === "approved" ? "已发布" : work.reviewState === "rejected" ? "已下架" : "待处理"}{work.featured ? " · 精选" : ""}</span>
                <span className={styles.actions}>
                  <a href="/admin/showcase">作品管理</a>
                  <button type="button" disabled={busyWorkId === work.assetId} onClick={() => void regenerateCover(work)}>{work.coverLocked ? "重生成封面（已锁定）" : "重生成封面"}</button>
                  <button type="button" disabled={busyWorkId === work.assetId} onClick={() => void regenerateSummary(work)}>{work.summaryLocked ? "重生成简介（已锁定）" : "重生成简介"}</button>
                  <button type="button" disabled={busyWorkId === work.assetId} onClick={() => void normalizeTitle(work)}>规范化标题</button>
                  <button type="button" onClick={() => void remove(work)}>删除</button>
                </span>
              </div>
            ))}
            {!loading && visibleWorks.length === 0 && <div className="admin-empty-action"><span>暂无符合条件的作品</span><a href="/admin/showcase">去作品管理 →</a></div>}
          </div>
          <p className={styles.filterHint}>当前筛选出 {visibleWorks.length} 件 / 共 {works.length} 件。缩略图与展厅使用同一套封面回退规则，这里看到的就是访客看到的。</p>
        </AdminSection>

        <AdminSection title="回收站" description={`已删除的作品会在这里保留 ${retentionDays} 天，期间可以随时恢复；超过保留期后建议彻底删除。`}><div className="admin-log-table"><div className="admin-log-head"><span>作品</span><span>删除时间</span><span>删除人</span><span>保留期</span><span>操作</span></div>{trashed.map((work) => <div key={work.assetId}><span>{work.title}</span><span>{work.deletedAt ? new Date(work.deletedAt).toLocaleString("zh-CN") : "—"}</span><span>{work.deletedBy || "—"}{work.deletedReason ? ` · ${work.deletedReason}` : ""}</span><span>{retainedDays(work) >= retentionDays ? `已超过 ${retentionDays} 天，可彻底删除` : `已保留 ${retainedDays(work)}/${retentionDays} 天`}</span><span><button type="button" onClick={() => void restore(work)}>恢复</button><button type="button" className="is-danger" onClick={() => void purge(work)}>彻底删除</button></span></div>)}{trashed.length === 0 && <div className="admin-empty-action"><span>回收站是空的</span><a href="/admin/showcase">去作品管理 →</a></div>}</div></AdminSection>
      </AdminPageLayout>
      {confirm.node}
    </>
  );
}
