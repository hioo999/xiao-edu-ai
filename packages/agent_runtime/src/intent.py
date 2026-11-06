from __future__ import annotations

from .capabilities import Capability


_KEYWORDS: tuple[tuple[Capability, tuple[str, ...]], ...] = (
    (Capability.HTML, ("网页", "网站", "小游戏", "游戏", "闯关", "点击", "得分", "计时")),
    (Capability.IMAGE, ("图片", "画一张", "绘画", "插画", "海报", "头像")),
    (Capability.VIDEO, ("视频", "短片", "动画", "镜头", "分镜")),
    (Capability.MUSIC, ("音乐", "歌曲", "歌词", "旋律", "配乐")),
)


def infer_capability(text: str, default: Capability = Capability.TEXT) -> Capability:
    """Infer the first matching creative capability using explainable keywords."""

    normalized = text.strip().lower()
    for capability, keywords in _KEYWORDS:
        if any(keyword in normalized for keyword in keywords):
            return capability
    return default
