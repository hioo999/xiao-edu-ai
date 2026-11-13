"""文档类作品（pdf / docx / pptx）的校验、抽图与大纲解析。

全部是**真运行时断言**：构造真实的 zip 字节，调用真实函数，检查返回值。
"""

from __future__ import annotations

from io import BytesIO
import zipfile

import pytest

from apps.api.app.courses import file_validation
from apps.api.app.projects.documents import extract_cover_image, extract_outline, validate_document_upload
from apps.api.app.projects.documents.validation import DocumentValidationError

NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_REL = "http://schemas.openxmlformats.org/package/2006/relationships"


def make_image(width: int = 640, height: int = 480, colour: tuple[int, int, int] = (90, 180, 240)) -> bytes:
    """生成一张真实 PNG。"""
    Image = pytest.importorskip("PIL.Image")
    buffer = BytesIO()
    Image.new("RGB", (width, height), colour).save(buffer, format="PNG")
    return buffer.getvalue()


def _zip(entries: dict[str, bytes]) -> bytes:
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, payload in entries.items():
            archive.writestr(name, payload)
    return buffer.getvalue()


def _slide_xml(paragraphs: list[str]) -> bytes:
    body = "".join(f"<a:p><a:r><a:t>{text}</a:t></a:r></a:p>" for text in paragraphs)
    return f'<p:sld xmlns:p="{NS_P}" xmlns:a="{NS_A}"><p:cSld><p:spTree><p:sp><p:txBody>{body}</p:txBody></p:sp></p:spTree></p:cSld></p:sld>'.encode()


def make_pptx(slides: list[list[str]], images: dict[str, bytes] | None = None) -> bytes:
    """构造一个能被真实解析的最小 pptx。"""
    entries: dict[str, bytes] = {
        "[Content_Types].xml": b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
        "ppt/presentation.xml": (
            f'<p:presentation xmlns:p="{NS_P}" xmlns:r="{NS_R}"><p:sldIdLst>'
            + "".join(f'<p:sldId id="{255 + index}" r:id="rId{index}"/>' for index in range(1, len(slides) + 1))
            + "</p:sldIdLst></p:presentation>"
        ).encode(),
        "ppt/_rels/presentation.xml.rels": (
            f'<Relationships xmlns="{NS_REL}">'
            + "".join(
                f'<Relationship Id="rId{index}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{index}.xml"/>'
                for index in range(1, len(slides) + 1)
            )
            + "</Relationships>"
        ).encode(),
    }
    for index, paragraphs in enumerate(slides, start=1):
        entries[f"ppt/slides/slide{index}.xml"] = _slide_xml(paragraphs)
    for name, payload in (images or {}).items():
        entries[name] = payload
    return _zip(entries)


def make_docx(paragraphs: list[str], images: dict[str, bytes] | None = None) -> bytes:
    body = "".join(f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>" for text in paragraphs)
    entries: dict[str, bytes] = {
        "[Content_Types].xml": b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
        "word/document.xml": f'<w:document xmlns:w="{NS_W}"><w:body>{body}</w:body></w:document>'.encode(),
    }
    for name, payload in (images or {}).items():
        entries[name] = payload
    return _zip(entries)


# ---------------------------------------------------------------------------
# validation
# ---------------------------------------------------------------------------


def test_pdf_magic_is_enforced() -> None:
    assert validate_document_upload("课件.pdf", b"%PDF-1.7\nbody") == "pdf"
    with pytest.raises(DocumentValidationError):
        validate_document_upload("假课件.pdf", b"<html>not a pdf</html>")


def test_only_three_document_extensions_and_legacy_formats_are_rejected() -> None:
    assert validate_document_upload("课件.pptx", make_pptx([["标题"]])) == "pptx"
    with pytest.raises(DocumentValidationError) as legacy:
        validate_document_upload("老课件.ppt", b"\xd0\xcf\x11\xe0")
    assert "docx" in str(legacy.value)
    with pytest.raises(DocumentValidationError):
        validate_document_upload("随便.txt", b"hello")


def test_empty_and_oversized_uploads_are_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(DocumentValidationError):
        validate_document_upload("空.pdf", b"")
    monkeypatch.setattr(
        "apps.api.app.projects.documents.validation.MAX_DOCUMENT_BYTES", 10, raising=True
    )
    with pytest.raises(DocumentValidationError):
        validate_document_upload("大.pdf", b"%PDF-1.7" + b"x" * 100)


def test_executables_are_rejected_even_with_a_document_extension() -> None:
    with pytest.raises(DocumentValidationError):
        validate_document_upload("课件.pdf", b"MZ\x90\x00binary")


def test_path_traversal_inside_a_docx_is_rejected() -> None:
    evil = _zip({"word/document.xml": b"<x/>", "../../etc/evil.xml": b"pwned"})
    with pytest.raises(DocumentValidationError) as error:
        validate_document_upload("课件.docx", evil)
    assert "unsafe" in str(error.value)


def test_zip_bomb_entry_count_is_rejected() -> None:
    entries = {f"word/media/image{index}.png": b"x" for index in range(2_100)}
    entries["word/document.xml"] = b"<x/>"
    bomb = _zip(entries)
    with pytest.raises(DocumentValidationError) as error:
        validate_document_upload("炸弹.docx", bomb)
    assert "entries" in str(error.value)


def test_zip_bomb_uncompressed_volume_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    # 真实 200MB 的解压炸弹会让测试本身变慢，这里把阈值调到 100 字节，
    # 断言的是同一条判定路径，而不是另一段代码。
    monkeypatch.setattr(file_validation, "MAX_ARCHIVE_UNCOMPRESSED_BYTES", 100)
    payload = _zip({"word/document.xml": b"<x/>" + b"a" * 500})
    with pytest.raises(DocumentValidationError) as error:
        validate_document_upload("炸弹.docx", payload)
    assert "extraction" in str(error.value)


def test_non_zip_docx_is_rejected() -> None:
    with pytest.raises(DocumentValidationError):
        validate_document_upload("假的.docx", b"not a zip at all")


# ---------------------------------------------------------------------------
# 封面抽取
# ---------------------------------------------------------------------------


def test_pptx_with_embedded_image_yields_the_largest_one() -> None:
    small = make_image(320, 240, (10, 20, 30))
    large = make_image(800, 600, (200, 100, 50))
    package = make_pptx([["太阳系"]], {"ppt/media/image1.png": small, "ppt/media/image2.png": large})

    cover = extract_cover_image(package, "pptx")

    assert cover is not None
    Image = pytest.importorskip("PIL.Image")
    with Image.open(BytesIO(cover)) as opened:
        assert opened.size == (800, 600)


def test_text_only_pptx_has_no_cover() -> None:
    assert extract_cover_image(make_pptx([["只有文字"], ["第二页"]]), "pptx") is None


def test_docx_with_embedded_image_yields_a_cover() -> None:
    cover = extract_cover_image(make_docx(["标题"], {"word/media/image1.png": make_image(500, 400)}), "docx")
    assert cover is not None


def test_images_below_the_minimum_size_are_skipped() -> None:
    tiny = make_image(120, 90)
    assert extract_cover_image(make_pptx([["标题"]], {"ppt/media/logo.png": tiny}), "pptx") is None


def test_pdf_has_no_extractable_cover() -> None:
    assert extract_cover_image(b"%PDF-1.7\n", "pdf") is None


def test_media_path_outside_the_whitelist_is_ignored() -> None:
    package = make_pptx([["标题"]], {"ppt/media/../../evil.png": make_image(640, 480)})
    # 路径穿越条目不会被读取，所以抽不到封面（也不会抛异常）。
    assert extract_cover_image(package, "pptx") is None


def test_corrupt_archive_is_reported_as_no_cover() -> None:
    assert extract_cover_image(b"PK\x03\x04broken", "pptx") is None


# ---------------------------------------------------------------------------
# 大纲
# ---------------------------------------------------------------------------


def test_pptx_outline_uses_first_text_as_title_and_rest_as_bullets() -> None:
    outline = extract_outline(make_pptx([["太阳系", "八颗行星", "地球是我们的家"], ["为什么会转", "引力"]]), "pptx")

    assert outline["kind"] == "pptx"
    assert outline["title"] == "太阳系"
    assert outline["truncated"] is False
    assert [slide["index"] for slide in outline["slides"]] == [1, 2]
    assert outline["slides"][0]["title"] == "太阳系"
    assert outline["slides"][0]["bullets"] == ["八颗行星", "地球是我们的家"]
    assert outline["slides"][1]["title"] == "为什么会转"


def test_pptx_outline_is_capped_at_six_slides_and_eight_bullets() -> None:
    slides = [[f"第{index}页", *[f"要点{index}-{point}" for point in range(12)]] for index in range(1, 10)]
    outline = extract_outline(make_pptx(slides), "pptx")

    assert len(outline["slides"]) == 6
    assert outline["truncated"] is True
    assert len(outline["slides"][0]["bullets"]) == 8


def test_docx_outline_is_a_single_slide() -> None:
    outline = extract_outline(make_docx(["火山为什么会喷发", "地下的岩浆压力变大", "喷出口就是火山口"]), "docx")

    assert outline["kind"] == "docx"
    assert outline["title"] == "火山为什么会喷发"
    assert len(outline["slides"]) == 1
    assert outline["slides"][0]["bullets"] == ["地下的岩浆压力变大", "喷出口就是火山口"]


def test_pdf_outline_is_empty_but_shaped() -> None:
    outline = extract_outline(b"%PDF-1.7\n", "pdf")

    assert outline == {"kind": "pdf", "title": "", "slides": [], "truncated": False}


def test_pptx_without_rels_falls_back_to_numeric_slide_order() -> None:
    package = _zip(
        {
            "ppt/slides/slide2.xml": _slide_xml(["第二页"]),
            "ppt/slides/slide1.xml": _slide_xml(["第一页"]),
        }
    )
    outline = extract_outline(package, "pptx")

    assert [slide["title"] for slide in outline["slides"]] == ["第一页", "第二页"]


def test_broken_xml_does_not_raise() -> None:
    package = _zip({"ppt/slides/slide1.xml": b"<p:sld>not closed"})
    assert extract_outline(package, "pptx")["slides"] == []
