"use client";

import type { DocumentOutline } from "../../src/api-client";
import styles from "./work-document.module.css";

/**
 * 课件作品在详情页的预览。
 *
 * PDF 直接内嵌（后端对 `/document` 放行了 iframe 的同源限制），
 * PPTX / DOCX 浏览器无法内嵌，改成一页可读的大纲卡片 + 下载按钮：
 * 老师和学生都能先看清「这一课讲什么」，再决定要不要下载原件。
 */
export interface WorkDocumentPreviewProps {
  /** 课件大纲；还没取到或解析失败时为 null。 */
  outline: DocumentOutline | null;
  /** 正在读大纲。 */
  loading: boolean;
  /** 读大纲的失败原因，非空时提示但保留下载入口。 */
  error: string;
  /** 已就绪的课件地址：pdf 内嵌用它，其它格式做下载链接。 */
  fileUrl: string;
  /** 作品标题，用于 iframe 标题与下载文件名。 */
  title: string;
}

const KIND_LABEL: Record<string, string> = { pptx: "演示文稿", docx: "Word 文档", pdf: "PDF 课件" };

export function WorkDocumentPreview({ outline, loading, error, fileUrl, title }: WorkDocumentPreviewProps) {
  const isPdf = outline?.kind === "pdf";
  const downloadHref = fileUrl || undefined;

  if (isPdf && fileUrl) {
    return (
      <div className={styles.wrap}>
        <div className={styles.frameWrap}>
          <iframe className={styles.frame} title={`${title}课件预览`} src={fileUrl} loading="lazy" />
        </div>
        <div className={styles.frameBar}>
          <span>PDF 课件 · 可以直接翻页阅读</span>
          {downloadHref ? <a className={styles.download} href={downloadHref} download={`${title}.pdf`}>下载课件</a> : null}
        </div>
      </div>
    );
  }

  return (
    <div className={styles.wrap}>
      <div className={styles.card}>
        <div className={styles.head}>
          <span className={styles.kindTag}>▤ {KIND_LABEL[outline?.kind ?? ""] ?? "课件"}</span>
          <strong className={styles.title}>{outline?.title || title}</strong>
          <small className={styles.hint}>
            {outline?.slides.length
              ? `共 ${outline.slides.length} 页${outline.truncated ? "（只展示前几页）" : ""}`
              : "浏览器不能直接翻开这个格式，先看看目录再下载原件"}
          </small>
        </div>

        {loading && <p className={styles.state}>正在整理课件目录…</p>}
        {!loading && error && <p className={styles.state}>{error}</p>}
        {!loading && !error && outline && outline.slides.length > 0 && (
          <ol className={styles.slides}>
            {outline.slides.map((slide) => (
              <li className={styles.slide} key={`${slide.index}-${slide.title}`}>
                <span className={styles.slideIndex}>{slide.index}</span>
                <div>
                  {slide.title ? <h4 className={styles.slideTitle}>{slide.title}</h4> : null}
                  {slide.bullets.length > 0 && (
                    <ul className={styles.bullets}>
                      {slide.bullets.map((bullet, index) => <li key={`${slide.index}-${index}`}>{bullet}</li>)}
                    </ul>
                  )}
                </div>
              </li>
            ))}
          </ol>
        )}
        {!loading && !error && outline && outline.slides.length === 0 && (
          <p className={styles.state}>这份课件的文字内容都在图片里，下载后可以完整查看。</p>
        )}

        {downloadHref ? <a className={styles.download} href={downloadHref} download>下载课件</a> : null}
      </div>
    </div>
  );
}
