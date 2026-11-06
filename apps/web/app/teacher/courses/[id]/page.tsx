"use client";

import { useParams } from "next/navigation";
import { FormEvent, useEffect, useRef, useState } from "react";

import {
  archiveCourse,
  annotateHomework,
  CourseMaterial,
  CourseVersionSummary,
  currentSession,
  deleteCourse,
  deleteCourseMaterial,
  getCourse,
  HomeworkSubmission,
  LearningProgress,
  listCourseHomework,
  listCourseLearningProgress,
  listCourseMaterials,
  listCourseVersions,
  ManagedCourse,
  publishCourse,
  restoreCourseVersion,
  saveCourse,
  unarchiveCourse,
  unpublishCourse,
  uploadCourseMaterial,
} from "../../../../src/api-client";
import { type CourseExportAudience, exportCourseHtml, exportCoursePackage } from "../../../../src/teacher-courses";

const blankCourse = (courseId: string): ManagedCourse => ({ courseId, title: "", summary: "", blocks: [], teacherScript: "", promptExamples: [], studentFlow: [], lessons: [], published: false });

export default function TeacherCourseDetailPage() {
  const params = useParams<{ id: string }>();
  const routeId = params.id;
  const courseId = routeId === "new" ? "" : routeId;
  const uploadRef = useRef<HTMLInputElement>(null);
  const scriptRef = useRef<HTMLInputElement>(null);
  const [course, setCourse] = useState<ManagedCourse>(blankCourse(courseId));
  const [materials, setMaterials] = useState<CourseMaterial[]>([]);
  const [classId, setClassId] = useState("class-001");
  const [status, setStatus] = useState("");
  const [progress, setProgress] = useState<LearningProgress[]>([]);
  const [submissions, setSubmissions] = useState<HomeworkSubmission[]>([]);
  const [feedbackDrafts, setFeedbackDrafts] = useState<Record<string, string>>({});
  const [selectedLessonId, setSelectedLessonId] = useState("");
  const [exportAudience, setExportAudience] = useState<CourseExportAudience>("student");
  const [exporting, setExporting] = useState(false);
  const [versions, setVersions] = useState<CourseVersionSummary[]>([]);

  const resolvedId = course.courseId;
  const canExport = Boolean(resolvedId && course.title.trim());
  const refreshMaterials = async (id: string) => {
    const session = currentSession();
    if (session && id) setMaterials(await listCourseMaterials(session.accessToken, id));
  };
  // 版本历史只读元信息，不拉取整份课程内容。
  const refreshVersions = async (id: string) => {
    const session = currentSession();
    if (session && id) setVersions(await listCourseVersions(session.accessToken, id));
  };

  useEffect(() => {
    const session = currentSession();
    if (!session || !courseId) return;
    void getCourse(session.accessToken, courseId).then((item) => {
      setCourse(item);
      void refreshVersions(item.courseId).catch(() => setStatus("版本历史读取失败。"));
      return refreshMaterials(item.courseId);
    }).catch(() => setStatus("未找到服务端课程，可重新保存为新课程。"));
  }, [courseId]);

  useEffect(() => {
    const session = currentSession();
    if (!session || !resolvedId) return;
    // 已结课的课程不能再编辑，但老师仍然要能查到历史进度与作业。
    if (!course.published && !course.archived) return;
    void Promise.all([listCourseLearningProgress(session.accessToken, resolvedId), listCourseHomework(session.accessToken, resolvedId)]).then(([nextProgress, nextSubmissions]) => {
      setProgress(nextProgress);
      setSubmissions(nextSubmissions);
    }).catch(() => setStatus("学习进度读取失败。"));
  }, [resolvedId, course.published, course.archived]);

  function updateList(field: "studentFlow" | "promptExamples", value: string) {
    setCourse({ ...course, [field]: value.split("\n").map((item) => item.trim()).filter(Boolean) });
  }

  function updateLesson(index: number, value: string) {
    const lessons = [...(course.lessons ?? [])];
    lessons[index] = { ...lessons[index], title: value, content: value, sortOrder: index };
    setCourse({ ...course, lessons });
  }

  function addLesson() {
    const lessons = [...(course.lessons ?? [])];
    const index = lessons.length;
    setCourse({ ...course, lessons: [...lessons, { lessonId: `${course.courseId || "new"}-lesson-${Date.now()}`, courseId: course.courseId, title: `第 ${index + 1} 课`, content: "", sortOrder: index, required: true }] });
  }

  function removeLesson(index: number) {
    const lessons = (course.lessons ?? []).filter((_, current) => current !== index).map((lesson, sortOrder) => ({ ...lesson, sortOrder }));
    setCourse({ ...course, lessons });
  }

  async function save(event?: FormEvent) {
    event?.preventDefault();
    const session = currentSession();
    const nextId = resolvedId || `course-${Date.now()}`;
    if (!session || !course.title.trim()) return setStatus("请先填写课程标题并登录教师账号。");
    if (course.archived) return setStatus("已结课的课程不能再修改，请先取消归档。");
    try {
      const saved = await saveCourse(session.accessToken, { ...course, courseId: nextId, title: course.title.trim() });
      setCourse(saved);
      setStatus("课程内容已保存。");
      if (routeId === "new") window.history.replaceState(null, "", `/teacher/courses/${saved.courseId}`);
    } catch { setStatus("课程保存失败。"); }
  }

  async function upload(file: File | undefined) {
    const session = currentSession();
    if (!file || !session || !resolvedId) return setStatus("请先保存课程，再上传课件资源。");
    try {
      await uploadCourseMaterial(session.accessToken, resolvedId, file, selectedLessonId || undefined);
      await refreshMaterials(resolvedId);
      setStatus("课件资源已上传。");
    } catch { setStatus("课件上传失败。"); }
  }

  async function importScript(file: File | undefined) {
    if (!file) return;
    if (!/\.(txt|md|markdown)$/i.test(file.name)) return setStatus("逐字稿请上传 TXT 或 Markdown 文件。");
    try {
      const content = await file.text();
      setCourse((current) => ({ ...current, teacherScript: content }));
      setStatus(`已导入逐字稿“${file.name}”，请保存课程。`);
    } catch { setStatus("逐字稿读取失败。"); }
  }

  async function removeMaterial(material: CourseMaterial) {
    const session = currentSession();
    if (!session || !window.confirm(`确定删除“${material.filename}”吗？`)) return;
    try {
      await deleteCourseMaterial(session.accessToken, material.materialId);
      await refreshMaterials(resolvedId);
    } catch { setStatus("删除课件失败。"); }
  }

  async function publish() {
    const session = currentSession();
    if (!session || !resolvedId || !classId.trim()) return setStatus("请先保存课程并填写班级编号。");
    if (course.archived) return setStatus("课程已结课，不能再发布。");
    try {
      if (!course.published) {
        const saved = await saveCourse(session.accessToken, { ...course, published: true });
        setCourse(saved);
      }
      await publishCourse(session.accessToken, resolvedId, classId.trim());
      await refreshVersions(resolvedId);
      setStatus(`课程已发布到 ${classId}，内容已冻结为一个版本；之后继续修改需要再次发布才会对学生生效。`);
    } catch { setStatus("课程发布失败。"); }
  }

  async function unpublish() {
    const session = currentSession();
    if (!session || !resolvedId || !classId.trim()) return setStatus("请填写要撤回的班级编号。");
    try {
      await unpublishCourse(session.accessToken, resolvedId, classId.trim());
      setStatus(`已从 ${classId} 撤回课程发布。`);
    } catch { setStatus("撤回发布失败。"); }
  }

  async function removeCourse() {
    const session = currentSession();
    if (!session || !resolvedId || !window.confirm("确定删除这节课程及其班级发布关系吗？")) return;
    try {
      await deleteCourse(session.accessToken, resolvedId);
      window.location.assign("/teacher/courses");
    } catch { setStatus("课程删除失败。"); }
  }

  async function annotate(submission: HomeworkSubmission, feedback: string, status: "reviewed" | "rejected" = "reviewed") {
    const session = currentSession();
    if (!session) return;
    try {
      const updated = await annotateHomework(session.accessToken, submission.submissionId, feedback.trim(), status);
      setSubmissions((current) => current.map((item) => item.submissionId === updated.submissionId ? updated : item));
      setFeedbackDrafts((current) => ({ ...current, [submission.submissionId]: "" }));
      setStatus(status === "rejected" ? "已退回重做，学生可以修改后重新提交。" : "批注已保存并同步给学生。");
    } catch { setStatus(status === "rejected" ? "退回重做失败，稍后再试。" : "批注保存失败。"); }
  }

  async function rejectSubmission(submission: HomeworkSubmission) {
    if (!window.confirm("确定把这份作业退回给学生重做吗？退回后学生可以重新提交。")) return;
    await annotate(submission, feedbackDrafts[submission.submissionId] ?? "", "rejected");
  }

  async function archive() {
    const session = currentSession();
    if (!session || !resolvedId) return;
    if (!window.confirm("确定结束这门课并归档吗？归档后课程会从所有班级下架，学生不能再提交作业，但历史进度和作业仍然可以查看。")) return;
    try {
      setCourse(await archiveCourse(session.accessToken, resolvedId));
      setStatus("课程已结束并归档，历史进度与作业仍可查看。");
    } catch { setStatus("课程归档失败，稍后再试。"); }
  }

  async function unarchive() {
    const session = currentSession();
    if (!session || !resolvedId) return;
    if (!window.confirm("确定取消归档吗？取消后可以继续编辑，但需要重新发布才会回到班级。")) return;
    try {
      setCourse(await unarchiveCourse(session.accessToken, resolvedId));
      setStatus("已取消归档，可以继续编辑课程。");
    } catch { setStatus("取消归档失败，稍后再试。"); }
  }

  async function restoreVersion(version: CourseVersionSummary) {
    const session = currentSession();
    if (!session || !resolvedId) return;
    if (!window.confirm(`会用第 ${version.versionNumber} 版覆盖当前编辑内容，恢复后需重新发布才会对学生生效。确定恢复吗？`)) return;
    try {
      setCourse(await restoreCourseVersion(session.accessToken, resolvedId, version.versionId));
      setStatus(`已恢复到第 ${version.versionNumber} 版，重新发布后学生才会看到。`);
    } catch { setStatus("恢复版本失败，稍后再试。"); }
  }

  function downloadBlob(blob: Blob, filename: string) {
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    // 下载是异步的，立刻回收会让部分浏览器拿不到文件，稍等再释放。
    window.setTimeout(() => URL.revokeObjectURL(url), 4000);
  }

  function exportName(extension: "html" | "zip") {
    const base = (course.title.trim() || "课程").replace(/[\\/:*?"<>|]/g, "-");
    return `${base}.${extension}`;
  }

  function audienceLabel() {
    return exportAudience === "teacher" ? "教师版" : "学生版";
  }

  async function downloadPackage() {
    const session = currentSession();
    if (!session || !canExport || exporting) return setStatus("请先填写课程标题并保存课程，再导出课件包。");
    setExporting(true);
    try {
      downloadBlob(await exportCoursePackage(session.accessToken, resolvedId, exportAudience), exportName("zip"));
      setStatus(`课件包已开始下载（${audienceLabel()}，含课件资源）。`);
    } catch { setStatus("课件包导出失败，稍后再试。"); }
    finally { setExporting(false); }
  }

  async function downloadPrintHtml() {
    const session = currentSession();
    if (!session || !canExport || exporting) return setStatus("请先填写课程标题并保存课程，再导出打印版。");
    setExporting(true);
    try {
      downloadBlob(await exportCourseHtml(session.accessToken, resolvedId, exportAudience), exportName("html"));
      setStatus(`打印版 HTML 已开始下载（${audienceLabel()}）。`);
    } catch { setStatus("打印版导出失败，稍后再试。"); }
    finally { setExporting(false); }
  }

  async function openPrintView() {
    const session = currentSession();
    if (!session || !canExport || exporting) return setStatus("请先填写课程标题并保存课程，再打开打印版。");
    setExporting(true);
    try {
      const url = URL.createObjectURL(await exportCourseHtml(session.accessToken, resolvedId, exportAudience));
      const opened = window.open(url, "_blank");
      if (!opened) {
        URL.revokeObjectURL(url);
        return setStatus("浏览器拦截了新窗口，允许弹出窗口后再试。");
      }
      setStatus("已在新窗口打开打印版，在新窗口里点「打印 / 存为 PDF」或按 Ctrl+P。");
      window.setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch { setStatus("打开打印版失败，稍后再试。"); }
    finally { setExporting(false); }
  }

  return (
    <main className="teacher-shell course-editor-page">
      <a href="/teacher/courses" className="workspace-back">← 课程管理</a>
      <header className="course-editor-header"><div><p className="student-home__eyebrow">COURSE EDITOR</p><h1>{course.title || "新建课程"}{course.archived && <span className="status-pill">已结课</span>}</h1><p>学生端可见课程步骤与课件；逐字稿、提示词仅教师可见。</p><p className="course-version-hint">发布后当前内容会冻结为一个版本，学生看到的是这个版本；之后继续修改不影响已开课班级，需要再次发布才生效。</p></div><div><button className="teacher-secondary-button" type="button" onClick={() => void unpublish()} disabled={course.archived}>撤回发布</button><button className="teacher-secondary-button" type="button" onClick={() => void publish()} disabled={course.archived}>发布到班级</button><button className="teacher-primary-link" type="button" onClick={() => void save()} disabled={course.archived}>保存课件</button>{resolvedId && !course.archived && <button type="button" onClick={() => void archive()}>结束课程并归档</button>}{resolvedId && course.archived && <button className="teacher-secondary-button" type="button" onClick={() => void unarchive()}>取消归档</button>}{resolvedId && <button type="button" onClick={() => void removeCourse()}>删除课程</button>}</div></header>
      <section className="course-export-card">
        <div>
          <strong>导出课件</strong>
          <p>课件包 ZIP 里有离线网页和全部课件资源，解压双击就能看；打印版直接按 Ctrl+P 存成 PDF，不需要联网。</p>
        </div>
        <div className="course-export-actions">
          <select aria-label="导出版本" value={exportAudience} onChange={(event) => setExportAudience(event.target.value === "teacher" ? "teacher" : "student")}>
            <option value="student">学生版（不含逐字稿）</option>
            <option value="teacher">教师版（含逐字稿）</option>
          </select>
          <button type="button" disabled={!canExport || exporting} onClick={() => void downloadPackage()}>下载课件包 ZIP</button>
          <button type="button" disabled={!canExport || exporting} onClick={() => void downloadPrintHtml()}>导出打印版 HTML</button>
          <button type="button" disabled={!canExport || exporting} onClick={() => void openPrintView()}>打印 / 存为 PDF</button>
        </div>
      </section>
      {course.archived && <section className="course-archived-card"><div><strong>已结课</strong><p>这门课已经结束并归档：从所有班级下架，学生不能再提交作业，保存与发布会一直禁用。历史进度与作业仍然可以查看。</p></div></section>}
      {resolvedId && <section className="course-version-card">
        <div>
          <strong>版本历史</strong>
          <p>每次发布都会冻结一个版本快照。恢复到编辑区只改老师这边的内容，学生要等你重新发布才会看到。</p>
        </div>
        {versions.length === 0 ? <p>还没有发布记录，发布后这里会出现版本。</p> : <ul className="course-version-list">{versions.map((version) => <li key={version.versionId}><b>第 {version.versionNumber} 版</b><span>{new Date(version.createdAt).toLocaleString("zh-CN")}</span><button type="button" disabled={course.archived} onClick={() => void restoreVersion(version)}>恢复到编辑区</button></li>)}</ul>}
      </section>}
      <form onSubmit={save} className="course-editor-grid">
        <aside className="course-editor-steps"><strong>课程流程</strong><label>课程标题<input value={course.title} onChange={(event) => setCourse({ ...course, title: event.target.value })} placeholder="例如：我的第一个 AI 网页" required /></label><label>学生步骤（每行一项）<textarea value={course.studentFlow.join("\n")} onChange={(event) => updateList("studentFlow", event.target.value)} placeholder="观察案例&#10;说出创作想法&#10;输入提示词并迭代" /></label><label>发布班级<input value={classId} onChange={(event) => setClassId(event.target.value)} /></label></aside>
        <section className="course-material-editor"><div className="course-material-toolbar"><strong>学生课程内容</strong><span className="status-pill">{course.published ? "已发布" : "草稿"}</span></div><label>课程简介<textarea value={course.summary} onChange={(event) => setCourse({ ...course, summary: event.target.value })} placeholder="向学生解释这节课的目标。" /></label><div className="course-material-toolbar"><strong>章节与课时</strong><button type="button" onClick={addLesson}>＋ 新增课时</button></div><div className="course-lesson-list">{(course.lessons ?? []).map((lesson, index) => <div className="course-lesson-row" key={lesson.lessonId}><span>{index + 1}</span><input value={lesson.title} onChange={(event) => updateLesson(index, event.target.value)} placeholder="课时标题" /><button type="button" onClick={() => removeLesson(index)}>删除</button></div>)}{!(course.lessons ?? []).length && <p>还没有课时，请先新增课时。</p>}</div><label>教学内容<textarea value={course.blocks.map((block) => block.content).join("\n")} onChange={(event) => setCourse({ ...course, blocks: event.target.value.split("\n").map((content) => content.trim()).filter(Boolean).map((content) => ({ kind: "step", content, authoredBy: "teacher" })) })} placeholder="先观察示例，再用自己的话说出你想做的作品。" /></label><div className="course-resource-box"><div><strong>课件资源</strong><p>可上传课件、图片、课堂视频和参考资料。</p></div><select aria-label="绑定课时" value={selectedLessonId} onChange={(event) => setSelectedLessonId(event.target.value)}><option value="">绑定到整门课程</option>{(course.lessons ?? []).map((lesson) => <option key={lesson.lessonId} value={lesson.lessonId}>{lesson.title || lesson.lessonId}</option>)}</select><input ref={uploadRef} type="file" hidden onChange={(event) => void upload(event.target.files?.[0])} /><button type="button" onClick={() => uploadRef.current?.click()}>＋ 上传资源</button></div><div className="course-resource-list">{materials.map((material) => <span key={material.materialId}>📄 {material.filename}{material.lessonId ? ` · ${(course.lessons ?? []).find((lesson) => lesson.lessonId === material.lessonId)?.title ?? material.lessonId}` : " · 整门课程"}<button type="button" onClick={() => void removeMaterial(material)}>删除</button></span>)}{materials.length === 0 && <span>还没有上传课件资源</span>}</div></section>
        <aside className="teacher-script-panel"><div className="script-tabs"><strong>教师备课资料</strong><span>仅教师可见</span></div><section><div className="course-material-toolbar"><h2>逐字稿</h2><button type="button" onClick={() => scriptRef.current?.click()}>导入 TXT/MD</button><input ref={scriptRef} type="file" accept=".txt,.md,.markdown,text/plain,text/markdown" hidden onChange={(event) => void importScript(event.target.files?.[0])} /></div><textarea value={course.teacherScript} onChange={(event) => setCourse({ ...course, teacherScript: event.target.value })} placeholder="写下课堂开场、引导提问和总结话术。" /></section><section><h2>提示词示例（每行一个）</h2><textarea value={course.promptExamples.join("\n")} onChange={(event) => updateList("promptExamples", event.target.value)} placeholder="帮我设计一个海洋环保主题网页&#10;把颜色改得更明亮" /></section></aside>
      </form>
      {resolvedId && (course.published || course.archived) && <section className="teacher-learning-dashboard"><div className="course-material-toolbar"><strong>学习进度与作业</strong><span>{progress.filter((item) => item.completed).length} 人完成 · {submissions.length} 份作业</span></div><div className="learning-dashboard-grid"><div><h2>学习进度</h2>{progress.length === 0 ? <p>还没有学生学习这门课。</p> : <ul>{progress.map((item) => <li key={`${item.studentId}-${item.courseId}`}><b>{item.studentId}</b><span>{item.percent}%{item.completed ? " · 已完成" : ""}</span></li>)}</ul>}</div><div><h2>作业批改</h2>{submissions.length === 0 ? <p>还没有学生提交作业。</p> : <ul>{submissions.map((submission) => <li key={submission.submissionId}><b>{submission.studentId}</b><span>{submission.status === "reviewed" ? "已批改" : submission.status === "rejected" ? "已退回重做" : "待批改"}</span><p>{submission.content}</p><textarea value={feedbackDrafts[submission.submissionId] ?? ""} onChange={(event) => setFeedbackDrafts((current) => ({ ...current, [submission.submissionId]: event.target.value }))} placeholder="输入给学生的批注…" />{submission.teacherFeedback && <em>已有批注：{submission.teacherFeedback}</em>}{submission.assetId && <a className="teacher-secondary-link" href={`/works/${submission.assetId}`} target="_blank" rel="noreferrer">查看作品</a>}{submission.assetOutdated && <em>该作品提交后已更新，当前看到的是最新版本</em>}<button type="button" onClick={() => void annotate(submission, feedbackDrafts[submission.submissionId] ?? "")}>保存批注</button><button type="button" onClick={() => void rejectSubmission(submission)}>退回重做</button></li>)}</ul>}</div></div></section>}
      {status && <div className="admin-feedback">{status}</div>}
    </main>
  );
}
