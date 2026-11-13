"""从 docx / pptx 里抽一张最大的内嵌图片当封面。

只读 ``ppt/media/<name>`` 与 ``word/media/<name>`` 两个白名单目录，路径必须
恰好三段，且第三段不能是 ``.`` / ``..`` 或夹带分隔符——``archive.read()`` 本身
不会写盘，但把攻击面收窄到「一个目录下的一个文件名」之后，路径穿越连构造的
机会都没有。

全程 ``BytesIO``，**绝不落盘解压**：解压到临时目录是 zip 炸弹最爱的入口。
"""

from __future__ import annotations

from io import BytesIO
import logging
from typing import Any
import zipfile

_LOGGER = logging.getLogger(__name__)

#: 允许作为封面的图片格式。
SUPPORTED_IMAGE_FORMATS = frozenset({"PNG", "JPEG", "WEBP", "GIF", "BMP"})

#: 白名单目录前缀 → 允许的相对路径段数固定为 3（``ppt/media/image1.png``）。
_ALLOWED_PREFIXES = ("ppt/media", "word/media")

#: 单图 / 累计 / 条目数上限。
MAX_SINGLE_IMAGE_BYTES = 8 * 1024 * 1024
MAX_TOTAL_IMAGE_BYTES = 20 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 300

#: 小于这个尺寸的图基本上是图标 / logo，当封面会糊成一片。
MIN_COVER_WIDTH = 320
MIN_COVER_HEIGHT = 240


def extract_cover_image(content: bytes, extension: str) -> bytes | None:
    """返回归档里像素面积最大的可用图片的原始字节，没有则 ``None``。

    任何异常都收敛成 ``None``：抽不到封面只意味着这件作品要退到 AI 生图或
    前端渐变海报，不该让上传失败。
    """
    if (extension or "").lower() not in {"docx", "pptx"}:
        return None
    best: tuple[int, int, bytes] | None = None
    total_bytes = 0
    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ARCHIVE_ENTRIES:
                entries = entries[:MAX_ARCHIVE_ENTRIES]
            for entry in entries:
                name = entry.filename
                if not _is_whitelisted_media_path(name):
                    continue
                if entry.file_size <= 0 or entry.file_size > MAX_SINGLE_IMAGE_BYTES:
                    continue
                if total_bytes + entry.file_size > MAX_TOTAL_IMAGE_BYTES:
                    break
                try:
                    raw = archive.read(name)
                except (KeyError, OSError, RuntimeError, zipfile.BadZipFile):
                    continue
                total_bytes += len(raw)
                probe = _probe_image(raw)
                if probe is None:
                    continue
                width, height = probe
                if width < MIN_COVER_WIDTH or height < MIN_COVER_HEIGHT:
                    continue
                area = width * height
                if best is None or area > best[0]:
                    best = (area, width, raw)
    except (zipfile.BadZipFile, OSError, ValueError):
        return None
    return best[2] if best else None


def _is_whitelisted_media_path(name: str) -> bool:
    """``ppt/media/image1.png`` 是唯一合法的形状。"""
    normalised = name.replace("\\", "/")
    parts = normalised.split("/")
    if len(parts) != 3:
        return False
    prefix = f"{parts[0]}/{parts[1]}"
    if prefix not in _ALLOWED_PREFIXES:
        return False
    leaf = parts[2]
    if not leaf or leaf in {".", ".."} or ".." in leaf:
        return False
    if "/" in leaf or "\\" in leaf:
        return False
    return True


def _probe_image(raw: bytes) -> tuple[int, int] | None:
    """用 Pillow 校验并读出像素尺寸，格式不在白名单则 ``None``。"""
    try:
        from PIL import Image, UnidentifiedImageError
    except ImportError:  # pragma: no cover - Pillow 是声明依赖，缺失时安静降级
        _LOGGER.warning("Pillow 不可用，跳过内嵌图片抽取")
        return None
    try:
        with Image.open(BytesIO(raw)) as image:
            image_format = (image.format or "").upper()
            if image_format not in SUPPORTED_IMAGE_FORMATS:
                return None
            size: Any = image.size
            width, height = int(size[0]), int(size[1])
            # verify() 之后对象即失效，所以先拿尺寸再 verify，避免二次 open。
            image.verify()
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
        return None
    if width <= 0 or height <= 0:
        return None
    return width, height
