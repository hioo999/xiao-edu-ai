"use client";

import { CSSProperties, useEffect, useState } from "react";

import { CreativeWork, currentSession, getStudentAccess, listShowcaseWorks, StudentAccess } from "../../src/api-client";
import { fetchGalleryWorks, galleryMediaUrl } from "../../src/gallery";
import { showcaseProjects } from "../../src/showcase-projects";
import { resolveWorkCover, videoFrameSrc } from "../../src/work-cover";
import { alignShowcaseRows, DEFAULT_COLUMNS, DEFAULT_ROWS, normalizeShowcaseGrid } from "./home-grid";
import { useWorkMediaUrl } from "./use-work-media-url";

const icons: Record<string, string> = { webpage: "⌘", image: "◉", music: "♫", video: "▶", document: "▤", text: "✦" };
// 海报兜底时按卡片序号轮换四套渐变，避免一整排同色。
const COVER_GRADIENTS = [
  "linear-gradient(145deg, #7e8df5, #55d7e8 55%, #fff0a8)",
  "linear-gradient(145deg, #7bd1a2, #b8f2d0 52%, #fff0a8)",
  "linear-gradient(145deg, #a98bf4, #ffb8d0 52%, #ffe18a)",
  "linear-gradient(145deg, #ffaf91, #ffd36e 52%, #8fbdff)",
];
// 匿名 / 兜底默认 3×2=6 件；登录态由 getStudentAccess 覆盖（保留后台配置能力）。
// 请求排序沿用既有 popular，避免改动首页作品集合。
const defaultSettings: Pick<StudentAccess, "showcaseColumns" | "showcaseRows" | "showcaseSort" | "showcaseKind"> = { showcaseColumns: DEFAULT_COLUMNS, showcaseRows: DEFAULT_ROWS, showcaseSort: "featured", showcaseKind: "all" };

interface HomeWork {
  assetId: string;
  kind: string;
  title: string;
  prompt: string;
  summary?: string;
  coverUrl?: string;
  coverMediaUrl?: string;
  previewUrl?: string;
  coverSource?: string;
  featured?: boolean;
  likeCount?: number;
  favoriteCount?: number;
}

/**
 * 占位海报的背景色。
 *
 * 判断依据必须是「有没有真图」，不能只看 layer：layer 还有 cover/image-preview
 * 等层级，一旦某层算出来却不给 source，封面就会既没图也没底色——白底上压一个
 * 白色 48px 图标，等于一张空白卡（实测 1:1 对比度）。
 */
function coverBackground(work: HomeWork, index: number): string | undefined {
  return resolveWorkCover(work).source ? undefined : COVER_GRADIENTS[index % COVER_GRADIENTS.length];
}

function ShowcaseCover({ work, guest }: { work: HomeWork; guest: boolean }) {
  const cover = resolveWorkCover(work);
  // Guest media comes from the anonymous gallery endpoint and needs its /api
  // prefix; the protected-media hook would otherwise try to attach a token.
  const protectedSource = useWorkMediaUrl(guest ? "" : cover.source);
  const source = guest ? galleryMediaUrl(cover.source) : protectedSource;
  if (cover.layer === "video-frame" && source) {
    // 视频作品用首帧当封面：preload=metadata + #t=0.5 才不会黑屏。
    return <video src={videoFrameSrc(source)} preload="metadata" muted playsInline style={{ display: "block", width: "100%", height: "100%", objectFit: "cover" }} />;
  }
  if (source) return <img src={source} alt={`${work.title}封面`} />;
  return <><span>{work.kind}</span><b>{icons[work.kind] ?? "✦"}</b></>;
}

export function StudentShowcase() {
  const [works, setWorks] = useState<HomeWork[]>([]);
  const [guest, setGuest] = useState(false);
  const [settings, setSettings] = useState(defaultSettings);
  const [loaded, setLoaded] = useState(false);

  // settings 里存的是净化后的列数 / 行数，渲染期再派生唯一一份网格，
  // 让 CSS 变量、请求参数与 .slice() 三处同源（避免只净化数量、没净化列数）。
  const grid = normalizeShowcaseGrid(settings.showcaseColumns, settings.showcaseRows);

  useEffect(() => {
    const session = currentSession();
    if (!session) {
      // An open-day visitor should see real, teacher-approved works straight
      // from the homepage — not the hard-coded inspiration cards.
      const guestGrid = normalizeShowcaseGrid(defaultSettings.showcaseColumns, defaultSettings.showcaseRows);
      setGuest(true);
      void fetchGalleryWorks()
        .then((items) => setWorks(alignShowcaseRows(items.slice(0, guestGrid.limit), guestGrid.columns)))
        .catch(() => setWorks([]))
        .finally(() => setLoaded(true));
      return;
    }
    void getStudentAccess(session.accessToken)
      .then(async (access) => {
        const nextGrid = normalizeShowcaseGrid(access.showcaseColumns, access.showcaseRows);
        // 存净化后的 columns/rows，渲染期 gridStyle 才能与本次请求同源。
        setSettings({
          showcaseColumns: nextGrid.columns,
          showcaseRows: nextGrid.rows,
          showcaseSort: access.showcaseSort || defaultSettings.showcaseSort,
          showcaseKind: access.showcaseKind || defaultSettings.showcaseKind,
        });
        const kind = access.showcaseKind || defaultSettings.showcaseKind;
        const worksRequest: Promise<CreativeWork[]> = listShowcaseWorks(session.accessToken, kind, nextGrid.limit, "popular");
        const timeout = new Promise<CreativeWork[]>((resolve) => window.setTimeout(() => resolve([]), 2000));
        const fetched = await Promise.race([worksRequest, timeout]);
        setWorks(alignShowcaseRows(fetched.slice(0, nextGrid.limit), nextGrid.columns));
      })
      .catch(() => setWorks([]))
      .finally(() => setLoaded(true));
  }, []);

  const gridStyle = { "--showcase-columns": grid.columns } as CSSProperties;
  const showExamples = loaded && works.length === 0;
  const heading = works.length ? "小小创造家作品展" : "创作灵感展";
  const subheading = works.length ? "看看大家把想法变成了什么" : "从一个好点子开始创作";
  const moreHref = guest ? "/gallery" : "/showcase";
  const moreLabel = guest ? "进入作品展厅 →" : "进入作品展示墙 →";
  const workHref = (assetId: string) => guest ? `/gallery/${assetId}` : `/works/${assetId}`;

  return <section className="student-showcase" aria-labelledby="showcase-title">
    <div className="student-showcase__heading"><div><p>{heading}</p><h2 id="showcase-title">{subheading}</h2></div><a href={moreHref}>{moreLabel}</a></div>
    <div className="student-showcase__grid" style={gridStyle}>
      {works.map((work, index) => <a href={workHref(work.assetId)} onClick={() => { if (!guest) { try { window.sessionStorage.setItem("showcase-work-preview", JSON.stringify(work)); } catch {} } }} className={`showcase-card showcase-card--${index % 4}`} key={work.assetId}>
        <div className="showcase-card__cover" style={{ background: coverBackground(work, index) }}>
          <ShowcaseCover work={work} guest={guest} />
        </div>
        <div className="showcase-card__body"><div className="showcase-card__meta"><span>✦ 小小创作者</span>{work.featured && <em>精选</em>}</div><h3>{work.title}</h3><p>{work.summary || work.prompt || "一件等待你来发现的 AI 创作作品。"}</p><div className="showcase-card__heat"><span>♥ {work.likeCount ?? 0}</span><span>☆ {work.favoriteCount ?? 0}</span></div><small>{guest ? "点开就能玩 / 看 →" : "查看作品 →"}</small></div>
      </a>)}
      {showExamples && alignShowcaseRows(showcaseProjects.slice(0, grid.limit), grid.columns).map((project, index) => <a href={`/works/examples/${project.id}`} className={`showcase-card showcase-card--${index % 4}`} key={project.id}>
        <div className="showcase-card__cover" style={{ background: project.cover }}><span>{project.type}</span><b>{project.type === "网页" ? "⌘" : project.type === "图片" ? "◉" : project.type === "音乐" ? "♫" : "▶"}</b></div>
        <div className="showcase-card__body"><div className="showcase-card__meta"><span>✦ 创作灵感</span>{project.featured && <em>推荐</em>}</div><h3>{project.title}</h3><p>{project.description}</p><small>查看创作提示 →</small></div>
      </a>)}
    </div>
  </section>;
}
