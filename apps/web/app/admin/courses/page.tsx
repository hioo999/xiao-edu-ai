"use client";

import { ChangeEvent, FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { Download, Upload } from "lucide-react";

import { AdminPageLayout, AdminSection } from "../components/admin-page-layout";
import { DataTable, type DataTableColumn } from "../components/data-table";
import { useQueryValue, useTabFromQuery } from "../components/use-query-tab";
import { ConfirmDialog, Drawer, Tabs, useAdminToast, useConfirm } from "../components/admin-ui-kit";
import {
  archiveCourse,
  currentSession,
  deleteCourse,
  deleteCourseMaterial,
  downloadCourseExport,
  getCourse,
  downloadCourseMaterial,
  listClassrooms,
  listCourseMaterials,
  listCourseReviewQueue,
  listCourseVersions,
  listCourses,
  ManagedClassroom,
  ManagedCourse,
  CourseMaterial,
  CourseVersionSummary,
  publishCourse,
  replaceCourseMaterial,
  restoreCourseVersion,
  reviewCourse,
  saveCourse,
  submitCourseReview,
  unpublishCourse,
  unarchiveCourse,
  uploadCourseMaterial,
} from "../../../src/api-client";

const ACCEPTED = ".pdf,.png,.jpg,.jpeg,.webp,.gif,.mp4,.webm,.doc,.docx,.ppt,.pptx,.xls,.xlsx,.zip";
const MAX_BYTES = 50 * 1024 * 1024;

/** 审核状态中文名。后端存的是 draft / pending_review / approved / rejected。 */
const REVIEW_LABELS: Record<string, string> = {
  draft: "未送审",
  pending_review: "待审核",
  approved: "已通过",
  rejected: "已驳回",
};

function reviewLabel(status: string | undefined): string {
  return REVIEW_LABELS[status ?? "draft"] ?? status ?? "未送审";
}

/** 把 MIME 换成人话，避免表格里出现 application/vnd.openxmlformats-… */
function friendlyType(material: CourseMaterial): string {
  const extension = material.filename.split(".").pop()?.toLowerCase() ?? "";
  const byExtension: Record<string, string> = {
    pdf: "PDF",
    png: "图片",
    jpg: "图片",
    jpeg: "图片",
    webp: "图片",
    gif: "图片",
    mp4: "视频",
    webm: "视频",
    doc: "Word",
    docx: "Word",
    ppt: "PPT",
    pptx: "PPT",
    xls: "表格",
    xlsx: "表格",
    zip: "压缩包",
  };
  if (byExtension[extension]) return byExtension[extension];
  if (material.contentType.startsWith("image/")) return "图片";
  if (material.contentType.startsWith("video/")) return "视频";
  return material.contentType || "未知";
}

function formatSize(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

/** 新课程的编号：服务端只要求唯一，用时间戳 + 随机后缀，肉眼也能看出创建先后。 */
function newCourseId(): string {
  return `course-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
}

type Tab = "materials" | "courses" | "review";

export default function CoursesAdminPage() {
  const [tab, setTab] = useState<Tab>("materials");
  // 外壳常驻后同路径只改 query 不会重挂载，必须订阅 searchParams。
  useTabFromQuery<Tab>(["materials", "courses", "review"] as const, setTab, "materials");
  const requestedTab = useQueryValue("tab");
  /**
   * 一门课都没有时，课件 tab 只是个空壳（没课程就没法传课件）。
   * 首次加载遇到空库自动落到「课程管理」，否则管理员看到「暂无课程」也不知道下一步点哪。
   */
  const [autoJumped, setAutoJumped] = useState(false);

  const [courses, setCourses] = useState<ManagedCourse[]>([]);
  const [reviewQueue, setReviewQueue] = useState<ManagedCourse[]>([]);
  const [classrooms, setClassrooms] = useState<ManagedClassroom[]>([]);
  const [selectedCourseId, setSelectedCourseId] = useState("");
  const [materials, setMaterials] = useState<CourseMaterial[]>([]);
  const [coursesLoading, setCoursesLoading] = useState(true);
  const [materialsLoading, setMaterialsLoading] = useState(false);
  const [status, setStatus] = useState("");
  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadCourseId, setUploadCourseId] = useState("");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState<ManagedCourse | null>(null);
  const [editorOpen, setEditorOpen] = useState(false);
  const [editorError, setEditorError] = useState("");
  const [publishTarget, setPublishTarget] = useState<ManagedCourse | null>(null);
  /** 同一个抽屉承载「发布到班级」和「从班级撤下」两种动作，避免撤下时猜是哪个班。 */
  const [publishMode, setPublishMode] = useState<"publish" | "unpublish">("publish");
  const [publishClassId, setPublishClassId] = useState("");
  const [rejectTarget, setRejectTarget] = useState<ManagedCourse | null>(null);
  const [reviewNote, setReviewNote] = useState("");
  const [versionsTarget, setVersionsTarget] = useState<ManagedCourse | null>(null);
  const [versions, setVersions] = useState<CourseVersionSummary[]>([]);
  const [versionsLoading, setVersionsLoading] = useState(false);
  const [confirmPurgeCourse, setConfirmPurgeCourse] = useState<ManagedCourse | null>(null);
  /** 替换课件：点行内「替换」再选文件，选完立即上传，不弹抽屉。 */
  const [replacing, setReplacing] = useState<CourseMaterial | null>(null);
  const [replaceBusy, setReplaceBusy] = useState(false);
  const replaceInput = useRef<HTMLInputElement>(null);
  const toast = useAdminToast();
  const confirm = useConfirm();

  async function loadCourses() {
    const session = currentSession();
    if (!session) return;
    try {
      const items = await listCourses(session.accessToken);
      setCourses(items);
      setSelectedCourseId((current) => current || items[0]?.courseId || "");
      setUploadCourseId((current) => current || items[0]?.courseId || "");
      // 用户显式带了 ?tab= 就尊重他的选择，只在空库且没指定 tab 时自动跳。
      if (!autoJumped) {
        setAutoJumped(true);
        if (items.length === 0 && !requestedTab) setTab("courses");
      }
      setStatus("");
    } catch {
      setStatus("无法读取课程列表，请刷新后重试。");
    } finally {
      setCoursesLoading(false);
    }
  }

  async function loadReviewQueue() {
    const session = currentSession();
    if (!session) return;
    try {
      setReviewQueue(await listCourseReviewQueue(session.accessToken));
    } catch {
      setStatus("无法读取待审核课程。");
    }
  }

  useEffect(() => {
    if (!currentSession()) return;
    void loadCourses();
    void loadReviewQueue();
    const session = currentSession();
    if (session) void listClassrooms(session.accessToken).then(setClassrooms).catch(() => setClassrooms([]));
  }, []);

  const refreshMaterials = async (courseId: string) => {
    const session = currentSession();
    if (!session || !courseId) { setMaterials([]); return; }
    setMaterialsLoading(true);
    try {
      setMaterials(await listCourseMaterials(session.accessToken, courseId));
      setStatus("");
    } catch {
      setStatus("无法读取当前课程的课件。");
    } finally {
      setMaterialsLoading(false);
    }
  };

  useEffect(() => { void refreshMaterials(selectedCourseId); }, [selectedCourseId]);

  const selectedCourse = courses.find((course) => course.courseId === selectedCourseId);
  const totalSize = useMemo(() => materials.reduce((sum, item) => sum + item.size, 0), [materials]);
  const pendingCount = reviewQueue.length;

  function pickFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0] ?? null;
    if (!file) { setUploadFile(null); return; }
    const extension = `.${file.name.split(".").pop()?.toLowerCase() ?? ""}`;
    if (!ACCEPTED.split(",").includes(extension)) {
      setStatus(`暂不支持 ${extension || "该文件类型"}，请选择 PDF、图片、视频、Office 文档或 ZIP 文件。`);
      event.target.value = "";
      return;
    }
    if (file.size > MAX_BYTES) {
      setStatus("文件不能超过 50 MB，请压缩后重试。课件要在展厅展示，请到「作品库」上传。");
      event.target.value = "";
      return;
    }
    setStatus("");
    setUploadFile(file);
  }

  async function submitUpload() {
    const session = currentSession();
    if (!session || !uploadCourseId) return setStatus("请先选择课程，再上传课件。");
    if (!uploadFile) return setStatus("请选择要上传的文件。");
    setBusy(true);
    try {
      const material = await uploadCourseMaterial(session.accessToken, uploadCourseId, uploadFile);
      if (uploadCourseId === selectedCourseId) setMaterials((items) => [...items, material]);
      toast.show(`${uploadFile.name} 已上传`);
      setUploadOpen(false);
      setUploadFile(null);
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "课件上传失败。");
    } finally {
      setBusy(false);
    }
  }

  /** 下载要带令牌，不能靠 <a href>：后端只认 Authorization 头，裸链一律 401。 */
  async function downloadMaterial(material: CourseMaterial) {
    const session = currentSession();
    if (!session) return setStatus("请先登录管理员账号。");
    try {
      await downloadCourseMaterial(session.accessToken, material.materialId, material.filename);
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "课件下载失败。");
    }
  }

  function remove(material: CourseMaterial) {
    const session = currentSession();
    if (!session) return;
    confirm.ask({
      title: `删除「${material.filename}」？`,
      description: "删除后学生端将无法下载这份课件，且不可恢复。",
      confirmText: "删除课件",
      destructive: true,
      run: async () => {
        try {
          await deleteCourseMaterial(session.accessToken, material.materialId);
          setMaterials((items) => items.filter((item) => item.materialId !== material.materialId));
          toast.show("课件已删除");
        } catch {
          toast.show("课件删除失败", "error");
        }
      },
    });
  }

  function openEditor(course: ManagedCourse | null) {
    setEditing(course ?? {
      courseId: newCourseId(),
      title: "",
      summary: "",
      blocks: [],
      teacherScript: "",
      promptExamples: [],
      studentFlow: [],
      published: false,
    });
    setEditorError("");
    setEditorOpen(true);
  }

  async function saveEditor(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const session = currentSession();
    if (!session || !editing) return;
    const form = new FormData(event.currentTarget);
    const title = String(form.get("title") ?? "").trim();
    if (!title) { setEditorError("课程名称不能为空。"); return; }
    const blocks = String(form.get("blocks") ?? "")
      .split("\n").map((line) => line.trim()).filter(Boolean)
      .map((content) => ({ kind: "text", content, authoredBy: "teacher" }));
    setBusy(true);
    setEditorError("");
    try {
      const saved = await saveCourse(session.accessToken, {
        ...editing,
        title,
        summary: String(form.get("summary") ?? ""),
        teacherScript: String(form.get("teacherScript") ?? ""),
        promptExamples: String(form.get("promptExamples") ?? "").split("\n").map((line) => line.trim()).filter(Boolean),
        studentFlow: String(form.get("studentFlow") ?? "").split("\n").map((line) => line.trim()).filter(Boolean),
        // 逐行正文只覆盖文字块；原课程里的图片 / 视频 / 交互块保留，避免一次编辑把内容清光。
        blocks: [...editing.blocks.filter((block) => block.kind !== "text"), ...blocks],
        // 已有课时原样带回：课时被课件绑定时，服务端会拒绝「删掉有课件的课时」。
        lessons: editing.lessons,
      });
      setCourses((items) => items.some((item) => item.courseId === saved.courseId)
        ? items.map((item) => item.courseId === saved.courseId ? saved : item)
        : [saved, ...items]);
      setSelectedCourseId((current) => current || saved.courseId);
      setUploadCourseId((current) => current || saved.courseId);
      setEditorOpen(false);
      toast.show("课程已保存");
    } catch (error) {
      setEditorError(error instanceof Error ? error.message : "课程保存失败。");
    } finally { setBusy(false); }
  }

  async function submitReview(course: ManagedCourse) {
    const session = currentSession();
    if (!session) return;
    try {
      const saved = await submitCourseReview(session.accessToken, course.courseId);
      replaceCourse(saved);
      toast.show("已送审，等待管理员通过");
      void loadReviewQueue();
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "送审失败，请确认课程已有标题和正文。");
    }
  }

  function replaceCourse(saved: ManagedCourse) {
    setCourses((items) => items.map((item) => item.courseId === saved.courseId ? saved : item));
  }

  async function approve(course: ManagedCourse) {
    const session = currentSession();
    if (!session) return;
    try {
      const saved = await reviewCourse(session.accessToken, course.courseId, "approve", "");
      replaceCourse(saved);
      await loadReviewQueue();
      toast.show(`「${course.title}」已通过审核`);
    } catch { toast.show("通过审核失败", "error"); }
  }

  async function reject() {
    const session = currentSession();
    if (!session || !rejectTarget) return;
    // 驳回必须写理由：教研改稿全看这句话，空着等于没审。
    if (!reviewNote.trim()) return setStatus("驳回必须写明理由。");
    setBusy(true);
    try {
      const saved = await reviewCourse(session.accessToken, rejectTarget.courseId, "reject", reviewNote.trim());
      replaceCourse(saved);
      await loadReviewQueue();
      setRejectTarget(null);
      setReviewNote("");
      toast.show("已驳回并留下修改意见");
    } catch { toast.show("驳回失败", "error"); }
    finally { setBusy(false); }
  }

  async function submitPublish() {
    const session = currentSession();
    if (!session || !publishTarget) return;
    if (!publishClassId) return setStatus("请选择要操作的班级。");
    setBusy(true);
    try {
      if (publishMode === "unpublish") {
        await unpublishCourse(session.accessToken, publishTarget.courseId, publishClassId);
      } else {
        await publishCourse(session.accessToken, publishTarget.courseId, publishClassId);
      }
      // 一门课可以同时在多个班：只撤一个班时 published 仍是 true，
      // 本地猜状态会显示错的「未发布」，所以动作完成后回读一次权威值。
      replaceCourse(await getCourse(session.accessToken, publishTarget.courseId));
      toast.show(publishMode === "unpublish" ? `已从 ${publishClassId} 撤下` : `已发布到 ${publishClassId}`);
      setPublishTarget(null);
    } catch (error) {
      setStatus(error instanceof Error ? error.message : publishMode === "unpublish" ? "取消发布失败。" : "发布失败；课程需先通过审核。");
    } finally { setBusy(false); }
  }

  async function toggleArchive(course: ManagedCourse) {
    const session = currentSession();
    if (!session) return;
    try {
      const saved = course.archived
        ? await unarchiveCourse(session.accessToken, course.courseId)
        : await archiveCourse(session.accessToken, course.courseId);
      replaceCourse(saved);
      toast.show(saved.archived ? "课程已结课归档" : "课程已恢复");
    } catch { toast.show(course.archived ? "恢复失败" : "结课归档失败", "error"); }
  }

  async function purgeCourse() {
    const session = currentSession();
    if (!session || !confirmPurgeCourse) return;
    try {
      await deleteCourse(session.accessToken, confirmPurgeCourse.courseId);
      setCourses((items) => items.filter((item) => item.courseId !== confirmPurgeCourse.courseId));
      setConfirmPurgeCourse(null);
      toast.show("课程已删除");
    } catch { toast.show("删除失败，请先在班级里取消发布。", "error"); }
  }

  async function openVersions(course: ManagedCourse) {
    const session = currentSession();
    if (!session) return;
    setVersionsTarget(course);
    setVersions([]);
    setVersionsLoading(true);
    try {
      setVersions(await listCourseVersions(session.accessToken, course.courseId));
    } catch { toast.show("无法读取版本历史", "error"); }
    finally { setVersionsLoading(false); }
  }

  async function restoreVersion(version: CourseVersionSummary) {
    const session = currentSession();
    if (!session || !versionsTarget) return;
    try {
      const saved = await restoreCourseVersion(session.accessToken, versionsTarget.courseId, version.versionId);
      replaceCourse(saved);
      toast.show(`已回滚到第 ${version.versionNumber} 版`);
      setVersionsTarget(null);
    } catch { toast.show("回滚失败", "error"); }
  }

  async function exportCourse(course: ManagedCourse, format: "html" | "zip") {
    const session = currentSession();
    if (!session) return;
    try {
      await downloadCourseExport(session.accessToken, course.courseId, course.title, format);
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "导出失败。");
    }
  }

  function pickReplacement(material: CourseMaterial) {
    setReplacing(material);
    if (replaceInput.current) {
      replaceInput.current.value = "";
      replaceInput.current.click();
    }
  }

  async function submitReplacement(event: ChangeEvent<HTMLInputElement>) {
    const session = currentSession();
    const file = event.target.files?.[0];
    if (!session || !file || !replacing) return;
    if (file.size > MAX_BYTES) { setStatus(`文件超过 ${formatSize(MAX_BYTES)}，请压缩后再传。`); return; }
    setReplaceBusy(true);
    setStatus("");
    try {
      const saved = await replaceCourseMaterial(session.accessToken, replacing.materialId, file);
      setMaterials((items) => items.map((item) => item.materialId === replacing.materialId ? saved : item));
      toast.show(`已替换为「${saved.filename}」，课时绑定保持不变`);
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "课件替换失败。");
    } finally {
      setReplaceBusy(false);
      setReplacing(null);
    }
  }

  const materialColumns: Array<DataTableColumn<CourseMaterial>> = [
    {
      key: "filename",
      header: "文件名",
      size: "minmax(0,2.2fr)",
      render: (row) => <strong style={{ fontWeight: 500, wordBreak: "break-all" }}>{row.filename}</strong>,
    },
    { key: "type", header: "类型", size: "90px", render: (row) => friendlyType(row) },
    { key: "size", header: "大小", size: "84px", end: true, render: (row) => formatSize(row.size) },
    {
      key: "actions",
      header: "操作",
      size: "196px",
      end: true,
      render: (row) => (
        <>
          <button type="button" onClick={() => void downloadMaterial(row)}>下载</button>
          <button type="button" disabled={replaceBusy} onClick={() => pickReplacement(row)}>替换</button>
          <button type="button" className="is-danger" onClick={() => remove(row)}>删除</button>
        </>
      ),
    },
  ];

  const courseColumns: Array<DataTableColumn<ManagedCourse>> = [
    {
      key: "title",
      header: "课程",
      size: "minmax(0,2.2fr)",
      render: (course) => (
        <span>
          <strong style={{ fontWeight: 500 }}>{course.title}</strong>
          {course.summary && <small style={{ display: "block", color: "var(--adm-label-2)", fontSize: 12 }}>{course.summary}</small>}
        </span>
      ),
    },
    {
      key: "review",
      header: "审核",
      size: "minmax(0,.9fr)",
      render: (course) => (
        <span className={`status-chip ${course.reviewStatus === "approved" ? "status-chip--good" : course.reviewStatus === "rejected" ? "status-chip--bad" : course.reviewStatus === "pending_review" ? "status-chip--warn" : "status-chip--muted"}`}>
          {reviewLabel(course.reviewStatus)}
        </span>
      ),
    },
    {
      key: "published",
      header: "班级",
      size: "minmax(0,.8fr)",
      render: (course) => (
        <span className={`status-chip ${course.published ? "status-chip--good" : "status-chip--muted"}`}>
          {course.archived ? "已结课" : course.published ? "已发布" : "未发布"}
        </span>
      ),
    },
    {
      key: "actions",
      header: "操作",
      size: "432px",
      render: (course) => (
        <>
          <button type="button" onClick={() => openEditor(course)}>编辑</button>
          {course.reviewStatus !== "approved" && <button type="button" onClick={() => void submitReview(course)}>送审</button>}
          <button type="button" onClick={() => { setPublishMode("publish"); setPublishTarget(course); setPublishClassId(classrooms[0]?.classId ?? ""); }}>{course.published ? "再发一个班" : "发布"}</button>
          {course.published && <button type="button" onClick={() => { setPublishMode("unpublish"); setPublishTarget(course); setPublishClassId(classrooms[0]?.classId ?? ""); }}>取消发布</button>}
          <button type="button" onClick={() => void openVersions(course)}>版本</button>
          <button type="button" onClick={() => void exportCourse(course, "html")}>导出 HTML</button>
          <button type="button" onClick={() => void exportCourse(course, "zip")}>导出离线包</button>
          <button type="button" onClick={() => void toggleArchive(course)}>{course.archived ? "恢复" : "结课归档"}</button>
          <button type="button" className="is-danger" onClick={() => setConfirmPurgeCourse(course)}>删除</button>
        </>
      ),
    },
  ];

  const reviewColumns: Array<DataTableColumn<ManagedCourse>> = [
    {
      key: "title",
      header: "待审课程",
      size: "minmax(0,2.4fr)",
      render: (course) => (
        <span>
          <strong style={{ fontWeight: 500 }}>{course.title}</strong>
          <small style={{ display: "block", color: "var(--adm-label-2)", fontSize: 12 }}>{course.summary || "无简介"}</small>
        </span>
      ),
    },
    { key: "blocks", header: "正文块", size: "minmax(0,.7fr)", render: (course) => `${course.blocks.length} 段` },
    { key: "flow", header: "学生步骤", size: "minmax(0,.8fr)", render: (course) => `${course.studentFlow.length} 步` },
    {
      key: "actions",
      header: "审核",
      size: "296px",
      render: (course) => (
        <>
          <button type="button" onClick={() => void approve(course)}>通过</button>
          <button type="button" className="is-danger" onClick={() => { setRejectTarget(course); setReviewNote(""); }}>驳回</button>
          <button type="button" onClick={() => openEditor(course)}>看内容</button>
        </>
      ),
    },
  ];

  return (
    <>
      <AdminPageLayout
        eyebrow="COURSE MATERIALS"
        title="课件与课程"
        description="先建课程，再按课程上传 PDF、图片、视频和 Office 文档；课程送审通过后才能发布到班级。"
        actions={
          <button className="admin-primary-button" type="button" onClick={() => { setUploadOpen(true); setStatus(""); }}>
            <Upload size={14} aria-hidden="true" /> 上传课件
          </button>
        }
      >
        <Tabs<Tab> variant="nav"
          tabs={[{ value: "materials", label: "课件" }, { value: "courses", label: "课程管理", count: courses.length }, { value: "review", label: "待审核", count: pendingCount }]}
          value={tab}
          onChange={setTab}
        />

        {status && <div className="admin-feedback" role="status">{status}</div>}

        {tab === "materials" && (
          <AdminSection
            title={selectedCourse ? selectedCourse.title : "课件清单"}
            description={
              selectedCourse
                ? `${materials.length} 个文件 · 合计 ${formatSize(totalSize || 0)}`
                : coursesLoading ? "正在读取课程…" : "还没有课程，先到「课程管理」新建一门。"
            }
            toolbar={
              <select
                className="admin-toolbar__select"
                value={selectedCourseId}
                disabled={coursesLoading || courses.length === 0}
                onChange={(event) => setSelectedCourseId(event.target.value)}
                aria-label="选择课程"
              >
                {courses.length === 0 && <option value="">暂无课程</option>}
                {courses.map((course) => <option key={course.courseId} value={course.courseId}>{course.title}</option>)}
              </select>
            }
          >
            <DataTable
              rows={materials}
              columns={materialColumns}
              rowKey={(row) => row.materialId}
              loading={materialsLoading}
              loadingText="正在读取课件…"
              rowActionsLabel="课程课件"
              empty={
                <>
                  <strong>这门课程还没有课件</strong>
                  <span>{courses.length === 0 ? "先去「课程管理」新建课程。" : "点右上角「上传课件」，支持 PDF、图片、视频、Office 文档和 ZIP，单个不超过 50 MB。"}</span>
                </>
              }
            />
          </AdminSection>
        )}

        {tab === "courses" && (
          <AdminSection
            title="课程列表"
            description="新建与维护课程；送审 → 通过 → 发布到班级，学生端才能看到。"
            toolbar={<button className="admin-primary-button" type="button" onClick={() => openEditor(null)}>新建课程</button>}
          >
            <DataTable
              rows={courses}
              columns={courseColumns}
              rowKey={(course) => course.courseId}
              loading={coursesLoading}
              loadingText="正在读取课程…"
              rowActionsLabel="课程列表"
              empty={<><strong>还没有课程</strong><span>点右上角「新建课程」，填好标题和正文后送审。</span></>}
            />
          </AdminSection>
        )}

        {tab === "review" && (
          <AdminSection
            title="待审核课程"
            description="教研提交的课程在这里排队；通过后才能发布到班级，驳回必须写清修改意见。"
            toolbar={<button className="admin-secondary-button" type="button" onClick={() => void loadReviewQueue()}>刷新</button>}
          >
            <DataTable
              rows={reviewQueue}
              columns={reviewColumns}
              rowKey={(course) => course.courseId}
              rowActionsLabel="待审核课程"
              empty={<><strong>没有待审课程</strong><span>教师送审后会出现在这里。</span></>}
            />
          </AdminSection>
        )}
      </AdminPageLayout>

      {/* 替换课件用的隐藏文件选择框：行内点「替换」直接弹系统选择器。 */}
      <input ref={replaceInput} type="file" accept={ACCEPTED} hidden onChange={(event) => void submitReplacement(event)} />

      <Drawer
        open={uploadOpen}
        title="上传课件"
        description="文件会归入所选课程，不会触发自动生成。要进展厅展示的成品请去「作品库」上传。"
        onClose={() => { if (!busy) setUploadOpen(false); }}
        footer={
          <>
            <button className="admin-secondary-button" type="button" disabled={busy} onClick={() => setUploadOpen(false)}>取消</button>
            <button className="admin-primary-button" type="button" disabled={busy || !uploadFile || !uploadCourseId} onClick={() => void submitUpload()}>
              {busy ? "上传中…" : "开始上传"}
            </button>
          </>
        }
      >
        <label>
          目标课程
          <select value={uploadCourseId} onChange={(event) => setUploadCourseId(event.target.value)} disabled={coursesLoading}>
            {courses.length === 0 && <option value="">暂无课程</option>}
            {courses.map((course) => <option key={course.courseId} value={course.courseId}>{course.title}</option>)}
          </select>
        </label>
        <label>
          选择文件
          <input type="file" accept={ACCEPTED} onChange={pickFile} />
        </label>
        {uploadFile && (
          <p style={{ color: "var(--adm-label-2)", fontSize: "var(--adm-fs-caption1)", margin: 0 }}>
            待上传：{uploadFile.name} · {formatSize(uploadFile.size)}
          </p>
        )}
      </Drawer>

      <Drawer
        open={editorOpen}
        title={editing && courses.some((course) => course.courseId === editing.courseId) ? `编辑「${editing.title}」` : "新建课程"}
        description="逐行正文会作为文字段落；已有的图片、视频、交互块不会被这次编辑清掉。"
        onClose={() => { if (!busy) setEditorOpen(false); }}
        width={620}
        footer={
          <>
            <button className="admin-secondary-button" type="button" disabled={busy} onClick={() => setEditorOpen(false)}>取消</button>
            <button className="admin-primary-button" type="submit" form="course-editor-form" disabled={busy}>{busy ? "保存中…" : "保存课程"}</button>
          </>
        }
      >
        {editorError && <div className="admin-feedback admin-feedback--danger" role="alert" style={{ marginBottom: 12 }}>{editorError}</div>}
        {editing && (
          <form id="course-editor-form" className="settings-form" onSubmit={saveEditor} key={editing.courseId}>
            <label>课程名称<input name="title" required defaultValue={editing.title} placeholder="例如：三年级科学·水的三态" /></label>
            <label>一句话简介<input name="summary" defaultValue={editing.summary} maxLength={200} placeholder="学生和家长在课程卡片上看到的就是这句" /></label>
            <label>教师脚本<textarea name="teacherScript" rows={3} defaultValue={editing.teacherScript} placeholder="上课时怎么讲，含提问与引导" /></label>
            <label>学生步骤（每行一步）<textarea name="studentFlow" rows={4} defaultValue={editing.studentFlow.join("\n")} placeholder={"观察冰块融化\n记录三态变化\n画出循环图"} /></label>
            <label>提示词示例（每行一条）<textarea name="promptExamples" rows={3} defaultValue={editing.promptExamples.join("\n")} placeholder="画一张水的三态循环图" /></label>
            <label>正文段落（每行一段）<textarea name="blocks" rows={6} defaultValue={editing.blocks.filter((block) => block.kind === "text").map((block) => block.content).join("\n")} placeholder="第一段：水在 0°C 结冰……" /></label>
            <p style={{ margin: 0, color: "var(--adm-label-2)", fontSize: "var(--adm-fs-caption1)" }}>
              当前已有 {editing.blocks.filter((block) => block.kind !== "text").length} 个非文字块（图片 / 视频 / 交互），保存时原样保留。
            </p>
          </form>
        )}
      </Drawer>

      <Drawer
        open={publishTarget !== null}
        title={publishTarget ? `${publishMode === "unpublish" ? "撤下" : "发布"}「${publishTarget.title}」` : "发布课程"}
        description={publishMode === "unpublish"
          ? "选择要从哪个班级撤下；撤下后该班学生的课程页立即消失，源课程不受影响。"
          : publishTarget?.reviewStatus === "approved" ? "选择班级后，该班学生立刻能在课程页看到。" : "这门课还没通过审核。发布不强制审核，但学生看到的就是现在这份内容。"}
        onClose={() => { if (!busy) setPublishTarget(null); }}
        footer={
          <>
            <button className="admin-secondary-button" type="button" disabled={busy} onClick={() => setPublishTarget(null)}>取消</button>
            <button className={`admin-primary-button${publishMode === "unpublish" ? " is-destructive" : ""}`} type="button" disabled={busy || !publishClassId} onClick={() => void submitPublish()}>
              {busy ? "处理中…" : publishMode === "unpublish" ? "从该班级撤下" : "发布到该班级"}
            </button>
          </>
        }
      >
        <label>
          目标班级
          <select value={publishClassId} onChange={(event) => setPublishClassId(event.target.value)}>
            {classrooms.length === 0 && <option value="">暂无可选班级</option>}
            {classrooms.map((item) => <option key={item.classId} value={item.classId}>{item.classId}（{item.state === "open" ? "进行中" : item.state === "paused" ? "暂停" : "已结束"}）</option>)}
          </select>
        </label>
        <p style={{ margin: 0, color: "var(--adm-label-2)", fontSize: "var(--adm-fs-caption1)" }}>
          一门课可以发到多个班级，逐个发布即可；撤下同样按班级来。
        </p>
      </Drawer>

      <Drawer
        open={rejectTarget !== null}
        title={rejectTarget ? `驳回「${rejectTarget.title}」` : "驳回课程"}
        description="驳回理由会写进课程备注，教师改稿时看的就是这句话。"
        onClose={() => { if (!busy) setRejectTarget(null); }}
        footer={
          <>
            <button className="admin-secondary-button" type="button" disabled={busy} onClick={() => setRejectTarget(null)}>取消</button>
            <button className="admin-primary-button is-destructive" type="button" disabled={busy || !reviewNote.trim()} onClick={() => void reject()}>{busy ? "提交中…" : "确认驳回"}</button>
          </>
        }
      >
        <label>
          驳回理由（必填）
          <textarea rows={4} value={reviewNote} maxLength={400} onChange={(event) => setReviewNote(event.target.value)} placeholder="例如：学生步骤缺少动手环节，补充后再送审" />
        </label>
      </Drawer>

      <Drawer
        open={versionsTarget !== null}
        title={versionsTarget ? `「${versionsTarget.title}」的版本` : "版本历史"}
        description="每次保存都会留一个版本，回滚会把该版本内容写回课程。"
        onClose={() => setVersionsTarget(null)}
        width={520}
      >
        {versionsLoading && <p style={{ color: "var(--adm-label-2)" }}>正在读取版本…</p>}
        {!versionsLoading && versions.length === 0 && <p style={{ color: "var(--adm-label-2)" }}>还没有历史版本。</p>}
        {versions.map((version) => (
          <div key={version.versionId} className="admin-empty-action" style={{ justifyContent: "space-between" }}>
            <span>第 {version.versionNumber} 版 · {new Date(version.createdAt).toLocaleString("zh-CN", { hour12: false })}</span>
            <button type="button" className="admin-secondary-button" onClick={() => void restoreVersion(version)}>回滚到此版</button>
          </div>
        ))}
      </Drawer>

      <ConfirmDialog
        open={confirmPurgeCourse !== null}
        title={confirmPurgeCourse ? `删除「${confirmPurgeCourse.title}」？` : "删除课程"}
        description="课程正文、课时与课件记录会一起删除，不可恢复。已发布到班级的课程需要先取消发布。"
        confirmText="确认删除"
        destructive
        onConfirm={() => void purgeCourse()}
        onCancel={() => setConfirmPurgeCourse(null)}
      />

      {confirm.node}
      {toast.node}
    </>
  );
}
