/**
 * 作品封面统一的四级回退规则。
 *
 * 展厅 / 展示墙 / 首页三处卡片历史上各写了一套「只有图片作品才显示封面」的
 * 判断，结果是课件、视频、音乐、网页作品的自动封面生成了却永远不显示。
 * 这里把顺序收敛成一个纯函数，任何卡片都调用它，保证三处不一致的问题不再复发。
 *
 * 回退顺序（前者为空才看后者）：
 *   1. `coverMediaUrl || coverUrl` —— 任何 kind 都直接用，不再判断类型；
 *   2. `kind === "image"` 且有 `previewUrl` —— 用图片本体当封面；
 *   3. `kind === "video"` 且有 `previewUrl` —— 用视频首帧当封面；
 *   4. 渐变海报（由各页面按 assetId 分色，函数只负责告诉调用方「该画海报了」）。
 */

/** 封面最终落在哪一层。 */
export type WorkCoverLayer = "cover" | "image-preview" | "video-frame" | "poster";

/** 参与封面判定的作品字段，三个卡片类型都能满足这个形状。 */
export interface WorkCoverInput {
  kind: string;
  coverMediaUrl?: string | null;
  coverUrl?: string | null;
  previewUrl?: string | null;
}

export interface WorkCoverResolution {
  layer: WorkCoverLayer;
  /**
   * 交给媒体层解析的原始地址。
   * 展厅走 `galleryMediaUrl()`、登录态走 `useWorkMediaUrl()`，
   * 所以这里保持后端返回的原样，不提前拼 base 前缀。
   */
  source: string;
}

/** 回退顺序本身也是对外契约，测试与文档都引用它。 */
export const COVER_LAYER_ORDER: readonly WorkCoverLayer[] = [
  "cover",
  "image-preview",
  "video-frame",
  "poster",
];

function clean(value: string | null | undefined): string {
  return (value ?? "").trim();
}

/**
 * 按四级规则解析一件作品的封面来源。
 *
 * @param work 至少包含 kind 的作品信息。
 * @returns 命中的层级与原始媒体地址；`poster` 层返回空地址。
 */
export function resolveWorkCover(work: WorkCoverInput): WorkCoverResolution {
  const declared = clean(work.coverMediaUrl) || clean(work.coverUrl);
  if (declared) return { layer: "cover", source: declared };

  const preview = clean(work.previewUrl);
  if (preview && work.kind === "image") return { layer: "image-preview", source: preview };
  if (preview && work.kind === "video") return { layer: "video-frame", source: preview };

  return { layer: "poster", source: "" };
}

/**
 * 视频首帧地址。
 *
 * `preload="metadata"` 的 `<video>` 默认停在 0 秒，很多 mp4 的第 0 帧是黑的；
 * 加 `#t=0.5` 让浏览器直接取半秒处的画面当第一眼看到的图。
 */
export function videoFrameSrc(source: string): string {
  const trimmed = clean(source);
  if (!trimmed) return "";
  if (/#t=/.test(trimmed)) return trimmed;
  const hashIndex = trimmed.indexOf("#");
  return hashIndex >= 0 ? `${trimmed.slice(0, hashIndex)}#t=0.5` : `${trimmed}#t=0.5`;
}

/**
 * 占位封面的色相偏移量（度）。
 *
 * 同一种作品类型（课件、绘画……）共用一套渐变色，几十张卡片排在一起会糊成
 * 一整片色块，看不出这是「50 件作品」还是「1 件作品重排了 50 次」。这里用
 * 标题做确定性散列，在同一色系内做 ±26° 的微调：既有区分度，又不破坏按类型
 * 建立的色彩认知（课件永远是紫系，不会忽然变成绿系）。
 *
 * 只对没有真实封面的占位块生效——真图不能染色。
 */
export function workCoverHue(seed: string, spread = 26): number {
  let hash = 0;
  for (let index = 0; index < seed.length; index += 1) {
    hash = (hash * 31 + seed.charCodeAt(index)) % 100000;
  }
  const half = spread;
  return (hash % (half * 2 + 1)) - half;
}

/** 卡片一句介绍：优先老师/AI 写的简介，其次创作想法，最后给一句兜底。 */
export function workIntroText(work: {
  summary?: string | null;
  prompt?: string | null;
  fallback?: string;
}): string {
  return clean(work.summary) || clean(work.prompt) || work.fallback || "这件作品还没有介绍，点开看看";
}
