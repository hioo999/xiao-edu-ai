"use client";

import { useEffect, useState } from "react";

import { batchReviewWorks, CreativeWork, currentSession, listReviewWorks } from "../../../src/api-client";
import { resolveWorkCover } from "../../../src/work-cover";
import { useWorkMediaUrl } from "../../components/use-work-media-url";
import styles from "./review.module.css";

const KIND_ICONS: Record<string, string> = { webpage: "⌘", image: "◉", music: "♫", video: "▶", document: "▤", text: "✎" };

/** 96×72 缩略图：和展厅同一套封面回退，审核页看到的封面就是上墙后的封面。 */
function ReviewThumb({ work }: { work: CreativeWork }) {
  const source = useWorkMediaUrl(resolveWorkCover(work).source);
  if (source) return <img className={styles.thumb} src={source} alt={`${work.title}封面缩略图`} loading="lazy" />;
  return <span className={styles.thumbFallback} aria-hidden="true">{KIND_ICONS[work.kind] ?? "✦"}</span>;
}

export default function TeacherReviewPage() {
  const [works, setWorks] = useState<CreativeWork[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [status, setStatus] = useState("");
  /** 退回意见：批量退回时统一写一句，学生端原样显示。 */
  const [rejectNote, setRejectNote] = useState("");

  async function refresh() {
    const session = currentSession();
    if (!session) return;
    try {
      setWorks(await listReviewWorks(session.accessToken, {}));
    } catch {
      setStatus("无法读取作品审核列表。");
    }
  }

  useEffect(() => { void refresh(); }, []);

  async function review(state: "approved" | "rejected", featured: boolean) {
    const session = currentSession();
    if (!session || !selected.length) return setStatus("请先勾选作品。");
    // 退回必须写理由：学生端「我的作品」里显示的就是这句话，空着等于只丢回去一个状态。
    if (state === "rejected" && !rejectNote.trim()) return setStatus("退回作品前请先写清修改意见。");
    try {
      await batchReviewWorks(session.accessToken, selected, state, featured, rejectNote.trim());
      setStatus(`已处理 ${selected.length} 个作品。`);
      setSelected([]);
      setRejectNote("");
      await refresh();
    } catch {
      setStatus("批量审核失败。");
    }
  }

  return (
    <main className="teacher-shell">
      <header className="teacher-home-header"><div><p className="student-home__eyebrow">WORK REVIEW</p><h1>作品审核</h1><p>审核学生作品，通过后进入作品墙，供其他同学学习和点赞。</p></div></header>
      {status && <div className="settings-note">{status}</div>}
      {works.length > 0 && <div className="teacher-toolbar">
        <div><strong>{works.length} 个作品</strong></div>
        <div className="teacher-toolbar__actions">
          <input
            className="teacher-input"
            aria-label="退回意见"
            placeholder="退回意见（退回时必填）"
            value={rejectNote}
            maxLength={400}
            onChange={(event) => setRejectNote(event.target.value)}
          />
          <button onClick={() => void review("approved", false)}>批量通过</button>
          <button onClick={() => void review("approved", true)}>通过并精选</button>
          <button onClick={() => void review("rejected", false)} disabled={!rejectNote.trim()}>批量退回</button>
        </div>
      </div>}
      {works.length === 0 ? (
        <div className="teacher-empty-state">
          <span className="teacher-empty-state__icon" aria-hidden="true">✓</span>
          <h2>暂时没有待审核的作品</h2>
          <p>学生提交作品后会出现在这里。你可以先去班级管理看看学生进度，或为下一节课准备课程。</p>
          <div className="teacher-empty-state__actions">
            <a className="teacher-primary-link" href="/teacher/classes">去班级管理</a>
            <a className="teacher-secondary-link" href="/teacher/courses">编辑课程</a>
          </div>
        </div>
      ) : (
      <div className="backoffice-table">
        <div><span>全选</span><span>作品</span><span>类型</span><span>学科 / 用途</span><span>状态</span><span>操作</span></div>
        {works.map((work) => <div key={work.assetId}>
          <span><input type="checkbox" checked={selected.includes(work.assetId)} onChange={(event) => setSelected((prev) => event.target.checked ? [...prev, work.assetId] : prev.filter((id) => id !== work.assetId))} /></span>
          <strong className={styles.workCell}>
            <ReviewThumb work={work} />
            <span className={styles.text}>
              <span className={styles.title}>{work.title}</span>
              {work.summary
                ? <small className={styles.summary}>{work.summary}</small>
                : <small className={`${styles.summary} ${styles.summaryEmpty}`}>这件作品还没有简介{work.prompt ? `：${work.prompt}` : "，也没有创作想法。"}</small>}
            </span>
          </strong>
          <span>{work.kind}</span>
          <span className={styles.classCell}>{work.subject || work.purpose ? `${work.subject ?? "未分学科"} · ${work.purpose ?? "未分用途"}` : "未分类"}</span>
          <span>
            <span className="status-pill">{work.reviewState === "approved" ? "已通过" : work.reviewState === "rejected" ? "已退回" : "待审核"}</span>
            {work.reviewState === "rejected" && work.reviewNote
              ? <small className={styles.summary} style={{ display: "block", marginTop: 4 }} title={work.reviewNote}>退回意见：{work.reviewNote}</small>
              : null}
          </span>
          <span><a className="teacher-secondary-link" href={`/works/${work.assetId}`}>查看</a></span>
        </div>)}
      </div>
      )}
    </main>
  );
}
