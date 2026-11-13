"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";

import { apiUrl, DocumentOutline } from "../../../src/api-client";
import { GalleryWork, galleryMediaUrl } from "../../../src/gallery";
import { videoFrameSrc } from "../../../src/work-cover";
import { FullscreenButton, useFullscreenPreview } from "../../components/fullscreen-preview";
import { WorkDocumentPreview } from "../../components/work-document-preview";
import styles from "../../showcase/showcase.module.css";
import detail from "../gallery.module.css";

const KIND_LABEL: Record<string, string> = { webpage: "网页 / 小游戏", image: "AI 绘画", video: "视频", music: "音乐", document: "课件 / 演示文稿", text: "文字" };
const KIND_ICON: Record<string, string> = { webpage: "⌘", image: "◉", video: "▶", music: "♫", document: "▤", text: "✎" };

interface OutlineState {
  outline: DocumentOutline | null;
  loading: boolean;
  error: string;
}

function Preview({ work, outlineState }: { work: GalleryWork; outlineState: OutlineState }) {
  const { containerRef, isFullscreen, supported, toggle } = useFullscreenPreview<HTMLDivElement>();
  const play = galleryMediaUrl(work.playUrl);
  const image = galleryMediaUrl(work.coverUrl || work.previewUrl);
  const media = galleryMediaUrl(work.previewUrl || work.coverUrl);
  const fullscreenButton = (label: string) => supported
    ? <FullscreenButton className={detail.fullscreenButton} label={label} isFullscreen={isFullscreen} onClick={toggle} />
    : null;

  if (work.kind === "webpage" && play) {
    // Inline HTML is served from our own API with an opaque origin sandbox so a
    // game script can never read the visitor's session. Static imported games
    // keep same-origin so their own assets and localStorage keep working.
    // allow="fullscreen" is the Permissions Policy form of the old
    // allowfullscreen flag; it is NOT a valid sandbox token.
    const inline = work.playUrl.startsWith("/gallery/");
    const sandbox = inline
      ? "allow-scripts allow-forms allow-popups allow-modals"
      : "allow-scripts allow-same-origin allow-forms allow-popups allow-modals";
    return (
      <div className={detail.preview} ref={containerRef}>
        <div className={detail.frameWrap}>
          <iframe className={detail.frame} title={`${work.title}在线预览`} src={play} sandbox={sandbox} allow="fullscreen" loading="lazy" />
        </div>
        <div className={detail.previewBar}>
          <span>作品正在运行中 · 可以直接操作</span>
          {fullscreenButton("全屏玩")}
        </div>
      </div>
    );
  }
  if (work.kind === "document") {
    // 课件没有「播放」这回事：能内嵌就内嵌（PDF），不能就换成目录卡片。
    return (
      <WorkDocumentPreview
        outline={outlineState.outline}
        loading={outlineState.loading}
        error={outlineState.error}
        fileUrl={galleryMediaUrl(work.documentUrl ?? "")}
        title={work.title}
      />
    );
  }
  if (work.kind === "image" && (image || media)) {
    return <div className={detail.preview} ref={containerRef}><img className={detail.image} src={image || media} alt={`${work.title}作品`} /><div className={detail.previewBar}><span>AI 绘画作品</span>{fullscreenButton("全屏查看")}</div></div>;
  }
  if (work.kind === "video" && media) {
    return <div className={detail.preview} ref={containerRef}><video className={detail.image} controls autoPlay muted playsInline src={videoFrameSrc(media)}>你的浏览器暂不支持视频播放。</video><div className={detail.previewBar}><span>视频作品 · 点击播放</span>{fullscreenButton("全屏观看")}</div></div>;
  }
  if (work.kind === "music" && media) {
    return <div className={detail.preview}><div className={detail.audio}><span>♫</span><audio controls src={media}>你的浏览器暂不支持音频播放。</audio></div>{work.lyrics && <details open><summary>查看歌词</summary><pre>{work.lyrics}</pre></details>}<div className={detail.previewBar}><span>音乐作品</span></div></div>;
  }
  return <div className={detail.emptyPreview}><span>{KIND_ICON[work.kind] ?? "✦"}</span><p>这件作品暂时没有可展示的内容。</p></div>;
}

/** 详情页底部的一句操作提示，按作品类型给不同的话。 */
function tipFor(kind: string): string {
  if (kind === "document") return "💡 课件可以先看目录，想留存原件就点「下载课件」；PPTX / Word 需要下载后用本机软件打开。";
  if (kind === "webpage") return "💡 小游戏可以直接用鼠标或键盘操作；想全屏玩，点预览条里的「全屏」按钮，按 Esc 就能回到页面。";
  return "💡 看完可以回到展厅，再挑一件感兴趣的作品看看。";
}

export default function GalleryDetailPage() {
  const params = useParams<{ id: string }>();
  const [work, setWork] = useState<GalleryWork | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "missing">("loading");
  const [outlineState, setOutlineState] = useState<OutlineState>({ outline: null, loading: false, error: "" });

  useEffect(() => {
    if (!params.id) return;
    let cancelled = false;
    fetch(apiUrl(`/gallery/works/${encodeURIComponent(params.id)}`), { cache: "no-store" })
      .then((response) => { if (!response.ok) throw new Error("not found"); return response.json() as Promise<{ work: GalleryWork }>; })
      .then((data) => { if (!cancelled) { setWork(data.work); setState("ready"); } })
      .catch(() => { if (!cancelled) setState("missing"); });
    return () => { cancelled = true; };
  }, [params.id]);

  const outlineUrl = work?.kind === "document" ? work.outlineUrl ?? "" : "";
  useEffect(() => {
    if (!outlineUrl) return;
    let cancelled = false;
    setOutlineState({ outline: null, loading: true, error: "" });
    fetch(galleryMediaUrl(outlineUrl), { cache: "no-store" })
      .then((response) => { if (!response.ok) throw new Error("outline"); return response.json() as Promise<DocumentOutline>; })
      .then((data) => { if (!cancelled) setOutlineState({ outline: data, loading: false, error: "" }); })
      .catch(() => { if (!cancelled) setOutlineState({ outline: null, loading: false, error: "课件目录暂时读不出来，可以直接下载原件查看。" }); });
    return () => { cancelled = true; };
  }, [outlineUrl]);

  return (
    <main className={styles.page}>
      <header className={styles.topbar}>
        <a href="/gallery" className={styles.backLink}>← 回到作品展厅</a>
        <div className={styles.topActions}><a href="/" className={styles.createButton}>回到创作岛</a></div>
      </header>

      {state === "loading" && <div className={styles.statePanel}><h2>正在打开作品…</h2><p>小游戏第一次加载会稍微慢一点，请稍等。</p></div>}
      {state === "missing" && <div className={styles.statePanel}><h2>这件作品暂时看不了</h2><p>它可能已经被下架了。回展厅看看其他作品吧。</p><div><a className={styles.primaryAction} href="/gallery">回到作品展厅</a></div></div>}
      {state === "ready" && work && (
        <div className={detail.layout}>
          <section className={detail.main} aria-label="作品预览">
            <Preview work={work} outlineState={outlineState} />
            <div className={detail.tip}>{tipFor(work.kind)}</div>
          </section>
          <article className={detail.side}>
            <p className={styles.eyebrow}>✦ {KIND_LABEL[work.kind] ?? "创意作品"} · {KIND_ICON[work.kind] ?? "✦"}</p>
            <h1>{work.title}</h1>
            <p className={detail.sub}>{work.featured ? "老师精选作品" : "同学作品"} · 适合 {work.gradeMin}-{work.gradeMax} 年级</p>
            {/* 简介为空时整块不渲染：宁可少一块，也不要出现空的「作品简介」标题。 */}
            {work.summary && (
              <section className={detail.block}>
                <h2>作品简介</h2>
                <div className={detail.summary}>{work.summary}</div>
              </section>
            )}
            {/* 一句话创作想法是补充信息，降级成灰色引文，标题也不再冒充「简介」。 */}
            {work.prompt && (
              <section className={detail.block}>
                <h2>创作想法</h2>
                <div className={detail.quote}>{work.prompt}</div>
              </section>
            )}
            <section className={detail.block}><h2>你也可以试试</h2><p>登录后选一种创作方式，用一句话描述你想要的画面或游戏，AI 就会帮你做出来。</p></section>
            <div className={detail.actions}><a href="/login">我也要做一个 →</a><a href="/gallery">看看更多作品</a></div>
          </article>
        </div>
      )}
    </main>
  );
}
