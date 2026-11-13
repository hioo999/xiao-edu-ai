"""解析课件大纲：pptx 按页取标题与要点，docx 当单页，pdf 不解析。

展厅里文档类作品需要一份「能扫一眼就知道讲了什么」的结构。全部用标准库
``zipfile`` + ``xml.etree.ElementTree`` 读 OOXML，不引入 python-pptx /
python-docx——只读两三个 XML 就够，没必要为它把镜像撑大几十兆。

输出结构对三种格式保持一致（``slides`` 是数组，pdf 为空），前端因此可以复用
同一个组件渲染。
"""

from __future__ import annotations

from io import BytesIO
import logging
import re
import zipfile
import xml.etree.ElementTree as ET

_LOGGER = logging.getLogger(__name__)

#: 最多返回几页。
MAX_SLIDES = 6
#: 每页最多几条要点。
MAX_BULLETS_PER_SLIDE = 8
#: 每条要点最多几个字。
MAX_BULLET_CHARS = 60
#: 备注最多保留几个字。
MAX_NOTES_CHARS = 200
#: 单个 XML 条目上限，防止用畸形 slide 撑爆内存。
MAX_XML_BYTES = 5 * 1024 * 1024
#: docx 标题最大长度：再长就不是标题而是正文首段。
MAX_DOCX_TITLE_CHARS = 40

_NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
_NS_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_NS_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"

_SLIDE_NAME = re.compile(r"^ppt/slides/slide(\d+)\.xml$")


def empty_outline(kind: str) -> dict[str, object]:
    """统一形状的空大纲。"""
    return {"kind": kind, "title": "", "slides": [], "truncated": False}


def extract_outline(content: bytes, extension: str) -> dict[str, object]:
    """返回 ``{"kind","title","slides","truncated"}``；解析失败返回空大纲。"""
    suffix = (extension or "").lower()
    if suffix == "pptx":
        try:
            return _pptx_outline(content)
        except (zipfile.BadZipFile, OSError, ET.ParseError, ValueError):
            return empty_outline("pptx")
    if suffix == "docx":
        try:
            return _docx_outline(content)
        except (zipfile.BadZipFile, OSError, ET.ParseError, ValueError):
            return empty_outline("docx")
    return empty_outline("pdf" if suffix == "pdf" else suffix or "document")


# ---------------------------------------------------------------------------
# pptx
# ---------------------------------------------------------------------------


def _pptx_outline(content: bytes) -> dict[str, object]:
    with zipfile.ZipFile(BytesIO(content)) as archive:
        names = set(archive.namelist())
        ordered = _ordered_slide_names(archive, names)
        slides: list[dict[str, object]] = []
        truncated = len(ordered) > MAX_SLIDES
        for index, name in enumerate(ordered[:MAX_SLIDES], start=1):
            slide = _read_slide(archive, name, index)
            if not slide["title"] and not slide["bullets"]:
                # 解析不出任何文字的页（纯图片页 / XML 损坏）不占位，否则展厅里
                # 会出现一串「第 N 页：空」。
                continue
            notes = _read_notes(archive, names, index)
            if notes:
                slide["notes"] = notes
            slides.append(slide)
    title = next((str(slide["title"]) for slide in slides if str(slide["title"]).strip()), "")
    if not title and slides and slides[0]["bullets"]:
        title = str(slides[0]["bullets"][0])
    return {"kind": "pptx", "title": title[:MAX_BULLET_CHARS], "slides": slides, "truncated": truncated}


def _ordered_slide_names(archive: zipfile.ZipFile, names: set[str]) -> list[str]:
    """按演示顺序返回 ``ppt/slides/slideN.xml`` 列表。

    顺序优先取 ``presentation.xml`` 里 ``sldIdLst`` 的 r:id 序列（这才是用户在
    PowerPoint 里看到的页序），其次取 rels 的登记顺序，最后退回按 N 数字排序。
    """
    rels = _presentation_relationships(archive, names)
    if rels:
        order = _slide_order_from_presentation(archive, names, rels)
        if order:
            return order
    numeric = sorted((name for name in names if _SLIDE_NAME.match(name)), key=_slide_number)
    return numeric


def _slide_number(name: str) -> int:
    match = _SLIDE_NAME.match(name)
    return int(match.group(1)) if match else 0


def _presentation_relationships(archive: zipfile.ZipFile, names: set[str]) -> dict[str, str]:
    if "ppt/_rels/presentation.xml.rels" not in names:
        return {}
    raw = _read_entry(archive, "ppt/_rels/presentation.xml.rels")
    if raw is None:
        return {}
    mapping: dict[str, str] = {}
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return {}
    for relationship in root.iter(f"{{{_NS_PKG_REL}}}Relationship"):
        rel_id = relationship.get("Id") or ""
        target = (relationship.get("Target") or "").replace("\\", "/")
        if not rel_id or not target:
            continue
        if not target.startswith("slides/"):
            continue
        mapping[rel_id] = f"ppt/{target}"
    return mapping


def _slide_order_from_presentation(archive: zipfile.ZipFile, names: set[str], rels: dict[str, str]) -> list[str]:
    if "ppt/presentation.xml" not in names:
        return []
    raw = _read_entry(archive, "ppt/presentation.xml")
    if raw is None:
        return []
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return []
    ordered: list[str] = []
    for slide_id in root.iter(f"{{{_NS_P}}}sldId"):
        rel_id = slide_id.get(f"{{{_NS_R}}}id") or ""
        target = rels.get(rel_id)
        if target and target in names:
            ordered.append(target)
    return ordered


def _read_slide(archive: zipfile.ZipFile, name: str, index: int) -> dict[str, object]:
    raw = _read_entry(archive, name)
    paragraphs = _slide_paragraphs(raw)
    title = ""
    bullets: list[str] = []
    for paragraph in paragraphs:
        if not title:
            title = paragraph
            continue
        if len(bullets) >= MAX_BULLETS_PER_SLIDE:
            break
        bullets.append(paragraph)
    return {"index": index, "title": title[:MAX_BULLET_CHARS], "bullets": bullets}


def _slide_paragraphs(raw: bytes | None) -> list[str]:
    """按 ``<a:p>`` 聚合成段落文本，保留文档顺序。"""
    if not raw:
        return []
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return []
    paragraphs: list[str] = []
    for paragraph in root.iter(f"{{{_NS_A}}}p"):
        texts = [node.text or "" for node in paragraph.iter(f"{{{_NS_A}}}t")]
        joined = _tidy("".join(texts))
        if joined:
            paragraphs.append(joined[:MAX_BULLET_CHARS])
    return paragraphs


def _read_notes(archive: zipfile.ZipFile, names: set[str], index: int) -> str:
    name = f"ppt/notesSlides/notesSlide{index}.xml"
    if name not in names:
        return ""
    raw = _read_entry(archive, name)
    if not raw:
        return ""
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return ""
    texts = [_tidy(node.text or "") for node in root.iter(f"{{{_NS_A}}}t")]
    joined = _tidy(" ".join(text for text in texts if text))
    return joined[:MAX_NOTES_CHARS]


# ---------------------------------------------------------------------------
# docx
# ---------------------------------------------------------------------------


def _docx_outline(content: bytes) -> dict[str, object]:
    with zipfile.ZipFile(BytesIO(content)) as archive:
        raw = _read_entry(archive, "word/document.xml")
    paragraphs = _docx_paragraphs(raw)
    title = ""
    rest: list[str] = []
    for paragraph in paragraphs:
        if not title and len(paragraph) <= MAX_DOCX_TITLE_CHARS:
            title = paragraph
            continue
        rest.append(paragraph)
    truncated = len(rest) > MAX_BULLETS_PER_SLIDE
    bullets = [paragraph[:MAX_BULLET_CHARS] for paragraph in rest[:MAX_BULLETS_PER_SLIDE]]
    slides = [{"index": 1, "title": title[:MAX_BULLET_CHARS], "bullets": bullets}]
    return {"kind": "docx", "title": title[:MAX_BULLET_CHARS], "slides": slides, "truncated": truncated}


def _docx_paragraphs(raw: bytes | None) -> list[str]:
    if not raw:
        return []
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return []
    paragraphs: list[str] = []
    for paragraph in root.iter(f"{{{_NS_W}}}p"):
        texts = [node.text or "" for node in paragraph.iter(f"{{{_NS_W}}}t")]
        joined = _tidy("".join(texts))
        if joined:
            paragraphs.append(joined)
    return paragraphs


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _read_entry(archive: zipfile.ZipFile, name: str) -> bytes | None:
    """读单个 XML 条目，超过上限一律放弃（畸形条目不该撑爆内存）。"""
    try:
        info = archive.getinfo(name)
    except KeyError:
        return None
    if info.file_size <= 0 or info.file_size > MAX_XML_BYTES:
        return None
    try:
        return archive.read(name)
    except (KeyError, OSError, RuntimeError, zipfile.BadZipFile):
        return None


def _tidy(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()
