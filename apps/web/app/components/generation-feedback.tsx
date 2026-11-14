"use client";

import { Check, X } from "lucide-react";
import "./generation-feedback.css";

// 只使用后端真实发生的阶段，避免伪造细粒度进度（媒体类走真实轮询，文本类是一次阻塞调用）。
export type GenerationStage = "idle" | "submitting" | "generating" | "saving" | "done";

export type GenerationStep = { stage: GenerationStage; label: string };

export function activeStepIndex(steps: GenerationStep[], stage: GenerationStage): number {
  if (stage === "idle") return -1;
  const index = steps.findIndex((step) => step.stage === stage);
  return index >= 0 ? index : steps.length - 1;
}

export function GenerationProgress({ steps, stage, elapsed, hint }: { steps: GenerationStep[]; stage: GenerationStage; elapsed: number; hint?: string }) {
  const activeIndex = activeStepIndex(steps, stage);
  const current = steps[Math.max(0, activeIndex)];
  return <div className="gf-progress" role="status" aria-live="polite">
    <div className="gf-progress__head"><span className="gf-progress__spinner" aria-hidden="true" /><strong>{current ? `${current.label}…` : "正在准备…"}</strong><em>{elapsed}s</em></div>
    <ol className="gf-progress__steps">
      {steps.map((step, index) => {
        const state = index < activeIndex ? "is-done" : index === activeIndex ? "is-active" : "is-pending";
        return <li key={step.label} className={state}>{index < activeIndex ? <Check size={12} aria-hidden="true" /> : <span className="gf-progress__dot" aria-hidden="true" />}{step.label}</li>;
      })}
    </ol>
    <div className="gf-progress__track" aria-hidden="true"><span /></div>
    <small>{hint ?? `已用 ${elapsed} 秒，正在等模型返回。请不要关闭页面或重复提交。`}</small>
  </div>;
}

export function GenerationToast({ notice, onClose }: { notice: { title: string; detail: string } | null; onClose: () => void }) {
  if (!notice) return null;
  return <div className="gf-toast" role="status" aria-live="polite">
    <span className="gf-toast__icon" aria-hidden="true"><Check size={15} /></span>
    <div><strong>{notice.title}</strong><small>{notice.detail}</small></div>
    <button type="button" className="gf-toast__close" aria-label="关闭提示" onClick={onClose}><X size={14} /></button>
  </div>;
}
