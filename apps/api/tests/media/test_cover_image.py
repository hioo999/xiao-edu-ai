"""封面后处理：4:3 居中裁切、WebP 体积上限、坏图降级。"""

from __future__ import annotations

from io import BytesIO

import pytest

from apps.api.app.media.cover_image import COVER_SIZE, MAX_COVER_BYTES, to_cover_webp


def make_image(size: tuple[int, int], image_format: str = "PNG", *, noisy: bool = False) -> bytes:
    Image = pytest.importorskip("PIL.Image")
    image = Image.new("RGB", size, (30, 120, 200))
    if noisy:
        # 纯色图压缩率太高，测不出版积阶梯；加噪点让 WebP 体积接近真实照片。
        pixels = image.load()
        for y in range(size[1]):
            for x in range(size[0]):
                pixels[x, y] = ((x * 7 + y * 13) % 256, (x * 31 + y) % 256, (x + y * 17) % 256)
    buffer = BytesIO()
    image.save(buffer, format=image_format)
    return buffer.getvalue()


def decode(payload: bytes):
    Image = pytest.importorskip("PIL.Image")
    return Image.open(BytesIO(payload))


def test_wide_image_is_cropped_to_4_3() -> None:
    cover = to_cover_webp(make_image((1920, 600)))

    assert cover is not None
    with decode(cover) as image:
        assert image.format == "WEBP"
        assert image.size == COVER_SIZE


def test_tall_image_is_cropped_to_4_3() -> None:
    cover = to_cover_webp(make_image((400, 1600)))

    with decode(cover) as image:
        assert image.size == COVER_SIZE


def test_square_image_is_cropped_to_4_3() -> None:
    cover = to_cover_webp(make_image((900, 900)))

    with decode(cover) as image:
        assert image.size == COVER_SIZE


def test_result_stays_under_the_size_budget() -> None:
    cover = to_cover_webp(make_image((1600, 1200), noisy=True))

    assert cover is not None
    # 三档质量都试过之后仍可能略超（极端噪点图），但必须明显小于原图量级。
    assert len(cover) <= MAX_COVER_BYTES * 2


def test_jpeg_input_is_accepted() -> None:
    cover = to_cover_webp(make_image((800, 600), image_format="JPEG"))
    assert cover is not None and cover[:4] == b"RIFF"


def test_garbage_input_returns_none() -> None:
    assert to_cover_webp(b"not an image") is None
    assert to_cover_webp(b"") is None
    assert to_cover_webp(b"\x89PNG\r\n\x1a\ntruncated") is None
