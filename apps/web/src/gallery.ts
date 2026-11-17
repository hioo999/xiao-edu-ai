import { apiUrl } from "./api-client.ts";

/** One work as returned by the anonymous, read-only gallery endpoints. */
export interface GalleryWork {
  assetId: string;
  kind: string;
  title: string;
  prompt: string;
  /** 老师/AI 写的一句话简介；为空时卡片回退到 prompt。 */
  summary: string;
  /** 封面来源（none/manual/ai/origin/doc_embed/video_frame），只用于展示徽标。 */
  coverSource: string;
  gradeMin: number;
  gradeMax: number;
  featured: boolean;
  origin: string;
  /** 学科/用途分类（受控枚举，可能为空串）。 */
  subject?: string;
  purpose?: string;
  previewUrl: string;
  coverUrl: string;
  playUrl: string;
  /** 课件本体地址（仅 kind=document 有值）。 */
  documentUrl?: string;
  /** 课件大纲地址（仅 kind=document 有值）。 */
  outlineUrl?: string;
  lyrics: string;
  durationSeconds: number | null;
}

/**
 * Gallery-owned media paths live under /api, while imported games, sample
 * videos and absolute URLs are already reachable by an anonymous browser.
 */
export function galleryMediaUrl(url: string): string {
  if (!url) return "";
  return url.startsWith("/gallery/") ? apiUrl(url) : url;
}

export async function fetchGalleryWorks(signal?: AbortSignal): Promise<GalleryWork[]> {
  const response = await fetch(apiUrl("/gallery/works"), { cache: "no-store", signal });
  if (!response.ok) throw new Error("gallery unavailable");
  const data = (await response.json()) as { works?: GalleryWork[] };
  return data.works ?? [];
}
