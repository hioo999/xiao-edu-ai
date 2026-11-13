"""封面图后处理：任意图片 → 800×600（4:3）居中裁切 → WebP。

为什么统一转 WebP：展厅首屏会并排铺 20 多张封面，老师手传的 png 动辄 2 MB，
一张一 MB 的列表在教室网络里滚动会卡成幻灯片。WebP 质量阶梯压到 ≤150 KB
之后，首屏总下载量从数十兆降到两三兆。

不可解码的输入一律返回 ``None``：封面后处理失败只能降级，不能阻断业务。
"""

from __future__ import annotations

from io import BytesIO
import logging

_LOGGER = logging.getLogger(__name__)

#: 展厅卡片的固定比例 4:3。
COVER_SIZE = (800, 600)
#: 质量阶梯：先用最高档，超过体积上限再逐级降。
QUALITY_LADDER = (82, 70, 60)
#: 单张封面体积上限。
MAX_COVER_BYTES = 150 * 1024
#: 输入图片的像素上限，防止 30000×30000 的图把 worker 内存打满。
MAX_INPUT_PIXELS = 60_000_000


def to_cover_webp(raw: bytes) -> bytes | None:
    """把任意可解码图片转成 4:3 的 WebP 封面，失败返回 ``None``。"""
    if not raw:
        return None
    try:
        from PIL import Image
    except ImportError:  # pragma: no cover - Pillow 是声明依赖
        _LOGGER.warning("Pillow 不可用，跳过封面后处理")
        return None
    try:
        with Image.open(BytesIO(raw)) as image:
            source = image.convert("RGB")
    except Exception:  # Pillow 对坏图会抛各种异常，统一降级
        return None
    try:
        width, height = source.size
        if width <= 0 or height <= 0 or width * height > MAX_INPUT_PIXELS:
            return None
        covered = _center_crop_4_3(source)
        for quality in QUALITY_LADDER:
            buffer = BytesIO()
            covered.save(buffer, format="WEBP", quality=quality, method=4)
            payload = buffer.getvalue()
            if payload and len(payload) <= MAX_COVER_BYTES:
                return payload
        # 三档都超限：用最低档的产物，体积略超也好过没有封面。
        buffer = BytesIO()
        covered.save(buffer, format="WEBP", quality=QUALITY_LADDER[-1], method=6)
        return buffer.getvalue() or None
    except Exception:  # pragma: no cover - 编码器异常
        return None
    finally:
        source.close()


def _center_crop_4_3(image):
    """居中裁切到 4:3，再缩放到 :data:`COVER_SIZE`。"""
    from PIL import Image

    width, height = image.size
    target_ratio = COVER_SIZE[0] / COVER_SIZE[1]
    current_ratio = width / height
    if current_ratio > target_ratio:
        # 太宽：左右各裁掉一部分
        new_width = max(1, int(round(height * target_ratio)))
        left = (width - new_width) // 2
        box = (left, 0, left + new_width, height)
    elif current_ratio < target_ratio:
        # 太高：上下各裁掉一部分
        new_height = max(1, int(round(width / target_ratio)))
        top = (height - new_height) // 2
        box = (0, top, width, top + new_height)
    else:
        box = (0, 0, width, height)
    cropped = image.crop(box)
    return cropped.resize(COVER_SIZE, Image.LANCZOS)
