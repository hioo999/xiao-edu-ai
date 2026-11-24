/**
 * 作品类型的中文名，全站只留这一份。
 *
 * 详情页眉标、分享页页眉、以及「没有预览内容」的兜底占位都用它。
 * 以前这些地方各写一套，漏写的那处就把 `webpage`、`text` 这种 slug
 * 直接拼进了给人看的句子里。
 */
export const WORK_KIND_LABELS: Record<string, string> = {
  webpage: "网页",
  image: "绘画",
  music: "音乐",
  video: "视频",
  document: "课件",
  text: "文字",
  lesson: "课程",
  report: "报告",
};

/** 取中文类型名；未知类型统一叫「创意」，不把原始 slug 漏出去。 */
export function workKindLabel(kind: string): string {
  return WORK_KIND_LABELS[kind] ?? "创意";
}
