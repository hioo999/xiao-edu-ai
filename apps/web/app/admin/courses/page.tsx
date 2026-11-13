"use client";

import { ChangeEvent, useEffect, useState } from "react";
import { AdminShell } from "../components/admin-shell";
import { AdminPageLayout, AdminSection } from "../components/admin-page-layout";
import { courseMaterialDownloadUrl, currentSession, deleteCourseMaterial, listCourseMaterials, listCourses, ManagedCourse, CourseMaterial, uploadCourseMaterial } from "../../../src/api-client";

export default function CoursesAdminPage() {
  const [courses, setCourses] = useState<ManagedCourse[]>([]);
  const [selectedCourseId, setSelectedCourseId] = useState("");
  const [materials, setMaterials] = useState<CourseMaterial[]>([]);
  const [status, setStatus] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const session = currentSession();
    if (!session) return;
    void listCourses(session.accessToken).then((items) => {
      setCourses(items);
      setSelectedCourseId((current) => current || items[0]?.courseId || "");
    }).catch(() => setStatus("无法读取课程列表。请刷新后重试。" )).finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    const session = currentSession();
    if (!session || !selectedCourseId) return setMaterials([]);
    void listCourseMaterials(session.accessToken, selectedCourseId).then(setMaterials).catch(() => setStatus("无法读取当前课程的课件。"));
  }, [selectedCourseId]);

  async function upload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    const session = currentSession();
    if (!file || !session || !selectedCourseId) return setStatus("请先选择课程，再上传课件。");
    const allowed = [".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".zip"];
    const extension = `.${file.name.split(".").pop()?.toLowerCase() ?? ""}`;
    if (!allowed.includes(extension)) { setStatus(`暂不支持 ${extension || "该文件类型"}，请选择 PDF、图片、视频、Office 文档或 ZIP 文件。`); event.target.value = ""; return; }
    if (file.size > 50 * 1024 * 1024) { setStatus("文件不能超过 50 MB，请压缩后重试。课件要进展厅，请到「作品」里上传。"); event.target.value = ""; return; }
    setBusy(true); setStatus(`正在上传 ${file.name}…`);
    try {
      const material = await uploadCourseMaterial(session.accessToken, selectedCourseId, file);
      setMaterials((items) => [...items, material]);
      setStatus(`${file.name} 上传成功。`);
    } catch (error) { setStatus(error instanceof Error ? error.message : "课件上传失败。"); }
    finally { setBusy(false); event.target.value = ""; }
  }

  async function remove(materialId: string) {
    const session = currentSession();
    if (!session || !window.confirm("确认删除这份课件吗？删除后学生端将无法下载。")) return;
    try { await deleteCourseMaterial(session.accessToken, materialId); setMaterials((items) => items.filter((item) => item.materialId !== materialId)); setStatus("课件已删除。"); }
    catch { setStatus("课件删除失败。"); }
  }

  const selectedCourse = courses.find((course) => course.courseId === selectedCourseId);
  return <AdminShell active="/admin/courses"><AdminPageLayout eyebrow="COURSE MATERIALS" title="课件上传管理" description="上传、整理和分发课件资源。当前版本不提供在线自动生成课件。">
    <AdminSection title="上传课件" description="选择已保存课程后上传 PDF、图片、视频或文档。上传完成后可在课程端继续分发。">
      <div className="course-upload-card"><div><strong>{loading ? "正在读取课程…" : selectedCourse ? selectedCourse.title : "请选择课程"}</strong><p>文件会归入当前课程，不会触发自动生成。单个文件最大 50 MB。课件要进展厅展示，请到「作品」里上传。</p></div><div><select aria-label="选择课程" value={selectedCourseId} disabled={loading} onChange={(event) => setSelectedCourseId(event.target.value)}><option value="">选择课程</option>{courses.map((course) => <option key={course.courseId} value={course.courseId}>{course.title}</option>)}</select><label className="admin-primary-button" style={{ cursor: busy ? "wait" : "pointer", opacity: loading ? 0.6 : 1 }}> {busy ? "上传中…" : "选择文件"}<input type="file" hidden accept=".pdf,.png,.jpg,.jpeg,.webp,.gif,.mp4,.webm,.doc,.docx,.ppt,.pptx,.xls,.xlsx,.zip" disabled={busy || loading || !selectedCourseId} onChange={upload} /></label></div></div>
      {status && <div className="admin-feedback" role="status">{status}</div>}
    </AdminSection>
    <AdminSection title="当前课件" description={`${materials.length} 个文件，按课程管理。`}>
      <div className="admin-log-table"><div className="admin-log-head"><span>文件名</span><span>类型</span><span>大小</span><span>操作</span></div>{materials.map((material) => <div key={material.materialId}><span>{material.filename}</span><span>{material.contentType}</span><span>{Math.max(1, Math.round(material.size / 1024))} KB</span><span><a href={courseMaterialDownloadUrl(material.materialId)} target="_blank" rel="noreferrer">下载</a><button type="button" onClick={() => void remove(material.materialId)}>删除</button></span></div>)}{materials.length === 0 && <div><span>暂无课件</span><span>—</span><span>—</span><span>上传第一份课件 →</span></div>}</div>
    </AdminSection>
  </AdminPageLayout></AdminShell>;
}
