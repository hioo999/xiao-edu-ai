"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";

import { AdminSection } from "../admin-page-layout";
import { DataTable, type DataTableColumn } from "../data-table";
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
  uploadWorkFolder,
  WorkDeployment,
  WorkOrigin,
} from "../../../../src/api-client";
import { resolveWorkCover } from "../../../../src/work-cover";

/** 「来源」列的展示文案：先说清出处，再补归属人。 */
const ORIGIN_LABELS: Record<string, string> = { student: "学生创作", teacher_upload: "教师上传", platform: "平台示例" };
/** 封面来源徽标。 */
const COVER_SOURCE_LABELS: Record<string, string> = { none: "无封面", manual: "手传封面", ai: "AI 生成", origin: "原图首帧", doc_embed: "课件首图", video_frame: "视频首帧" };
/** 标题来源徽标。 */
const TITLE_SOURCE_LABELS: Record<string, string> = { legacy: "历史标题", manual: "人工命名", filename_clean: "文件名规范化", fallback: "自动兜底" };
/** 一张 AI 生图的成本估算，仅用于批量操作前的确认弹窗。 */
const COVER_COST_YUAN = 0.2;

/** 回收站单批取多少件。接口上限 500，取 200 兼顾首屏与翻页次数。 */
const TRASH_PAGE = 200;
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
  if (source) return (
    <img
      src={source}
      alt={`${work.title}封面缩略图`}
      loading="lazy"
      style={{
        display: "block",
        width: 48,
        height: 36,
        flex: "0 0 48px",
        borderRadius: "var(--adm-r-sm)",
        objectFit: "cover",
        background: "var(--adm-gray-6)",
      }}
    />
  );
  return (
    <span
      aria-hidden="true"
      style={{
        display: "grid",
        width: 48,
        height: 36,
        flex: "0 0 48px",
        placeItems: "center",
        borderRadius: "var(--adm-r-sm)",
        color: "var(--adm-label-2)",
        background: "var(--adm-gray-6)",
        fontSize: "var(--adm-fs-footnote)",
        fontWeight: 600,
      }}
    >
      {KIND_ICONS[work.kind] ?? "✦"}
    </span>
  );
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
  /** 回收站按批取；上一批取满说明还有更早删的件。 */
  const [trashHasMore, setTrashHasMore] = useState(false);
  const [trashLoading, setTrashLoading] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const [lastUploaded, setLastUploaded] = useState<{ assetId: string; title: string } | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  /** 整个文件夹上传：老师交的作品通常是 index.html + css/ + js/ + assets/。 */
  const folderInput = useRef<HTMLInputElement>(null);
  const confirm = useConfirm();

  /** ``append = true`` 时接着往后取，用于「加载更多」；否则从头取。 */
  const refreshTrash = async (append = false) => {
    const session = currentSession();
    if (!session) return;
    if (append) setTrashLoading(true);
    try {
      const trash = await listTrashedWorks(session.accessToken, { offset: append ? trashed.length : 0, limit: TRASH_PAGE });
      setTrashed((current) => append ? [...current, ...trash.works] : trash.works);
      setRetentionDays(trash.retentionDays);
      setTrashHasMore(trash.works.length >= TRASH_PAGE);
    } finally {
      if (append) setTrashLoading(false);
    }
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
        const result = await uploadExternalWork(session.accessToken, file, uploadTitle, targetStudentId, publishExample && !targetStudentId, true);
        if (!firstUploaded) firstUploaded = { assetId: result.assetId, title: result.title || file.name };
        if (result.deployment) prepared.push(result.deployment);
        if (result.uploadMode === "document") documents += 1;
        done += 1;
      }
      setDeployments((current) => [...prepared, ...current]);
      const audience = targetStudentId ? "学生作品" : "平台作品";
      const extra = documents > 0
        ? `其中 ${documents} 份课件已自动排入封面与简介生成，发布后出现在展厅。`
        : (publishExample && !targetStudentId
          ? "并已精选上架到作品墙。"
          : "，已进入作品库「待处理」，在作品管理点「发布」即可上墙。");
      setStatus(`${done} 件${audience}已导入${extra}`);
      setLastUploaded(firstUploaded);
      setUploadTitle("");
      if (fileInput.current) fileInput.current.value = "";
      await refresh();
    } catch (error) { setUploadError(error instanceof Error ? error.message : "作品导入失败。"); }
    finally { setUploading(false); }
  }

  async function uploadFolder() {
    const session = currentSession();
    const files = Array.from(folderInput.current?.files ?? []);
    if (!session || files.length === 0) return setStatus("请先选择作品文件夹（里面要有 index.html）。");
    // 顶层目录名当作品名：老师选「太阳系大冒险」这个文件夹时，标题就该是这个。
    const first = (files[0] as File & { webkitRelativePath?: string }).webkitRelativePath ?? "";
    const folderName = first.includes("/") ? first.split("/")[0] : "作品文件夹";
    setUploading(true);
    setUploadError("");
    setLastUploaded(null);
    try {
      const result = await uploadWorkFolder(session.accessToken, files, folderName, {
        title: uploadTitle,
        ownerUserId: targetStudentId,
        publishAsExample: publishExample && !targetStudentId,
        submitForReview: true,
      });
      setLastUploaded({ assetId: result.assetId, title: result.title || folderName });
      setUploadTitle("");
      if (folderInput.current) folderInput.current.value = "";
      const published = result.reviewState === "approved";
      setStatus(
        `已导入 ${files.length} 个文件，入口页 ${result.previewUrl.split("/").pop() || "index.html"}。` +
        (published ? "已上架，作品墙可以直接打开。" : "已进入「待处理」，点「发布」后作品墙即可打开；编辑资料里可以先看预览。"),
      );
      await refresh();
    } catch (error) { setUploadError(error instanceof Error ? error.message : "作品文件夹导入失败。"); }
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

  const deploymentColumns: Array<DataTableColumn<WorkDeployment>> = [
    { key: "work", header: "作品", size: "minmax(0,2.2fr)", render: (row) => works.find((work) => work.assetId === row.assetId)?.title ?? row.assetId },
    { key: "projectType", header: "工程类型", size: "minmax(0,0.8fr)", render: (row) => row.projectType },
    { key: "dependencies", header: "依赖", size: "minmax(0,1fr)", render: (row) => `${row.manifest.dependencies.length} 项` },
    { key: "env", header: "环境变量模板", size: "minmax(0,1fr)", render: (row) => Object.keys(row.envTemplate).slice(0, 3).join(", ") || "—" },
    { key: "database", header: "数据库", size: "minmax(0,1fr)", render: (row) => row.manifest.hasDatabaseHint ? "需要" : "无" },
    {
      key: "actions",
      header: "发布",
      size: "auto",
      render: (row) => (
        <>
          <small className={`status-chip ${row.state === "published" ? "status-chip--good" : "status-chip--warn"}`}>
            {row.state === "published" ? "已发布" : "待登记"}
          </small>
          <input
            className="admin-toolbar__select"
            aria-label={`${row.deploymentId} HTTPS 预览地址`}
            value={publishUrls[row.deploymentId] ?? row.publishedUrl}
            onChange={(event) => setPublishUrls((current) => ({ ...current, [row.deploymentId]: event.target.value }))}
            placeholder="https://example.com"
          />
          <button type="button" onClick={() => void publishDeployment(row)}>{row.state === "published" ? "更新地址" : "登记发布"}</button>
        </>
      ),
    },
  ];

  const workColumns: Array<DataTableColumn<CreativeWork>> = [
    {
      key: "work",
      header: "作品",
      size: "minmax(0,2.4fr)",
      render: (work) => (
        <span style={{ display: "flex", alignItems: "center", gap: 9, minWidth: 0 }}>
          <WorkThumb work={work} />
          <span style={{ display: "grid", gap: 3, minWidth: 0 }}>
            <strong>{work.title}</strong>
            <span className="admin-inline-actions">
              <span className="status-chip">{COVER_SOURCE_LABELS[work.coverSource ?? "none"] ?? work.coverSource}</span>
              <span className={`status-chip ${work.summary ? "status-chip--good" : "status-chip--warn"}`}>{work.summary ? "有简介" : "缺简介"}</span>
              <span className="status-chip">{TITLE_SOURCE_LABELS[titleSourceOf(work)] ?? titleSourceOf(work)}</span>
              {work.coverLocked && <span className="status-chip status-chip--warn">封面已锁定</span>}
              {work.summaryLocked && <span className="status-chip status-chip--warn">简介已锁定</span>}
              {work.coverError && <span className="status-chip status-chip--bad" title={work.coverError}>封面生成失败</span>}
            </span>
          </span>
        </span>
      ),
    },
    { key: "kind", header: "类型", size: "minmax(0,1fr)", render: (work) => work.kind },
    { key: "origin", header: "来源", size: "minmax(0,1.2fr)", render: (work) => `${workOriginLabel(work)} · ${work.ownerUserId}${work.originRef ? ` · ${work.originRef}` : ""}` },
    {
      key: "reviewState",
      header: "发布状态",
      size: "minmax(0,1fr)",
      render: (work) => {
        const state = work.reviewState === "approved" ? "已发布" : work.reviewState === "rejected" ? "已下架" : "待处理";
        const tone = work.reviewState === "approved" ? "status-chip--good" : work.reviewState === "rejected" ? "status-chip--bad" : "status-chip--warn";
        return (
          <span>
            <span className={`status-chip ${tone}`}>{state}{work.featured ? " · 精选" : ""}</span>
            {work.reviewState === "rejected" && work.reviewNote
              ? <small style={{ display: "block", marginTop: 4, color: "var(--adm-label-2)", fontSize: 12 }} title={work.reviewNote}>下架原因：{work.reviewNote}</small>
              : null}
          </span>
        );
      },
    },
    {
      key: "actions",
      header: "操作",
      size: "auto",
      render: (work) => (
        <>
          <Link href="/admin/showcase">作品管理</Link>
          <button type="button" disabled={busyWorkId === work.assetId} onClick={() => void regenerateCover(work)}>{work.coverLocked ? "重生成封面（已锁定）" : "重生成封面"}</button>
          <button type="button" disabled={busyWorkId === work.assetId} onClick={() => void regenerateSummary(work)}>{work.summaryLocked ? "重生成简介（已锁定）" : "重生成简介"}</button>
          <button type="button" disabled={busyWorkId === work.assetId} onClick={() => void normalizeTitle(work)}>规范化标题</button>
          <button type="button" onClick={() => void remove(work)}>删除</button>
        </>
      ),
    },
  ];

  const trashColumns: Array<DataTableColumn<CreativeWork>> = [
    { key: "work", header: "作品", size: "minmax(0,2.4fr)", render: (work) => work.title },
    { key: "deletedAt", header: "删除时间", size: "minmax(0,1fr)", render: (work) => work.deletedAt ? new Date(work.deletedAt).toLocaleString("zh-CN") : "—" },
    { key: "deletedBy", header: "删除人", size: "minmax(0,1.2fr)", render: (work) => `${work.deletedBy || "—"}${work.deletedReason ? ` · ${work.deletedReason}` : ""}` },
    { key: "retention", header: "保留期", size: "minmax(0,1fr)", render: (work) => retainedDays(work) >= retentionDays ? `已超过 ${retentionDays} 天，可彻底删除` : `已保留 ${retainedDays(work)}/${retentionDays} 天` },
    {
      key: "actions",
      header: "操作",
      size: "auto",
      render: (work) => (
        <>
          <button type="button" onClick={() => void restore(work)}>恢复</button>
          <button type="button" className="is-danger" onClick={() => void purge(work)}>彻底删除</button>
        </>
      ),
    },
  ];

  return (
    <>
      <AdminSection
        title="封面与简介覆盖情况"
        description="自动生成由后台队列异步执行；失败只写备注，不会影响作品本身的发布状态。"
        toolbar={<button className="admin-secondary-button" type="button" onClick={() => { void refreshStats(); void refreshJobs(); }}>刷新统计</button>}
      >
        <div className="admin-metrics">
          <article><strong>{stats?.total ?? works.length}</strong><span>作品总数</span></article>
          <article><strong className={stats?.missingCover ? "admin-status--warn" : undefined}>{stats?.missingCover ?? "—"}</strong><span>缺封面</span></article>
          <article><strong className={stats?.missingSummary ? "admin-status--warn" : undefined}>{stats?.missingSummary ?? "—"}</strong><span>简介缺失</span></article>
          <article><strong className={stats && stats.todayCoverCalls >= stats.dailyLimit ? "admin-status--danger" : undefined}>{stats ? `${stats.todayCoverCalls}/${stats.dailyLimit}` : "—"}</strong><span>今日封面 / 上限</span></article>
          <article><strong>{pendingJobs}</strong><span>排队中</span></article>
          <article><strong className={failedJobs > 0 ? "admin-status--danger" : undefined}>{failedJobs}</strong><span>生成失败</span></article>
        </div>
        {(stats?.lastError || failedJobs > 0) && <p className="admin-section__note">最近一次失败原因：{stats?.lastError || jobs?.jobs.find((job) => job.state === "failed")?.error || "—"}</p>}
        <div className="admin-toolbar" role="group" aria-label="批量处理">
          <strong>批量处理</strong>
          <button className="admin-secondary-button" type="button" disabled={Boolean(batchBusy)} onClick={() => void runBatch("cover")}>{batchBusy === "cover" ? "正在排队…" : "批量补封面"}</button>
          <button className="admin-secondary-button" type="button" disabled={Boolean(batchBusy)} onClick={() => void runBatch("summary")}>{batchBusy === "summary" ? "正在排队…" : "批量补简介"}</button>
          <button className="admin-secondary-button" type="button" disabled={Boolean(batchBusy)} onClick={() => void runBatch("title")}>{batchBusy === "title" ? "正在排队…" : "批量规范化标题"}</button>
          <small>只处理缺封面 / 缺简介的作品；已锁定的会跳过。生成前会先算出预计数量与成本。</small>
        </div>
        {jobs && jobs.jobs.length > 0 && <div className="admin-inline-actions">
          <span className="status-chip">最近生成进度（{jobs.jobs.length} 条）</span>
          <span className="status-chip">排队 {jobs.jobs.filter((job) => job.state === "queued").length}</span>
          <span className="status-chip">生成中 {jobs.jobs.filter((job) => job.state === "running").length}</span>
          <span className="status-chip status-chip--good">已完成 {jobs.jobs.filter((job) => job.state === "succeeded").length}</span>
          <span className="status-chip status-chip--bad">失败 {failedJobs}</span>
        </div>}
      </AdminSection>

      <AdminSection
        title="添加作品"
        description="单个文件：HTML 与纯静态 ZIP 传完就能在作品详情页直接打开（ZIP 会自动解开，含 css / js / 图片一起生效）；PDF / DOCX / PPTX 当课件，导入后自动生成封面与简介。整个文件夹：index.html + css / js / 图片一起传，同样传完即可打开。"
        toolbar={<Link className="admin-primary-button" href="/admin/courses">上传课件</Link>}
      >
        <div className="settings-form">
          <label>作品名称（可选）<input value={uploadTitle} onChange={(event) => setUploadTitle(event.target.value)} placeholder="例如：太阳系探索网站" /></label>
          <label>归属学生（可选，可搜索选择）<input value={studentQuery} onChange={(event) => setStudentQuery(event.target.value)} placeholder="输入学生账号或用户 ID 搜索" /><select value={targetStudentId} onChange={(event) => setTargetStudentId(event.target.value)}><option value="">不归属：作为平台作品</option>{visibleStudents.map((student) => <option key={student.userId} value={student.userId}>{student.username} · {student.classId ?? "未分班"}</option>)}</select></label>
          <label className="admin-checkbox-row"><input type="checkbox" checked={publishExample} disabled={Boolean(targetStudentId)} onChange={(event) => setPublishExample(event.target.checked)} /> 导入后直接精选上架（不勾则先进「待处理」，在作品管理点发布）</label>
          <label>选择文件（可多选）<input ref={fileInput} type="file" multiple accept=".html,.htm,.zip,.pdf,.docx,.pptx,text/html,application/zip,application/pdf" /></label>
          <button type="button" className="admin-primary-button" disabled={uploading} onClick={() => void upload()}>{uploading ? "正在上传…" : "添加到作品库"}</button>
          <label className="admin-wide-field">
            上传整个文件夹（整包作品：index.html + css / js / 图片 / 字体，单包 ≤ 200MB）
            {/* webkitdirectory 不在标准属性表里，React 也只认小写形式；直接写会被 TS 拒。 */}
            <input ref={folderInput} type="file" multiple {...({ webkitdirectory: "", directory: "" } as Record<string, string>)} />
            <small style={{ color: "var(--adm-label-2)", fontSize: 12 }}>
              入口页优先取根目录的 index.html；文件夹里的 .php / .exe 之类会被直接拒收。顶层目录名会自动当作作品名。
            </small>
          </label>
          <button type="button" className="admin-secondary-button" disabled={uploading} onClick={() => void uploadFolder()}>{uploading ? "正在上传…" : "上传整个文件夹"}</button>
        </div>
        {uploadError && <div className="admin-feedback" role="alert">{uploadError}</div>}
        {lastUploaded && <div className="admin-empty-action"><span>下一步：为「{lastUploaded.title}」补全标题、封面、年级和展示范围。</span><Link className="admin-primary-button" href={`/admin/showcase?edit=${encodeURIComponent(lastUploaded.assetId)}`}>去编辑这件作品的资料 →</Link></div>}
      </AdminSection>

      {visibleDeployments.length > 0 && <AdminSection title="作品预览登记" description="只有要跑服务端的工程包（Node / Python）会走到这里：平台只做安全保存与解析，不在服务器上直接执行。请到独立沙箱或云服务部署，再登记 HTTPS 预览地址。纯静态网页包不用管这一步，上传后已经能直接打开。">
        <DataTable
          rows={visibleDeployments}
          columns={deploymentColumns}
          rowKey={(row) => row.deploymentId}
          pageSize={10}
          rowActionsLabel="作品预览登记"
          empty={<><strong>暂无部署登记</strong><span>导入 ZIP 工程后，在这里登记 HTTPS 预览地址。</span></>}
        />
      </AdminSection>}

      <AdminSection
        title="作品库"
        description="作品可在作品管理中发布和维护；删除会把作品移入下面的回收站，30 天内可恢复。"
        toolbar={<div className="admin-toolbar-group">
          <label className="admin-toolbar__select">类型筛选<select value={filter} disabled={loading} onChange={(event) => setFilter(event.target.value)}><option value="all">全部类型</option><option value="webpage">网页</option><option value="image">图片</option><option value="music">音乐</option><option value="video">视频</option><option value="document">课件</option><option value="text">文字</option></select></label>
          <label className="admin-toolbar__select">来源筛选<select value={originFilter} disabled={loading} onChange={(event) => setOriginFilter(event.target.value as WorkOrigin | "all")}><option value="all">全部来源</option><option value="student">学生创作</option><option value="teacher_upload">教师上传</option><option value="platform">平台示例</option></select></label>
          <label className="admin-toolbar__select">封面<select value={coverFilter} disabled={loading} onChange={(event) => setCoverFilter(event.target.value as "all" | "has" | "missing")}><option value="all">全部封面状态</option><option value="has">已有封面</option><option value="missing">缺封面</option></select></label>
          <label className="admin-toolbar__select">简介<select value={summaryFilter} disabled={loading} onChange={(event) => setSummaryFilter(event.target.value as "all" | "has" | "missing")}><option value="all">全部简介状态</option><option value="has">已有简介</option><option value="missing">简介缺失</option></select></label>
          <label className="admin-toolbar__select">标题来源<select value={titleFilter} disabled={loading} onChange={(event) => setTitleFilter(event.target.value)}><option value="all">全部标题来源</option><option value="legacy">历史标题</option><option value="manual">人工命名</option><option value="filename_clean">文件名规范化</option><option value="fallback">自动兜底</option></select></label>
        </div>}
      >
        {status && <div className="admin-feedback" role="status">{status}</div>}
        <DataTable
          rows={visibleWorks}
          columns={workColumns}
          rowKey={(work) => work.assetId}
          loading={loading}
          loadingText="正在读取作品库…"
          rowActionsLabel="作品库"
          empty={<><strong>暂无符合条件的作品</strong><Link href="/admin/showcase">去作品管理 →</Link></>}
        />
        <p className="admin-section__note">当前筛选出 {visibleWorks.length} 件 / 共 {works.length} 件。缩略图与展厅使用同一套封面回退规则，这里看到的就是访客看到的。</p>
      </AdminSection>

      <AdminSection title="回收站" description={`已删除的作品会在这里保留 ${retentionDays} 天，期间可以随时恢复；超过保留期后建议彻底删除。${trashHasMore ? `已加载最近 ${trashed.length} 件，更早删的还在后面。` : ""}`}>
        <DataTable
          rows={trashed}
          columns={trashColumns}
          rowKey={(work) => work.assetId}
          pageSize={10}
          rowActionsLabel="回收站"
          empty={<><strong>回收站是空的</strong><Link href="/admin/showcase">去作品管理 →</Link></>}
        />
        {trashHasMore && (
          <div className="admin-inline-actions" style={{ marginTop: 10 }}>
            <button className="admin-secondary-button" type="button" disabled={trashLoading} onClick={() => void refreshTrash(true)}>
              {trashLoading ? "读取中…" : "加载更多已删除作品"}
            </button>
            <small style={{ color: "var(--adm-label-2)" }}>回收站按删除时间倒序，30 天后由后台任务清理。</small>
          </div>
        )}
      </AdminSection>
      {confirm.node}
    </>
  );
}
