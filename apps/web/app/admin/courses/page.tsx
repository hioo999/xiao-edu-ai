"use client";

import { ChangeEvent, useEffect, useMemo, useState } from "react";
import { Upload } from "lucide-react";

import { AdminShell } from "../components/admin-shell";
import { AdminPageLayout, AdminSection } from "../components/admin-page-layout";
import { DataTable, type DataTableColumn } from "../components/data-table";
import { Drawer, useAdminToast, useConfirm } from "../components/admin-ui-kit";
import {
  courseMaterialDownloadUrl,
  currentSession,
  deleteCourseMaterial,
  listCourseMaterials,
  listCourses,
  ManagedCourse,
  CourseMaterial,
  uploadCourseMaterial,
} from "../../../src/api-client";

const ACCEPTED = ".pdf,.png,.jpg,.jpeg,.webp,.gif,.mp4,.webm,.doc,.docx,.ppt,.pptx,.xls,.xlsx,.zip";
const MAX_BYTES = 50 * 1024 * 1024;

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

export default function CoursesAdminPage() {
  const [courses, setCourses] = useState<ManagedCourse[]>([]);
  const [selectedCourseId, setSelectedCourseId] = useState("");
  const [materials, setMaterials] = useState<CourseMaterial[]>([]);
  const [coursesLoading, setCoursesLoading] = useState(true);
  const [materialsLoading, setMaterialsLoading] = useState(false);
  const [status, setStatus] = useState("");
  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadCourseId, setUploadCourseId] = useState("");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const toast = useAdminToast();
  const confirm = useConfirm();

  useEffect(() => {
    const session = currentSession();
    if (!session) return;
    void listCourses(session.accessToken)
      .then((items) => {
        setCourses(items);
        setSelectedCourseId((current) => current || items[0]?.courseId || "");
        setUploadCourseId((current) => current || items[0]?.courseId || "");
      })
      .catch(() => setStatus("无法读取课程列表，请刷新后重试。"))
      .finally(() => setCoursesLoading(false));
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

  const columns: Array<DataTableColumn<CourseMaterial>> = [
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
      size: "132px",
      end: true,
      render: (row) => (
        <>
          <a href={courseMaterialDownloadUrl(row.materialId)} target="_blank" rel="noreferrer">下载</a>
          <button type="button" className="is-danger" onClick={() => remove(row)}>删除</button>
        </>
      ),
    },
  ];

  return (
    <AdminShell active="/admin/courses">
      <AdminPageLayout
        eyebrow="COURSE MATERIALS"
        title="课件"
        description="按课程上传 PDF、图片、视频和 Office 文档，学生端可直接下载。当前版本不做在线自动生成。"
        actions={
          <button className="admin-primary-button" type="button" onClick={() => { setUploadOpen(true); setStatus(""); }}>
            <Upload size={14} aria-hidden="true" /> 上传课件
          </button>
        }
      >
        {status && <div className="admin-feedback" role="status">{status}</div>}

        <AdminSection
          title={selectedCourse ? selectedCourse.title : "课件清单"}
          description={
            selectedCourse
              ? `${materials.length} 个文件 · 合计 ${formatSize(totalSize || 0)}`
              : coursesLoading ? "正在读取课程…" : "请选择一门课程查看课件。"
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
            columns={columns}
            rowKey={(row) => row.materialId}
            loading={materialsLoading}
            loadingText="正在读取课件…"
            rowActionsLabel="课程课件"
            empty={
              <>
                <strong>这门课程还没有课件</strong>
                <span>点右上角「上传课件」，支持 PDF、图片、视频、Office 文档和 ZIP，单个不超过 50 MB。</span>
              </>
            }
          />
        </AdminSection>
      </AdminPageLayout>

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

      {confirm.node}
      {toast.node}
    </AdminShell>
  );
}
