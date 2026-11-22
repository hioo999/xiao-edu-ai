"use client";

import { useEffect, useMemo, useState } from "react";
import type { CSSProperties } from "react";

import { WORK_PURPOSES, WORK_SUBJECTS } from "../../src/api-client";
import { fetchGalleryWorks, GalleryWork, galleryMediaUrl } from "../../src/gallery";
import { resolveWorkCover, videoFrameSrc, workCoverHue, workIntroText } from "../../src/work-cover";
import styles from "../showcase/showcase.module.css";
import detail from "./gallery.module.css";

const KINDS: { id: string; label: string; icon: string }[] = [
  { id: "all", label: "全部作品", icon: "✦" },
  { id: "webpage", label: "小游戏 / 网页", icon: "⌘" },
  { id: "image", label: "AI 绘画", icon: "◉" },
  { id: "video", label: "视频", icon: "▶" },
  { id: "music", label: "音乐", icon: "♫" },
  { id: "document", label: "课件 / 演示文稿", icon: "▤" },
  { id: "text", label: "文字", icon: "✎" },
];

const KIND_LABEL: Record<string, string> = { webpage: "网页", image: "图片", video: "视频", music: "音乐", document: "课件", text: "文字" };
const KIND_ICON: Record<string, string> = { webpage: "⌘", image: "◉", video: "▶", music: "♫", document: "▤", text: "✎" };
const KIND_TONE: Record<string, string> = { webpage: "violet", image: "mint", music: "pink", video: "amber", document: "blue", text: "blue" };
const COVER_TONES = ["violet", "mint", "pink", "amber", "blue"];

/** Give the many game cards distinct covers instead of one repeated gradient. */
function coverTone(work: GalleryWork): string {
  if (work.kind !== "webpage") return KIND_TONE[work.kind] ?? "blue";
  let hash = 0;
  for (const character of work.assetId) hash = (hash * 31 + character.charCodeAt(0)) >>> 0;
  return COVER_TONES[hash % COVER_TONES.length];
}

function originLabel(work: GalleryWork): string {
  if (work.origin === "teacher_upload") return "教师上传";
  if (work.origin === "platform") return "平台示例";
  if (work.featured) return "老师精选";
  return "同学作品";
}

/**
 * 卡片封面。
 *
 * 四级回退由 `resolveWorkCover()` 统一决定：先看后端给的封面地址（任何 kind 都认），
 * 再图片本体、再视频首帧，最后才是渐变海报——「有封面却不显示」的根因就是这里
 * 过去只对 `kind === "image"` 取图。
 */
function Cover({ work }: { work: GalleryWork }) {
  const tone = coverTone(work);
  const cover = resolveWorkCover(work);
  const source = galleryMediaUrl(cover.source);
  const placeholderHue = source ? null : workCoverHue(`${work.assetId}${work.title}`);
  return (
    <div
      className={`${styles.cover} ${styles[`cover_${tone}`]}`}
      style={placeholderHue === null ? undefined : ({ "--cover-hue": `${placeholderHue}deg` } as CSSProperties)}
    >
      {cover.layer === "video-frame" ? (
        <video
          className={detail.coverVideo}
          src={videoFrameSrc(source)}
          preload="metadata"
          muted
          playsInline
          aria-label={`${work.title}视频封面`}
        />
      ) : source ? (
        <img src={source} alt={`${work.title}作品封面`} loading="lazy" />
      ) : (
        <div className={styles.coverPlaceholder} aria-hidden="true">
          <span className={detail.coverIcon} style={{ fontSize: 42, lineHeight: 1 }}>{KIND_ICON[work.kind] ?? "✦"}</span>
          <strong className={detail.coverTitle}>{work.title}</strong>
          <small>{KIND_LABEL[work.kind] ?? "创意"}作品</small>
        </div>
      )}
      {work.kind === "webpage" && <span className={detail.coverHint}>点开就能玩</span>}
      {work.kind === "document" && <span className={detail.coverHint}>点开看目录</span>}
      {work.kind === "video" && <span className={styles.playBadge} aria-label="视频作品">▶</span>}
      <span className={styles.kindBadge}>{KIND_ICON[work.kind] ?? "✦"} {KIND_LABEL[work.kind] ?? "创意"}</span>
    </div>
  );
}

export default function GalleryPage() {
  const [works, setWorks] = useState<GalleryWork[]>([]);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [kind, setKind] = useState("all");
  const [subject, setSubject] = useState("all");
  const [purposes, setPurposes] = useState<string[]>([]);
  const [query, setQuery] = useState("");

  useEffect(() => {
    let cancelled = false;
    void fetchGalleryWorks()
      .then((items) => { if (!cancelled) { setWorks(items); setState("ready"); } })
      .catch(() => { if (!cancelled) setState("error"); });
    return () => { cancelled = true; };
  }, []);

  const visible = useMemo(() => {
    const needle = query.trim().toLocaleLowerCase("zh-CN");
    return works.filter((work) => {
      const matchesKind = kind === "all" || work.kind === kind;
      const matchesSubject = subject === "all" || work.subject === subject;
      const workPurposes = (work.purpose ?? "").split(",").map((p) => p.trim());
      const matchesPurpose = purposes.length === 0 || purposes.some((p) => workPurposes.includes(p));
      const matchesQuery = !needle || `${work.title} ${work.summary ?? ""} ${work.prompt}`.toLocaleLowerCase("zh-CN").includes(needle);
      return matchesKind && matchesSubject && matchesPurpose && matchesQuery;
    });
  }, [works, kind, subject, purposes, query]);

  const counts = useMemo(() => ({
    webpage: works.filter((w) => w.kind === "webpage").length,
    image: works.filter((w) => w.kind === "image").length,
    video: works.filter((w) => w.kind === "video").length,
    document: works.filter((w) => w.kind === "document").length,
  }), [works]);

  return (
    <main className={styles.page}>
      <header className={styles.topbar}>
        <a href="/" className={styles.backLink}>← 回到创作岛</a>
        <div className={styles.topActions}>
          <a href="/play">试玩小游戏</a>
          <a href="/login" className={styles.createButton}>我要创作</a>
        </div>
      </header>

      <section className={styles.hero}>
        <div className={styles.heroCopy}>
          <p className={styles.eyebrow}>✦ 星芽 AI 创作岛 · 作品展厅</p>
          <h1>看看大家把想法<br />变成了什么</h1>
          <p>这里都是经过老师审核的真实作品。不用登录，点开就能玩小游戏、看 AI 绘画、播视频、翻课件。挑一个喜欢的，看看它是怎么被一句话创造出来的。</p>
        </div>
        {/* 三块统计卡是固定三列网格，加第四块会被挤到第二行，所以课件数量放进下方标题行。 */}
        <div className={styles.stats}>
          <div><strong>{works.length}</strong><span>件作品</span></div>
          <div><strong>{counts.webpage}</strong><span>个小游戏</span></div>
          <div><strong>{counts.image + counts.video}</strong><span>张图与视频</span></div>
        </div>
      </section>

      <section className={styles.toolbar}>
        <div className={styles.classRow} aria-label="按学科筛选"><span className={styles.classLabel}>学科</span><div className={styles.kindFilters}><button type="button" className={subject === "all" ? styles.selected : ""} onClick={() => setSubject("all")}>全部</button>{WORK_SUBJECTS.map((item) => <button key={item} type="button" className={subject === item ? styles.selected : ""} onClick={() => setSubject(item)}>{item}</button>)}</div></div>
        <div className={styles.classRow} aria-label="按用途筛选（可多选）"><span className={styles.classLabel}>用途</span><div className={styles.kindFilters}><button type="button" className={purposes.length === 0 ? styles.selected : ""} onClick={() => setPurposes([])}>全部</button>{WORK_PURPOSES.map((item) => <button key={item} type="button" className={purposes.includes(item) ? styles.selected : ""} onClick={() => setPurposes((prev) => prev.includes(item) ? prev.filter((p) => p !== item) : [...prev, item])}>{item}</button>)}</div></div>
        <div className={styles.kindFilters} style={{ marginBottom: 14 }}>
          {KINDS.map((option) => (
            <button type="button" key={option.id} className={kind === option.id ? styles.selected : ""} onClick={() => setKind(option.id)}>
              {option.icon} {option.label}
            </button>
          ))}
        </div>
        <label className={styles.searchBox}>
          <span aria-hidden="true">⌕</span>
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜一搜作品名字或创作想法" aria-label="搜索作品" />
        </label>
      </section>

      {state === "loading" && <div className={styles.statePanel}><h2>正在把作品搬上来…</h2><p>稍等一下，马上就能看到大家的创作。</p></div>}
      {state === "error" && <div className={styles.statePanel}><h2>作品展厅暂时没打开</h2><p>请刷新页面再试一次，或稍后再来。</p><div><button type="button" className={styles.primaryAction} onClick={() => window.location.reload()}>刷新一下</button></div></div>}
      {state === "ready" && (
        <section className={styles.gallerySection} aria-label="作品列表">
          <div className={styles.sectionHeading}>
            <div><span>OPEN GALLERY</span><h2>全部作品</h2></div>
            <p>共 {visible.length} 件{counts.document ? `（含 ${counts.document} 份课件）` : ""} · 点击卡片即可打开</p>
          </div>
          {visible.length === 0 ? (
            <div className={styles.statePanel}><h2>这里还没有这类作品</h2><p>换个分类，或清空搜索词再看看。</p></div>
          ) : (
            <div className={styles.galleryGrid}>
              {visible.map((work) => (
                <article className={styles.card} key={work.assetId}>
                  <a href={`/gallery/${work.assetId}`} className={styles.cardMain} aria-label={`打开作品：${work.title}`}>
                    <Cover work={work} />
                    <div className={styles.cardBody}>
                      <div className={styles.cardMeta}><span>{originLabel(work)}</span><span>{work.gradeMin}-{work.gradeMax} 年级</span></div>
                      <h3>{work.title}</h3>
                      <p>{workIntroText({ summary: work.summary, prompt: work.prompt, fallback: "这件作品还没有介绍，点开看看" })}</p>
                    </div>
                  </a>
                  <div className={styles.cardActions}><a href={`/gallery/${work.assetId}`} className={styles.viewLink}>打开作品 →</a></div>
                </article>
              ))}
            </div>
          )}
        </section>
      )}

      <section className={detail.cta}>
        <div><strong>看完想自己做一个？</strong><span>登录后用一句话，就能做出属于你的网页、图片和故事。</span></div>
        <a href="/login">开始创作 →</a>
      </section>
    </main>
  );
}
