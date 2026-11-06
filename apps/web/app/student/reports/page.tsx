"use client";

import { useEffect, useState } from "react";

import { currentSession, LearningReport, myCreditEntries, myCredits, myLearningReport, StudentCredits, UsageEntry } from "../../../src/api-client";

const entryKindLabels: Record<string, string> = { grant: "发放", charge: "扣费", refund: "退款" };

function formatEntryTime(value: string): string {
  if (!value) return "—";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString("zh-CN", { hour12: false });
}

export default function StudentReportsPage() {
  const [report, setReport] = useState<LearningReport | null>(null);
  const [message, setMessage] = useState("");
  const [credits, setCredits] = useState<(StudentCredits & { configured: boolean }) | null>(null);
  const [creditEntries, setCreditEntries] = useState<UsageEntry[]>([]);

  useEffect(() => {
    const session = currentSession();
    if (!session) { setMessage("登录后即可查看自己的成长报告。"); return; }
    void myLearningReport(session.accessToken).then(setReport).catch(() => setMessage("成长报告还没有生成：完成课程、提交作业后会自动出现在这里。"));
    if (session.role !== "student") return;
    void myCredits(session.accessToken)
      .then(async (balance) => {
        setCredits(balance);
        // 未开通积分制的学生整块不渲染，避免显示 0 积分造成误解。
        if (balance.configured) setCreditEntries(await myCreditEntries(session.accessToken, 10));
      })
      .catch(() => setCredits(null));
  }, []);

  return (
    <main className="catalog-shell student-report-page">
      <a href="/" className="workspace-back">← 创作大厅</a>
      <p className="student-home__eyebrow">MY GROWTH</p>
      <h1>我的成长报告</h1>
      {message && <div className="settings-note">{message}</div>}
      {report && <div className="report-highlight"><strong>本周学习小结</strong><span>你的每一次课程和作业都会被记录，并标注为 AI 辅助创作。</span></div>}
      {report && <div className="teacher-card-grid">
        <article className="teacher-card"><span>完成课程</span><h2>{report.completedLessons.length} 节</h2><p>{report.completedLessons.length ? report.completedLessons.join("、") : "从第一节课开始吧。"}</p></article>
        <article className="teacher-card"><span>提交作业</span><h2>{report.submittedAssignments.length} 次</h2><p>{report.submittedAssignments.length ? report.submittedAssignments.join("、") : "完成课程后提交作品。"}</p></article>
        <article className="teacher-card"><span>已批改</span><h2>{report.reviewedAssignments.length} 次</h2><p>{report.reviewedAssignments.length ? report.reviewedAssignments.join("、") : "等待老师批改反馈。"}</p></article>
        <article className="teacher-card"><span>AI 辅助</span><h2>{report.aiGenerated ? "已标注" : "未标注"}</h2><p>平台会如实标记 AI 生成内容，帮助你了解自己的创作过程。</p></article>
      </div>}
      {credits?.configured && <section className="student-report-credits">
        <h2>我的积分</h2>
        <div className="teacher-card-grid">
          <article className="teacher-card"><span>可用余额</span><h2>{credits.balance}</h2><p>已扣费 {credits.spent}，进行中的创作预留 {credits.reserved}。</p></article>
          <article className="teacher-card"><span>累计发放</span><h2>{credits.granted}</h2><p>积分由老师发放，用于文字与图片、音乐、视频创作。</p></article>
        </div>
        <h3>最近 10 条积分流水</h3>
        {creditEntries.length === 0
          ? <div className="settings-note">还没有积分流水，开始创作后会显示每一次扣费与退款。</div>
          : <ul className="student-credit-entries">{creditEntries.map((entry) => (
            <li key={entry.entryId}>
              <span style={{ color: entry.amount > 0 ? "#1f8a4c" : "#475569", fontWeight: 800 }}>{entry.amount > 0 ? `+${entry.amount}` : String(entry.amount)}</span>
              <strong>{entryKindLabels[entry.kind] ?? entry.kind}</strong>
              {entry.note && <em>{entry.note}</em>}
              <small>{formatEntryTime(entry.createdAt)}</small>
            </li>
          ))}</ul>}
      </section>}
    </main>
  );
}
