"use client";

import { FormattedCreativeText } from "./formatted-creative-text";
import styles from "./work-text-preview.module.css";

/**
 * 文字作品在详情页 / 分享页的预览。
 *
 * 排版不另起一套：正文直接用 `FormattedCreativeText`，与创作工作区里
 * 孩子刚写完时看到的版式一模一样（16px / 行高 2 / 首行缩进 2em）。
 * 这里只负责「纸张、行宽、可滚动高度」和一页取不到正文时怎么说话。
 */
export interface WorkTextPreviewProps {
  /** 正文纯文本；为空时按 loading / error 出提示。 */
  text: string;
  /** 正在取正文。大件正文走 contentUrl 另取，不在详情 JSON 里。 */
  loading?: boolean;
  /** 取正文失败的原因；没有正文时才显示。 */
  error?: string;
}

// 历史数据里存在 kind=text、内容却是一整页 HTML 的作品。
// 当正文渲染会把标签原样印出来，这种改用 iframe，和网页作品一致。
const HTML_DOCUMENT = /^\s*(?:<!doctype\s+html|<html[\s>])/i;

export function WorkTextPreview({ text, loading = false, error = "" }: WorkTextPreviewProps) {
  if (text && HTML_DOCUMENT.test(text)) {
    return <iframe className={styles.frame} title="文字作品预览" sandbox="allow-scripts" srcDoc={text} />;
  }
  if (text) {
    return (
      <div className={styles.paper}>
        <div className={styles.body}>
          <FormattedCreativeText text={text} />
        </div>
      </div>
    );
  }
  return (
    <div className={styles.paper}>
      <div className={styles.empty}>
        <strong>{loading ? "正在打开作品正文…" : "正文暂时读不出来"}</strong>
        <p>{loading ? "稍等一下，正在把这篇作品取回来。" : error || "可能是网络抖动，刷新页面再试一次。"}</p>
      </div>
    </div>
  );
}
