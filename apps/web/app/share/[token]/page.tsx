"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";

import { apiUrl, CreativeWork, getPublicShare, isFolderWork, publicWorkPreviewUrl } from "../../../src/api-client";

function sharedMediaUrl(url: string, token: string, assetId: string): string {
  if (url.startsWith("/shares/public/")) return apiUrl(url);
  // 整包作品（文件夹上传）：地址要补 API 基址，预览签名已在路径里。
  if (url.startsWith("/public-works/")) return publicWorkPreviewUrl(url);
  const match = url.match(/^\/works\/([^/]+)\/media\/(cover|preview)$/);
  if (match?.[1] === assetId) return apiUrl(`/shares/public/${encodeURIComponent(token)}/media/${match[2]}`);
  return url;
}

function SharedPreview({ work, token, content }: { work: CreativeWork; token: string; content: string }) {
  const inline = work.content || content;
  if (work.kind === "image" && (work.coverUrl || work.previewUrl)) return <img className="work-detail__media" src={sharedMediaUrl(work.coverUrl || work.previewUrl, token, work.assetId)} alt={`${work.title}作品预览`} />;
  if (work.kind === "video" && work.previewUrl) return <video className="work-detail__media" controls autoPlay muted playsInline src={sharedMediaUrl(work.previewUrl, token, work.assetId)}>你的浏览器暂不支持视频播放。</video>;
  if (work.kind === "music" && work.previewUrl) return <div className="work-detail__audio"><span>♫</span><audio controls src={sharedMediaUrl(work.previewUrl, token, work.assetId)}>你的浏览器暂不支持音频播放。</audio>{work.lyrics && <details open><summary>查看歌词</summary><pre className="work-detail__lyrics">{work.lyrics}</pre></details>}</div>;
  if (work.kind === "webpage" && work.previewUrl) return <iframe className="work-detail__iframe" title={`${work.title}在线预览`} sandbox="allow-forms allow-modals allow-popups allow-scripts" src={sharedMediaUrl(work.previewUrl, token, work.assetId)} />;
  if (work.kind === "webpage" && inline) return <iframe className="work-detail__iframe" title={`${work.title}预览`} sandbox="allow-scripts" srcDoc={inline} />;
  if (work.kind === "text" && inline) return <article className="work-detail__prompt" style={{ whiteSpace: "pre-wrap" }}>{inline}</article>;
  return <div className="work-detail__cover" style={{ background: "linear-gradient(145deg, #7e8df5, #55d7e8 55%, #fff0a8)" }}><span>{work.kind}</span><strong>{work.kind === "webpage" ? "⌘" : work.kind === "image" ? "◉" : work.kind === "music" ? "♫" : work.kind === "video" ? "▶" : "✦"}</strong><small>{work.kind === "webpage" ? "网页作品" : "作品预览"}</small></div>;
}

export default function SharedWorkPage() {
  const params = useParams<{ token: string }>();
  const [work, setWork] = useState<CreativeWork | null>(null);
  const [message, setMessage] = useState("正在打开分享作品…");
  const [content, setContent] = useState("");

  useEffect(() => { if (params.token) void getPublicShare(params.token).then((result) => { setWork(result.work); setMessage(""); }).catch((error) => setMessage(error instanceof Error ? error.message : "分享链接无法打开")); }, [params.token]);

  // 大件作品正文不内联在分享响应里，按需从公开端点取，避免 58 MB JSON 卡死页面。
  useEffect(() => {
    if (!work?.contentUrl || work.content) return;
    void fetch(apiUrl(work.contentUrl))
      .then((response) => response.ok ? response.text() : "")
      .then(setContent).catch(() => setContent(""));
  }, [work]);

  if (!work) return <main className="catalog-shell"><a href="/" className="workspace-back">← 创作大厅</a><h1>{message}</h1></main>;
  return <main className="catalog-shell"><a href="/" className="workspace-back">← 创作大厅</a><header className="catalog-header"><p className="student-home__eyebrow">SHARED CREATION</p><h1>{work.title}</h1><p>{work.kind} 作品 · 来自 星芽 AI 创作岛</p></header><section className="work-detail-page"><div className="work-detail-page__layout"><div className="work-detail__preview"><SharedPreview work={work} token={params.token} content={content} /></div><article className="work-detail__content"><div className="work-detail__eyebrow">已审核通过 · 学生作品</div>{work.content && work.kind !== "webpage" && work.kind !== "text" && <><h2>作品内容</h2><p style={{ whiteSpace: "pre-wrap" }}>{work.content}</p></>}<h2>创作说明</h2><p>{work.prompt || "每一个想法都值得被看见。"}</p><a className="teacher-primary-link" href="/">我也要开始创作</a></article></div></section></main>;
}
