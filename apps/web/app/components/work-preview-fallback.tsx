"use client";

import { BookOpen, Code2, FileText, Image as ImageIcon, Music2, Video } from "lucide-react";
import type { LucideIcon } from "lucide-react";

import styles from "./work-preview-fallback.module.css";
import { workKindLabel } from "../../src/work-kind";

/**
 * 作品既没有可执行的预览、也没有可显示的正文时的占位。
 *
 * 原来这块把 `work.kind` 原样印在卡片上——孩子会看到 "webpage"、"text"
 * 这种英文 slug，而且没人告诉他为什么看不到。
 * 现在给三样东西：中文类型名、一句实话、一句可期待的下一步。
 * 刻意做得安静：这是「内容缺失」状态，不该用高饱和渐变把它包装成庆祝。
 */
const KIND_ICONS: Record<string, LucideIcon> = {
  webpage: Code2,
  image: ImageIcon,
  music: Music2,
  video: Video,
  document: FileText,
  text: BookOpen,
};

export function WorkPreviewFallback({ kind }: { kind: string }) {
  const label = workKindLabel(kind);
  const Icon = KIND_ICONS[kind] ?? BookOpen;
  return (
    <div className={styles.card}>
      <span className={styles.badge}>{label}作品</span>
      <div className={styles.icon} aria-hidden="true"><Icon size={30} strokeWidth={1.7} /></div>
      <p className={styles.title}>{label}作品还没有可以预览的内容</p>
      <p className={styles.note}>可能是内容还没保存好，或者还在处理中。</p>
    </div>
  );
}
