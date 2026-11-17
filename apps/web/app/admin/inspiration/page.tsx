"use client";

import { useRef, useState } from "react";

import { AdminShell } from "../components/admin-shell";
import { AdminPageLayout, AdminSection } from "../components/admin-page-layout";
import { useAdminToast } from "../components/admin-ui-kit";
import { currentSession, importInspirationCase, type InspirationCase } from "../../../src/api-client";

const CAPABILITIES: Array<{ value: InspirationCase["capability"]; label: string }> = [
  { value: "html", label: "网页" },
  { value: "text", label: "文字" },
  { value: "image", label: "图片" },
  { value: "music", label: "音乐" },
  { value: "video", label: "视频" },
];
const CAPABILITY_LABEL = Object.fromEntries(CAPABILITIES.map((item) => [item.value, item.label])) as Record<InspirationCase["capability"], string>;
const DIFFICULTIES = ["入门", "进阶", "挑战"];
const GRADES = [1, 2, 3, 4, 5, 6, 7, 8, 9];

export default function InspirationAdminPage() {
  const [title, setTitle] = useState("");
  const [prompt, setPrompt] = useState("");
  const [capability, setCapability] = useState<InspirationCase["capability"]>("html");
  const [gradeMin, setGradeMin] = useState(3);
  const [gradeMax, setGradeMax] = useState(6);
  const [difficulty, setDifficulty] = useState("入门");
  const [durationMinutes, setDurationMinutes] = useState(20);
  const [interests, setInterests] = useState("创意");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const toast = useAdminToast();

  function reset() {
    setTitle("");
    setPrompt("");
    if (fileRef.current) fileRef.current.value = "";
  }

  async function submit() {
    const session = currentSession();
    if (!session) return;
    if (!title.trim() || !prompt.trim()) return setStatus("请填写灵感标题和给学生的提示词。");
    if (gradeMin > gradeMax) return setStatus("年级下限不能大于上限。");
    setBusy(true);
    setStatus("");
    try {
      await importInspirationCase(session.accessToken, {
        title,
        prompt,
        capability,
        gradeMin,
        gradeMax,
        difficulty,
        durationMinutes,
        interests,
        file: fileRef.current?.files?.[0],
      });
      reset();
      toast.show("灵感卡已发布，学生现在可以收藏并开始创作");
    } catch {
      setStatus("灵感素材上传失败，请检查登录状态和文件大小。");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AdminShell active="/admin/inspiration">
      <AdminPageLayout
        eyebrow="INSPIRATION LIBRARY"
        title="灵感卡"
        description="把案例、参考素材和提示词打包成学生可以直接开始的灵感卡。发布后按年级与兴趣标签推荐给学生。"
      >
        {status && <div className="admin-feedback" role="status">{status}</div>}

        <div className="admin-split">
          <AdminSection title="发布灵感卡" description="标题和提示词会原样展示给学生；素材用于帮助学生理解创作方向。">
            <form
              className="settings-form"
              onSubmit={(event) => { event.preventDefault(); void submit(); }}
            >
              <label>
                灵感标题
                <input value={title} onChange={(event) => setTitle(event.target.value)} placeholder="例如：会讲故事的星空网页" />
              </label>
              <label>
                创作类型
                <select value={capability} onChange={(event) => setCapability(event.target.value as InspirationCase["capability"])}>
                  {CAPABILITIES.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
                </select>
              </label>
              <label>
                年级下限
                <select value={gradeMin} onChange={(event) => setGradeMin(Number(event.target.value))}>
                  {GRADES.map((grade) => <option key={grade} value={grade}>{grade} 年级</option>)}
                </select>
              </label>
              <label>
                年级上限
                <select value={gradeMax} onChange={(event) => setGradeMax(Number(event.target.value))}>
                  {GRADES.map((grade) => <option key={grade} value={grade}>{grade} 年级</option>)}
                </select>
              </label>
              <label>
                难度
                <select value={difficulty} onChange={(event) => setDifficulty(event.target.value)}>
                  {DIFFICULTIES.map((item) => <option key={item} value={item}>{item}</option>)}
                </select>
              </label>
              <label>
                预计时长（分钟）
                <input type="number" min={5} max={120} value={durationMinutes} onChange={(event) => setDurationMinutes(Number(event.target.value) || 20)} />
              </label>
              <label>
                兴趣标签
                <input value={interests} onChange={(event) => setInterests(event.target.value)} placeholder="用英文逗号分隔，例如 创意,科学" />
              </label>
              <label>
                参考素材（可选）
                <input ref={fileRef} type="file" accept="image/*,audio/*,video/*,.html,.pdf,.zip" />
              </label>
              <label className="admin-wide-field">
                给学生的提示词
                <textarea rows={6} value={prompt} onChange={(event) => setPrompt(event.target.value)} placeholder="描述这张灵感卡要怎么开始创作" />
              </label>
              <div className="admin-wide-field admin-heading-actions">
                <button className="admin-primary-button" type="submit" disabled={busy}>{busy ? "正在发布…" : "发布灵感卡"}</button>
                <button className="admin-secondary-button" type="button" disabled={busy} onClick={reset}>清空</button>
              </div>
            </form>
          </AdminSection>

          <AdminSection title="学生端预览" description="发布后学生看到的样子，随表单实时更新。">
            <div style={{ display: "grid", gap: 8 }}>
              <span className="status-chip status-chip--good" style={{ justifySelf: "start" }}>{CAPABILITY_LABEL[capability]}</span>
              <strong style={{ fontSize: "var(--adm-fs-body)", fontWeight: 600, lineHeight: 1.35 }}>
                {title.trim() || "灵感标题会显示在这里"}
              </strong>
              <p style={{ margin: 0, color: "var(--adm-label-2)", fontSize: "var(--adm-fs-caption1)" }}>
                {gradeMin}–{gradeMax} 年级 · {difficulty} · 约 {durationMinutes} 分钟
              </p>
              <p style={{ margin: 0, color: "var(--adm-label-2)", fontSize: "var(--adm-fs-caption1)" }}>
                标签：{interests.trim() || "未填写"}
              </p>
              <p style={{ margin: "6px 0 0", fontSize: "var(--adm-fs-caption1)", lineHeight: 1.6, color: "var(--adm-label)" }}>
                {prompt.trim() || "提示词会显示在这里，告诉学生第一步做什么。"}
              </p>
            </div>
          </AdminSection>
        </div>
      </AdminPageLayout>
      {toast.node}
    </AdminShell>
  );
}
