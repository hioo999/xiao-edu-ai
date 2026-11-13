"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";

import { apiUrl } from "../../../src/api-client";
import { GalleryWork, galleryMediaUrl } from "../../../src/gallery";
import { FullscreenButton, useFullscreenPreview } from "../../components/fullscreen-preview";
import styles from "../../showcase/showcase.module.css";
import detail from "../gallery.module.css";

const KIND_LABEL: Record<string, string> = { webpage: "网页 / 小游戏", image: "AI 绘画", video: "视频", music: "音乐", text: "文字" };
const KIND_ICON: Record<string, string> = { webpage: "⌘", image: "◉", video: "▶", music: "♫", text: "✎" };

function Preview({ work }: { work: GalleryWork }) {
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
  if (work.kind === "image" && (image || media)) {
    return <div className={detail.preview} ref={containerRef}><img className={detail.image} src={image || media} alt={`${work.title}作品`} /><div className={detail.previewBar}><span>AI 绘画作品</span>{fullscreenButton("全屏查看")}</div></div>;
  }
  if (work.kind === "video" && media) {
    return <div className={detail.preview} ref={containerRef}><video className={detail.image} controls autoPlay muted playsInline src={media}>你的浏览器暂不支持视频播放。</video><div className={detail.previewBar}><span>视频作品 · 点击播放</span>{fullscreenButton("全屏观看")}</div></div>;
  }
  if (work.kind === "music" && media) {
    return <div className={detail.preview}><div className={detail.audio}><span>♫</span><audio controls src={media}>你的浏览器暂不支持音频播放。</audio></div>{work.lyrics && <details open><summary>查看歌词</summary><pre>{work.lyrics}</pre></details>}<div className={detail.previewBar}><span>音乐作品</span></div></div>;
  }
  return <div className={detail.emptyPreview}><span>{KIND_ICON[work.kind] ?? "✦"}</span><p>这件作品暂时没有可展示的内容。</p></div>;
}

export default function GalleryDetailPage() {
  const params = useParams<{ id: string }>();
  const [work, setWork] = useState<GalleryWork | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "missing">("loading");

  useEffect(() => {
    if (!params.id) return;
    let cancelled = false;
    fetch(apiUrl(`/gallery/works/${encodeURIComponent(params.id)}`), { cache: "no-store" })
      .then((response) => { if (!response.ok) throw new Error("not found"); return response.json() as Promise<{ work: GalleryWork }>; })
      .then((data) => { if (!cancelled) { setWork(data.work); setState("ready"); } })
      .catch(() => { if (!cancelled) setState("missing"); });
    return () => { cancelled = true; };
  }, [params.id]);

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
            <Preview work={work} />
            <div className={detail.tip}>💡 小游戏可以直接用鼠标或键盘操作；想全屏玩，点预览条里的「全屏」按钮，按 Esc 就能回到页面。</div>
          </section>
          <article className={detail.side}>
            <p className={styles.eyebrow}>✦ {KIND_LABEL[work.kind] ?? "创意作品"} · {KIND_ICON[work.kind] ?? "✦"}</p>
            <h1>{work.title}</h1>
            <p className={detail.sub}>{work.featured ? "老师精选作品" : "同学作品"} · 适合 {work.gradeMin}-{work.gradeMax} 年级</p>
            <section className={detail.block}><h2>这件作品是怎么来的</h2><p>{work.prompt || "创作者用一句话描述想法，AI 帮他把想法变成了作品。"}</p></section>
            <section className={detail.block}><h2>你也可以试试</h2><p>登录后选一种创作方式，用一句话描述你想要的画面或游戏，AI 就会帮你做出来。</p></section>
            <div className={detail.actions}><a href="/login">我也要做一个 →</a><a href="/gallery">看看更多作品</a></div>
          </article>
        </div>
      )}
    </main>
  );
}
