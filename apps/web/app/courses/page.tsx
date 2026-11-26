"use client";

import { useEffect, useState } from "react";

import { CourseMaterial, CreativeWork, HomeworkSubmission, LearningProgress, ManagedCourse, downloadCourseMaterial, currentSession, currentUser, listMyHomework, listMyLearningProgress, listMyWorks, listStudentCourseMaterials, listStudentCourses, recordLearningEvent, submitHomework, upsertLearningProgress } from "../../src/api-client";
import { StudentTopBar } from "../components/student-topbar";

const exampleCourses: ManagedCourse[] = [
  { courseId: "example-ai-story", title: "和 AI 一起写故事", summary: "学会把一个生活想法变成有角色、有情节的小故事。", studentFlow: ["找到故事主角", "补充故事冲突", "让 AI 帮你润色"], blocks: [{ kind: "text", content: "想一想：谁正在遇到什么有趣的事情？", authoredBy: "teacher" }, { kind: "text", content: "给故事加一个需要解决的小问题。", authoredBy: "teacher" }, { kind: "text", content: "请 AI 帮你检查开头是否吸引人。", authoredBy: "teacher" }], promptExamples: ["请帮我写一个关于会唱歌的小树的故事开头。"] } as ManagedCourse,
  { courseId: "example-web-garden", title: "做一个会互动的网页", summary: "从颜色、文字和按钮开始，做出自己的小小数字花园。", studentFlow: ["确定网页主题", "设计一个互动按钮", "预览并修改作品"], blocks: [{ kind: "html", content: "选择一个你想介绍的自然主题。", authoredBy: "teacher" }, { kind: "html", content: "想一个点击后会发生变化的按钮。", authoredBy: "teacher" }, { kind: "html", content: "打开预览，找出一个还想改进的地方。", authoredBy: "teacher" }], promptExamples: ["请做一个点击花朵就会长大的互动网页。"] } as ManagedCourse,
];

function practiceRoute(course: ManagedCourse, stepIndex: number): string {
  const block = course.blocks[stepIndex];
  const workspace = block?.kind === "video" ? "video" : block?.kind === "image" ? "image" : block?.kind === "text" ? "chat" : "html";
  const prompt = course.promptExamples[stepIndex] ?? course.promptExamples[0] ?? "";
  return `/workspace/${workspace}${prompt ? `?prompt=${encodeURIComponent(prompt)}` : ""}`;
}

export default function CoursesPage() {
  const [courses, setCourses] = useState<ManagedCourse[]>([]);
  const [materials, setMaterials] = useState<Record<string, CourseMaterial[]>>({});
  const [openCourse, setOpenCourse] = useState<string | null>(null);
  const [currentStep, setCurrentStep] = useState(0);
  const [progressByCourse, setProgressByCourse] = useState<Record<string, LearningProgress>>({});
  const [homeworkByCourse, setHomeworkByCourse] = useState<Record<string, HomeworkSubmission[]>>({});
  const [homeworkDraft, setHomeworkDraft] = useState("");
  const [myWorks, setMyWorks] = useState<CreativeWork[]>([]);
  const [assetDrafts, setAssetDrafts] = useState<Record<string, string>>({});
  const [message, setMessage] = useState("正在读取老师发布的课程…");
  // 会话只能从 effect 里读到：渲染期直接 currentSession() 会让服务端(null)与
  // 客户端首帧(真实登录态)文本不一致，触发 React #418 水合错误。
  const [sessionState, setSessionState] = useState<ReturnType<typeof currentSession>>(null);

  useEffect(() => {
    const session = currentSession();
    setSessionState(session);
    if (!session || session.role !== "student") {
      setMessage("请先使用学生账号登录后查看课程。");
      return;
    }
    void currentUser(session.accessToken).then(async (user) => {
      if (!user.classId) throw new Error("老师还没有为你分配班级。");
      const published = await listStudentCourses(session.accessToken, user.classId);
      setCourses(published);
      // 作业可以关联自己的一件作品，作品列表读不到也不该挡住学习。
      void listMyWorks(session.accessToken).then(setMyWorks).catch(() => setMyWorks([]));
      const [progress, homework] = await Promise.all([listMyLearningProgress(session.accessToken), listMyHomework(session.accessToken)]);
      setProgressByCourse(Object.fromEntries(progress.map((item) => [item.courseId, item])));
      setHomeworkByCourse(homework.reduce<Record<string, HomeworkSubmission[]>>((result, item) => ({ ...result, [item.courseId]: [...(result[item.courseId] ?? []), item] }), {}));
      setMessage(published.length ? "" : "老师暂时还没有发布课程，稍后再来看看。");
    }).catch((error: unknown) => setMessage(error instanceof Error ? error.message : "课程加载失败。"));
  }, []);

  async function toggleCourse(course: ManagedCourse) {
    const session = currentSession();
    if (!session) return;
    if (openCourse === course.courseId) return setOpenCourse(null);
    try {
      const user = await currentUser(session.accessToken);
      if (!user.classId) throw new Error("没有可用班级。");
      const nextMaterials = await listStudentCourseMaterials(session.accessToken, user.classId, course.courseId);
      setMaterials((current) => ({ ...current, [course.courseId]: nextMaterials }));
      setOpenCourse(course.courseId);
      setCurrentStep(0);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "课程资源加载失败。");
    }
  }

  async function downloadMaterial(material: CourseMaterial) {
    const session = currentSession();
    if (!session) return setMessage("请先登录后再下载课件。");
    try {
      await downloadCourseMaterial(session.accessToken, material.materialId, material.filename);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "课件下载失败。");
    }
  }

  async function markCourseComplete(course: ManagedCourse) {
    const session = currentSession();
    if (!session) return;
    try {
      const total = course.studentFlow.length || course.blocks.length || 1;
      const progress = await upsertLearningProgress(session.accessToken, course.courseId, { percent: 100, completed: true, lastBlockIndex: total - 1 });
      setProgressByCourse((current) => ({ ...current, [course.courseId]: progress }));
      void recordLearningEvent(session.accessToken, "lesson.completed", course.title).catch(() => setMessage((current) => `${current}（完成记录没能同步，请稍后刷新确认。）`));
      setMessage(`已记录“${course.title}”的学习完成。`);
    } catch (error) { setMessage(error instanceof Error ? error.message : "完成进度保存失败。"); }
  }

  async function sendHomework(course: ManagedCourse) {
    const session = currentSession();
    if (!session) return;
    if (course.archived) return setMessage("课程已结课，不能再提交作业。");
    if (!homeworkDraft.trim()) return setMessage("请先写下这次作业的内容，再选择要关联的作品。");
    try {
      const submission = await submitHomework(session.accessToken, course.courseId, homeworkDraft.trim(), assetDrafts[course.courseId] || undefined);
      setHomeworkByCourse((current) => ({ ...current, [course.courseId]: [submission, ...(current[course.courseId] ?? [])] }));
      void recordLearningEvent(session.accessToken, "homework.submitted", course.title).catch(() => setMessage((current) => `${current}（作业提交记录没能同步，请稍后刷新确认。）`));
      setHomeworkDraft("");
      setAssetDrafts((current) => ({ ...current, [course.courseId]: "" }));
      setMessage("作业已提交，老师批改后会在这里看到反馈。");
    } catch (error) { setMessage(error instanceof Error ? error.message : "作业提交失败。"); }
  }

  const visibleCourses = courses.length ? courses : exampleCourses;
  const completedCount = Object.values(progressByCourse).filter((item) => item.completed).length;
  const lessonFor = (course: ManagedCourse, index: number) => course.lessons?.[index];
  return <main className="catalog-shell catalog-shell--topbar"><StudentTopBar active="/courses" /><header className="catalog-header"><p className="student-home__eyebrow">MY COURSES</p><h1>我的课程</h1><p>跟着老师的步骤学习，不只是得到结果，还要知道为什么这样做。</p></header>{message && <p className="course-upload-status">{message}</p>}<div className="course-learning-summary"><article><small>课程总数</small><strong>{courses.length || exampleCourses.length}</strong><span>{courses.length ? "老师已发布" : "平台示例课程"}</span></article><article><small>已完成</small><strong>{completedCount}</strong><span>保存到你的学习记录</span></article><article className={sessionState?.role === "student" ? "is-ready" : "is-warning"}><small>学习状态</small><strong>{sessionState?.role === "student" ? "已登录" : "未登录"}</strong><span>{sessionState?.role === "student" ? "可保存进度和提交作业" : "登录后同步学习进度"}</span></article></div><p className="example-note">这里会出现老师发布给你的课程。下面是平台准备的示例课程，登录学生账号后可继续学习并保存进度。{!sessionState && <> <a className="teacher-secondary-link" href="/login?next=/courses">现在登录 →</a></>}</p><div className="course-grid">{visibleCourses.map((course, index) => <article className={`course-card course-card--${["cyan", "violet", "amber"][index % 3]}`} key={course.courseId}><div className="course-icon">▣</div><span>{course.studentFlow.length || course.blocks.length} 个学习步骤</span>{course.archived && <span className="status-pill">已结课</span>}<h2>{course.title}</h2><p>{course.summary || "包含老师准备的学习步骤、示例与挑战任务。"}</p><ol>{course.studentFlow.slice(0, 3).map((step) => <li key={step}>{step}</li>)}</ol><button type="button" onClick={() => void toggleCourse(course)}>{openCourse === course.courseId ? "收起课程" : "开始学习"}</button>{openCourse === course.courseId && <section className="course-player"><aside><b>学习步骤</b>{(course.studentFlow.length ? course.studentFlow : course.blocks.map((block) => block.content)).map((step, stepIndex) => <button className={stepIndex === currentStep ? "is-active" : ""} type="button" key={`${step}-${stepIndex}`} onClick={() => setCurrentStep(stepIndex)}><i>{stepIndex + 1}</i>{step}</button>)}</aside><div className="course-player__lesson"><p>第 {currentStep + 1} 步</p><h3>{(course.studentFlow.length ? course.studentFlow : course.blocks.map((block) => block.content))[currentStep] ?? "开始你的创作"}</h3>{course.blocks[currentStep] && <div className="course-player__block"><span>老师提示</span><p>{course.blocks[currentStep].content}</p></div>}{(materials[course.courseId] ?? []).filter((material) => !material.lessonId || material.lessonId === lessonFor(course, currentStep)?.lessonId).length > 0 && <div className="course-player__block"><span>本课课件</span>{materials[course.courseId].filter((material) => !material.lessonId || material.lessonId === lessonFor(course, currentStep)?.lessonId).map((material) => <button key={material.materialId} type="button" className="course-material-link" onClick={() => void downloadMaterial(material)}>{material.filename}</button>)}</div>}{course.promptExamples[currentStep] && <div className="course-player__prompt"><b>可以这样对 AI 说</b><p>{course.promptExamples[currentStep]}</p><button type="button" onClick={() => navigator.clipboard?.writeText(course.promptExamples[currentStep])}>复制提示词</button></div>}<a href={practiceRoute(course, currentStep)} className="teacher-primary-link">去创作实践 →</a><div className="course-progress-box"><button type="button" className="teacher-secondary-link" onClick={() => void markCourseComplete(course)}>完成本节课</button>{course.archived ? <div className="course-archived-note"><span className="status-pill">已结课</span><p>课程已结课，作业提交已关闭，之前提交的作业和老师的批注仍可以查看。</p></div> : <div className="course-homework-box"><textarea value={homeworkDraft} onChange={(event) => setHomeworkDraft(event.target.value)} placeholder="写下这次作业的说明，例如你在作品里做了什么、还想改进什么。" /><label>关联我的作品（可选）<select value={assetDrafts[course.courseId] ?? ""} onChange={(event) => setAssetDrafts((current) => ({ ...current, [course.courseId]: event.target.value }))}><option value="">不关联作品（纯文本作业）</option>{myWorks.map((work) => <option key={work.assetId} value={work.assetId}>{work.title || work.assetId}</option>)}</select></label><button type="button" className="teacher-secondary-link" onClick={() => void sendHomework(course)}>提交作业</button></div>}</div></div></section>}</article>)}</div></main>;
}
