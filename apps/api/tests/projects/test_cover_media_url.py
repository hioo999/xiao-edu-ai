"""作品封面地址只在「确实读得到图」时才给。

背景：``asset_payload`` 原来无条件返回 ``coverMediaUrl``，前端
``resolveWorkCover()`` 的第一级 ``coverMediaUrl || coverUrl`` 就会永远命中，
导致二三四级回退（图片本体当封面 / 视频首帧 / 网页预览与渐变海报）全部作废。
没有封面的作品于是长期显示灰底占位块，而它本来有一张图可以当封面。
"""

from __future__ import annotations

from apps.api.app.projects.asset_routes import _cover_media_url
from apps.api.app.projects.catalog import CreativeAsset


def _asset(cover_url: str, asset_id: str = "asset-abc") -> CreativeAsset:
    return CreativeAsset(
        asset_id, "proj-1", "org-1", "user-1", "image", "一件作品", "", "",
        cover_url=cover_url,
    )


def test_no_cover_yields_empty_address() -> None:
    """没有封面就不给地址，让前端往下走。"""
    assert _cover_media_url(_asset("")) == ""
    assert _cover_media_url(_asset("   ")) == ""


def test_auto_generated_cover_maps_to_media_endpoint() -> None:
    """自动生成的封面存在 /generated-assets/，媒体端点会回退读到。"""
    assert _cover_media_url(_asset("/generated-assets/cover-1a2b.webp")) == "/works/asset-abc/media/cover"
    # 库里也可能存成带 API 前缀或绝对地址的形态，判定只看路径片段。
    assert _cover_media_url(_asset("/api/generated-assets/cover-1a2b.webp")) == "/works/asset-abc/media/cover"
    assert _cover_media_url(_asset("http://127.0.0.1:8000/generated-assets/cover-1a2b.webp")) == "/works/asset-abc/media/cover"


def test_uploaded_cover_keeps_its_own_path() -> None:
    """老师上传的封面本来就在展示媒体库里，原样返回。"""
    assert _cover_media_url(_asset("/works/asset-abc/media/cover")) == "/works/asset-abc/media/cover"


def test_external_and_static_covers_defers_to_cover_url() -> None:
    """外链与本站静态资源不用 media 端点也能直接访问，硬派地址只会 404。"""
    assert _cover_media_url(_asset("https://cdn.example.com/cover.png")) == ""
    assert _cover_media_url(_asset("/imported/pbl/某个作品/cover.png")) == ""
    # 别的作品 id 的 media 路径不能当成自己的封面。
    assert _cover_media_url(_asset("/works/asset-other/media/cover")) == ""
