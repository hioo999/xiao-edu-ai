import { apiUrl } from "./api-client.ts";

/** One work as returned by the anonymous, read-only gallery endpoints. */
export interface GalleryWork {
  assetId: string;
  kind: string;
  title: string;
  prompt: string;
  gradeMin: number;
  gradeMax: number;
  featured: boolean;
  origin: string;
  previewUrl: string;
  coverUrl: string;
  playUrl: string;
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
