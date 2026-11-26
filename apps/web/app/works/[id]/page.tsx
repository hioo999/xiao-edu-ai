"use client";
import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { apiUrl, commentOnWork, CreativeWork, createShare, currentSession, DocumentOutline, favoriteWork, fetchWorkMedia, isFolderWork, protectedMediaPath, publicWorkPreviewUrl, getWork, getWorkInteractions, getWorkOutline, likeWork, listWorkShares, resolveWorkMediaUrl, revokeShare, submitWork, withdrawWork, WorkComment, WorkShareLink, workDocumentUrl } from "../../../src/api-client";
import { videoFrameSrc } from "../../../src/work-cover";
import { workKindLabel } from "../../../src/work-kind";
import { FullscreenButton, useFullscreenPreview } from "../../components/fullscreen-preview";
import { WorkDocumentPreview } from "../../components/work-document-preview";
import { WorkPreviewFallback } from "../../components/work-preview-fallback";
import { WorkTextPreview } from "../../components/work-text-preview";
import { useWorkMediaUrl } from "../../components/use-work-media-url";
const workspaces: Record<string, string> = { webpage: "html", image: "image", music: "music", video: "video", text: "chat" };
// 详情页眉标里显示的中文类型名统一走 workKindLabel，别再直接拼 kind 原始值。
// Turns a link expiry into "剩余 2 天 3 小时" so families can tell live links apart.
function remainingValidity(expiresAt: string | null): string {
  if (!expiresAt) return "长期有效";
  const millis = new Date(expiresAt).getTime() - Date.now();
  if (!Number.isFinite(millis) || millis <= 0) return "已过期";
  const hours = Math.floor(millis / 3600000);
  const days = Math.floor(hours / 24);
  if (days > 0) return `剩余 ${days} 天 ${hours % 24} 小时`;
  const minutes = Math.max(1, Math.floor((millis % 3600000) / 60000));
  return hours > 0 ? `剩余 ${hours} 小时 ${minutes} 分` : `剩余 ${minutes} 分钟`;
}
/** 作品正文的取数状态。文字作品要能区分「还在取」「取失败」，不然会一直停在“正在打开”。 */
type BodyState = "idle" | "loading" | "done" | "error";

function WorkPreview({ work, body, bodyState }: { work: CreativeWork; body: string | null; bodyState: BodyState }) {
  const { containerRef, isFullscreen, supported, toggle } = useFullscreenPreview<HTMLDivElement>();
  const cover = work.kind === "image" ? work.coverUrl || work.previewUrl : "";
  const coverSource = useWorkMediaUrl(cover);
  const previewSource = useWorkMediaUrl(work.kind === "video" || work.kind === "music" ? work.previewUrl : "");
  // 课件：大纲走 JSON 接口，本体需要带 token 取回 blob 才能内嵌/下载。
  const [outline, setOutline] = useState<DocumentOutline | null>(null);
  const [outlineLoading, setOutlineLoading] = useState(false);
  const [outlineError, setOutlineError] = useState("");
  const [documentBlobUrl, setDocumentBlobUrl] = useState("");
  const isDocument = work.kind === "document";
  useEffect(() => {
    if (!isDocument) return;
    const session = currentSession();
    if (!session) return;
    let cancelled = false;
    let objectUrl = "";
    setOutlineLoading(true);
    setOutlineError("");
    setDocumentBlobUrl("");
    void getWorkOutline(session.accessToken, work.assetId)
      .then((data) => { if (!cancelled) { setOutline(data); setOutlineLoading(false); } })
      .catch(() => { if (!cancelled) { setOutline(null); setOutlineError("课件目录暂时读不出来，可以直接下载原件查看。"); setOutlineLoading(false); } });
    void fetch(workDocumentUrl(work.assetId), { headers: { Authorization: `Bearer ${session.accessToken}` } })
      .then((response) => { if (!response.ok) throw new Error("document"); return response.blob(); })
      .then((blob) => { if (cancelled) return; objectUrl = URL.createObjectURL(blob); setDocumentBlobUrl(objectUrl); })
      .catch(() => { if (!cancelled) setDocumentBlobUrl(""); });
    return () => { cancelled = true; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [isDocument, work.assetId]);
  // 细预览条留在全屏容器内部，进入全屏后「退出全屏」仍然可见可点。
  const playerBar = (status: string, label: string) => <div className="work-detail__player-bar"><span>{status}</span>{supported ? <FullscreenButton className="work-detail__fullscreen-button" label={label} isFullscreen={isFullscreen} onClick={toggle} /> : null}</div>;
  if (isDocument) return <WorkDocumentPreview outline={outline} loading={outlineLoading} error={outlineError} fileUrl={documentBlobUrl} title={work.title} />;
  if (work.kind === "image" && cover) return coverSource ? <div className="work-detail__player" ref={containerRef}><img className="work-detail__media" src={coverSource} alt={`${work.title}作品预览`} />{playerBar("AI 绘画作品", "全屏查看")}</div> : <p>正在加载作品图片…</p>;
  if (work.kind === "video" && work.previewUrl) return previewSource ? <div className="work-detail__player" ref={containerRef}><video className="work-detail__media" controls autoPlay muted playsInline src={videoFrameSrc(previewSource)}>你的浏览器暂不支持视频播放。</video>{playerBar("视频作品 · 点击播放", "全屏观看")}</div> : <p>正在加载作品视频…</p>;
  if (work.kind === "music" && work.previewUrl) return <div className="work-detail__audio"><span>♫</span>{previewSource ? <audio controls src={previewSource}>你的浏览器暂不支持音频播放。</audio> : <p>正在加载作品音乐…</p>}{work.lyrics ? <details open><summary>查看歌词</summary><pre className="work-detail__lyrics">{work.lyrics}</pre></details> : <small>这首歌暂未返回歌词。</small>}</div>;
  if (work.kind === "webpage" && work.previewUrl) {
    // 文件夹上传的作品托管在 API 的 /public-works/ 下：地址要补基址。
    // 预览签名已在后端出载荷时放进路径里（子资源才跟得上），前端不再拼查询串。
    const folder = isFolderWork(work.previewUrl);
    const src = folder ? publicWorkPreviewUrl(work.previewUrl) : work.previewUrl;
    return <div className="work-detail__player" ref={containerRef}><iframe className="work-detail__iframe" title={`${work.title}在线预览`} allow="fullscreen" sandbox={folder ? "allow-forms allow-modals allow-popups allow-scripts" : "allow-forms allow-modals allow-popups allow-scripts allow-same-origin"} src={src} />{playerBar("作品正在运行中 · 可以直接操作", "全屏玩")}</div>;
  }
  if (work.kind === "webpage" && body) return <div className="work-detail__player" ref={containerRef}><iframe className="work-detail__iframe" title={`${work.title}预览`} allow="fullscreen" sandbox="allow-scripts" srcDoc={body} />{playerBar("作品正在运行中 · 可以直接操作", "全屏玩")}</div>;
  // 文字作品：有正文就上稿纸；没有正文（contentAvailable 为假）交给下面的兜底。
  // 过去这里没有 text 分支，一路掉到最后那张渐变块，把英文 kind 印给了孩子。
  if (work.kind === "text") {
    if (!body && !work.contentAvailable) return <WorkPreviewFallback kind="text" />;
    return <WorkTextPreview text={body || ""} loading={bodyState === "loading"} error={bodyState === "error" ? "这篇作品的正文没能取回来，稍后刷新页面再试一次。" : ""} />;
  }
  return <WorkPreviewFallback kind={work.kind} />;
}
export default function WorkDetailPage() {
  const params = useParams<{ id: string }>();
  const [work, setWork] = useState<CreativeWork | null>(null);
  const [body, setBody] = useState<string | null>(null);
  const [bodyState, setBodyState] = useState<BodyState>("idle");
  const [message, setMessage] = useState("");
  const [comments, setComments] = useState<WorkComment[]>([]);
  const [likeCount, setLikeCount] = useState(0);
  const [interactionsUnavailable, setInteractionsUnavailable] = useState(false);
  const [liked, setLiked] = useState(false);
  const [favoriteCount, setFavoriteCount] = useState(0);
  const [favorited, setFavorited] = useState(false);
  const [commentBody, setCommentBody] = useState("");
  const [busy, setBusy] = useState(false);
  const [shareLinks, setShareLinks] = useState<WorkShareLink[]>([]);
  const [sharePanelVisible, setSharePanelVisible] = useState(false);
  const [revokingToken, setRevokingToken] = useState("");

  useEffect(() => {
    const session = currentSession();
    let hasCachedWork = false;
    try {
      const cached = window.sessionStorage.getItem("showcase-work-preview");
      if (cached) {
        const preview = JSON.parse(cached) as CreativeWork;
        if (preview.assetId === params.id) { setWork(preview); hasCachedWork = true; }
      }
    } catch {}
    if (session && params.id && !hasCachedWork) {
      void getWork(session.accessToken, params.id).then(setWork).catch(() => setMessage("无法读取作品详情。"));
    }
    if (session && params.id) {
      // Interaction data is secondary; never block the first screen on it.
      void getWorkInteractions(session.accessToken, params.id).then((data) => { setComments(data.comments); setLikeCount(data.likeCount); setLiked(data.liked); setFavoriteCount(data.favoriteCount); setFavorited(data.favorited); setInteractionsUnavailable(false); }).catch(() => setInteractionsUnavailable(true));
    }
  }, [params.id]);

  useEffect(() => {
    const session = currentSession();
    if (!session || !params.id || !work) return;
    // 需要正文的两种：网页作品（srcDoc 跑脚本）与文字作品（稿纸排版）。
    // 文字作品过去被这里排除在外，正文永远取不回来，详情页只剩一块占位。
    const needsBody = work.kind === "webpage" || work.kind === "text";
    if (!needsBody) return;
    // Imported and deployed webpages already have a runnable preview URL.
    // Avoid downloading the full project again; large games can otherwise make
    // the detail page appear stuck while the iframe is already able to load.
    if (work.kind === "webpage" && work.previewUrl) return;
    // 正文已内联在详情 JSON 里（小件），不必再走端点。
    if (work.content) { setBodyState("done"); return; }
    if (!work.contentAvailable) { setBodyState("idle"); return; }
    let cancelled = false;
    setBodyState("loading");
    // 大件正文不再内联进详情 JSON：优先走按需正文端点，取不到再回退到制品下载。
    const endpoint = work.contentUrl ? apiUrl(work.contentUrl) : apiUrl(`/works/${params.id}/download`);
    void fetch(endpoint, { headers: { Authorization: `Bearer ${session.accessToken}` } })
      .then((response) => response.ok ? response.text() : null)
      .then((text) => { if (cancelled) return; setBody(text); setBodyState(text ? "done" : "error"); })
      .catch(() => { if (!cancelled) { setBody(null); setBodyState("error"); } });
    return () => { cancelled = true; };
  }, [work, params.id]);

  useEffect(() => {
    const session = currentSession();
    // Only authors and the staff who manage them may list links; everyone else
    // gets 403, so the panel simply stays hidden instead of showing an error.
    if (!session || !work) return;
    void listWorkShares(session.accessToken, work.assetId)
      .then((items) => { setShareLinks(items); setSharePanelVisible(true); })
      .catch(() => { setShareLinks([]); setSharePanelVisible(false); });
  }, [work]);

  async function share() { const session = currentSession(); if (!session || !work) return; try { const result = await createShare(session.accessToken, work.assetId); const shareUrl = `${window.location.origin}/share/${result.token}`; await navigator.clipboard?.writeText(shareUrl); setMessage(`分享链接已复制，有效至 ${new Date(result.expiresAt).toLocaleString()}。`); void listWorkShares(session.accessToken, work.assetId).then((items) => { setShareLinks(items); setSharePanelVisible(true); }).catch(() => {}); } catch (error) { setMessage(error instanceof Error ? error.message : "作品暂不能分享，请先等待老师审核通过。"); } }
  async function revokeLink(token: string) {
    const session = currentSession();
    if (!session) return;
    if (!window.confirm("撤销后这个分享链接立刻失效，其他人将无法继续访问，确定撤销吗？")) return;
    setRevokingToken(token);
    try {
      await revokeShare(session.accessToken, token);
      setShareLinks((items) => items.filter((item) => item.token !== token));
      setMessage("链接已失效，立刻生效。");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "撤销分享链接失败。");
    } finally {
      setRevokingToken("");
    }
  }
  async function toggleLike() { const session = currentSession(); if (!session || !work) return; try { const data = await likeWork(session.accessToken, work.assetId, !liked); setLiked(data.liked); setLikeCount(data.likeCount); } catch (error) { setMessage(error instanceof Error ? error.message : "点赞失败。"); } }
  async function toggleFavorite() { const session = currentSession(); if (!session || !work) return; try { const data = await favoriteWork(session.accessToken, work.assetId, !favorited); setFavorited(data.favorited); setFavoriteCount(data.favoriteCount); } catch (error) { setMessage(error instanceof Error ? error.message : "收藏失败。"); } }
  // 三态分离（R63）：作者或管理者可提交草稿进入审核、或在待审时撤回。
  async function submitForReview() { const session = currentSession(); if (!session || !work) return; setBusy(true); try { const updated = await submitWork(session.accessToken, work.assetId); setWork(updated); setMessage("已提交，等待老师审核。"); } catch (error) { setMessage(error instanceof Error ? error.message : "提交失败。"); } finally { setBusy(false); } }
  async function withdrawFromReview() { const session = currentSession(); if (!session || !work) return; setBusy(true); try { const updated = await withdrawWork(session.accessToken, work.assetId); setWork(updated); setMessage("已撤回，回到草稿状态。"); } catch (error) { setMessage(error instanceof Error ? error.message : "撤回失败。"); } finally { setBusy(false); } }
  async function submitComment() { const session = currentSession(); if (!session || !work || !commentBody.trim()) return; setBusy(true); try { const comment = await commentOnWork(session.accessToken, work.assetId, commentBody); setComments((items) => [...items, comment]); setCommentBody(""); } catch (error) { setMessage(error instanceof Error ? error.message : "点评发送失败。"); } finally { setBusy(false); } }
  async function downloadPreview() {
    const session = currentSession();
    if (!session || !work?.previewUrl) return;
    try {
      const response = await fetchWorkMedia(work.previewUrl, session.accessToken);
      if (!response.ok) throw new Error("无法下载作品媒体文件。 ");
      const blob = await response.blob();
      const blobUrl = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = blobUrl;
      const extension = ({ "image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "video/mp4": ".mp4", "video/webm": ".webm", "audio/mpeg": ".mp3", "audio/wav": ".wav", "audio/x-m4a": ".m4a" } as Record<string, string>)[blob.type] ?? "";
      link.download = `${work.title}${extension}`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(blobUrl), 1000);
    } catch { setMessage("无法下载作品媒体文件，请稍后重试。 "); }
  }
  if (!work) return <main className="catalog-shell"><a href="/projects" className="workspace-back">← 我的作品</a><h1>{message || "正在读取作品..."}</h1></main>;
  const workspace = workspaces[work.kind] ?? "chat";
  const session = currentSession();
  const isOwner = session?.userId === work.ownerUserId;
  const isManager = ["teacher", "organization_admin", "platform_admin"].includes(session?.role ?? "");
  const canSubmitControl = isOwner || isManager;
  const canComment = isManager;
  const createRoute = `/workspace/${workspace}?prompt=${encodeURIComponent(work.prompt || `参考《${work.title}》的灵感，帮我做一个适合小学生的新作品`)}`;
  const steps = work.processSteps.length ? work.processSteps : [`选定主题：${work.title}`, "把自己的想法告诉 AI，并补充画面、角色或故事细节。", "预览作品，修改成自己最喜欢的样子。"];
  return <main className="work-detail-page"><a href="/showcase" className="work-detail-page__back">← 作品展示墙</a><div className="work-detail-page__layout"><section className="work-detail__preview"><WorkPreview work={work} body={work.content || body} bodyState={bodyState} /><div className="work-detail__preview-bar"><span>{work.workState === "draft" ? "草稿 · 尚未提交" : work.reviewState === "approved" ? "审核已通过" : work.reviewState === "rejected" ? "已退回 · 待修改" : "已提交 · 等待审核"}</span>{canSubmitControl && work.workState === "draft" && <button type="button" disabled={busy} onClick={() => void submitForReview()}>提交审核</button>}{canSubmitControl && work.workState === "submitted" && work.reviewState === "pending" && <button type="button" disabled={busy} onClick={() => void withdrawFromReview()}>撤回提交</button>}<button type="button" onClick={() => void toggleLike()}>{liked ? "❤ 已点赞" : "♡ 点赞"} {likeCount}</button><button type="button" onClick={() => void toggleFavorite()}>{favorited ? "★ 已收藏" : "☆ 收藏"} {favoriteCount}</button><button type="button" onClick={() => void share()}>分享作品</button>{work.previewUrl && (protectedMediaPath(work.previewUrl) !== null ? <button type="button" onClick={() => void downloadPreview()}>下载作品</button> : <a href={resolveWorkMediaUrl(work.previewUrl)} download>下载作品</a>)}</div>{sharePanelVisible && <div className="work-share-panel"><h2>已分享链接</h2>{shareLinks.length === 0 ? <p className="work-share-panel__empty">还没有分享链接。点「分享作品」生成一个，随时可以在这里撤销。</p> : <ul className="work-share-panel__list">{shareLinks.map((link) => <li key={link.token} className="work-share-panel__item"><code>{link.token.slice(0, 8)}…</code><span>{remainingValidity(link.expiresAt)}</span><button type="button" disabled={revokingToken === link.token} onClick={() => void revokeLink(link.token)}>{revokingToken === link.token ? "撤销中…" : "撤销"}</button></li>)}</ul>}</div>}</section><article className="work-detail__content"><div className="work-detail__eyebrow">{workKindLabel(work.kind)}作品 · 小小创造家</div><h1>{work.title}</h1><p className="work-detail__student">✦ 小小创作者 · 适合 {work.gradeMin}-{work.gradeMax} 年级</p>{/* 正文只给「有独立正文」的类型：网页的 content 是整页 HTML、文字作品的 content 是正文本身，
                两者都已经在上面那块预览里渲染过。原样塞进简介段落会把 HTML 源码印在页面上。 */}
            {work.content && work.kind !== "webpage" && work.kind !== "text" && <p className="work-detail__description">{work.content}</p>}
          {/* 简介为空时整块不渲染：宁可少一块，也不要出现空的「作品简介」标题，更不能用「教师上传作品」凑数。 */}
          {work.summary && <section><h2>作品简介</h2><div className="work-detail__summary">{work.summary}</div></section>}
          <section><h2>我是怎样做出来的？</h2><ol className="work-detail__steps">{steps.map((step, index) => <li key={`${index}-${step}`}>{step}</li>)}</ol></section>
          {/* 一句话创作想法降级成灰色引文，不再冒充作品简介。 */}
          {work.prompt && <section><h2>创作想法</h2><div className="work-detail__prompt work-detail__quote">{work.prompt}</div></section>}<section><h2>老师点评</h2><div className="work-comment-list">{comments.length === 0 ? <p className="work-comment-empty">{interactionsUnavailable ? "互动数据暂时读不到，刷新页面可以重试。" : "老师点评会出现在这里；喜欢这件作品可以点一颗小心心。"}</p> : comments.map((comment) => <div className="work-comment" key={comment.commentId}><span className="work-comment__teacher">老师点评 · {new Date(comment.createdAt).toLocaleString()}</span><p>{comment.body}</p></div>)}</div>{canComment && <div className="work-comment-form"><input value={commentBody} onChange={(event) => setCommentBody(event.target.value)} placeholder="写下给学生的鼓励与建议…" maxLength={2000} /><button type="button" disabled={busy} onClick={() => void submitComment()}>{busy ? "发送中…" : "发布点评"}</button></div>}</section>{message && <div className="settings-note">{message}</div>}<div className="work-detail__actions"><a href={createRoute}>用这个灵感创作</a><a href="/">继续逛逛</a></div></article></div></main>;
}
