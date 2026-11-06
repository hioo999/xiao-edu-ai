"""Offline course export.

Two deliverables, both dependency free so a teacher can carry the course away:

* :func:`build_offline_html` renders one self contained HTML file (inline CSS,
  inline JS free except the native ``window.print()``) that opens on a machine
  without network access and prints straight to PDF from the browser.
* :func:`build_package_zip` bundles that HTML plus every course material under
  ``assets/`` so image/attachment links keep working after unzipping.

PDF generation is intentionally delegated to the browser print dialog: no
server side font embedding, no headless browser download, no extra dependency.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from html import escape
import io
import re
import zipfile
from typing import Literal

BlockKind = Literal["text", "image", "video", "code", "attachment", "interaction", "step", "challenge"]


@dataclass(frozen=True)
class LessonBlock:
    """A single piece of teaching content inside a course."""

    kind: BlockKind
    content: str
    authored_by: Literal["teacher", "ai"] = "teacher"


@dataclass(frozen=True)
class ExportMaterial:
    """One course material (slide deck, image, video ...) ready to be exported."""

    filename: str
    content: bytes
    content_type: str = ""
    lesson_id: str | None = None


@dataclass(frozen=True)
class Course:
    """Exporter view of a course.

    New fields are appended with defaults so the historical three argument
    construction ``Course(course_id, title, blocks)`` keeps working.
    """

    course_id: str
    title: str
    blocks: tuple[LessonBlock, ...]
    summary: str = ""
    lessons: tuple[dict[str, object], ...] = ()
    teacher_script: str = ""
    prompt_examples: tuple[str, ...] = ()
    materials: tuple[ExportMaterial, ...] = ()


# Only these prefixes may be used as an <img>/<video> source. Anything else
# (javascript:, data:, vbscript: ...) falls back to plain text rendering.
_ALLOWED_MEDIA_PREFIXES: tuple[str, ...] = ("https://", "http://", "/")

# Characters that are never accepted inside a media URL because they could
# break out of the attribute or smuggle a second declaration.
_FORBIDDEN_URL_CHARS = frozenset("\"'`<>\\ \t\r\n\x00\x0b\x0c")

# Characters stripped from asset file names (kept Chinese characters intact).
_UNSAFE_NAME_CHARS = re.compile(r'[\x00-\x1f\x7f/\\:*?"<>|&%]')

_MAX_ASSET_NAME_LENGTH = 120

_STYLE = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body {
  margin: 0;
  padding: 32px 20px 64px;
  color: #1f2937;
  background: #f4f6fb;
  font-family: "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans SC", sans-serif;
  font-size: 15px;
  line-height: 1.75;
}
main.course-export {
  max-width: 820px;
  margin: 0 auto;
  padding: 40px 44px 56px;
  background: #ffffff;
  border-radius: 14px;
  box-shadow: 0 12px 32px rgba(15, 23, 42, 0.08);
}
.print-btn {
  position: fixed;
  top: 18px;
  right: 18px;
  z-index: 10;
  border: 0;
  border-radius: 999px;
  padding: 11px 20px;
  color: #ffffff;
  background: #0f766e;
  font: inherit;
  font-weight: 600;
  cursor: pointer;
  box-shadow: 0 8px 20px rgba(15, 118, 110, 0.28);
}
.print-btn:hover { background: #115e59; }
h1 { margin: 0 0 6px; font-size: 28px; line-height: 1.35; }
h2 { margin: 34px 0 12px; font-size: 19px; }
h3 { margin: 20px 0 8px; font-size: 15px; color: #0f766e; }
.course-meta { margin: 0; color: #6b7280; font-size: 12px; }
.course-section { border-top: 1px solid #e5e7eb; padding-top: 6px; }
.course-summary p { margin: 0; }
.course-toc ol { margin: 0; padding-left: 22px; }
.course-toc li { margin: 4px 0; }
.block { margin: 0 0 12px; }
.block-code {
  margin: 0 0 14px;
  padding: 14px 16px;
  border-radius: 10px;
  color: #e2e8f0;
  background: #0f172a;
  font-family: "SFMono-Regular", Menlo, Consolas, monospace;
  font-size: 13px;
  line-height: 1.6;
  overflow-wrap: break-word;
  word-break: break-word;
  white-space: pre-wrap;
}
.block-code code { font: inherit; white-space: inherit; }
.block-figure { margin: 0 0 14px; }
.block-figure img, .block-figure video { max-width: 100%; border-radius: 10px; }
.block-figure figcaption { margin-top: 6px; color: #6b7280; font-size: 12px; }
.ai-hint {
  margin: 0 0 12px;
  padding: 9px 13px;
  border-left: 3px solid #f59e0b;
  border-radius: 0 8px 8px 0;
  color: #92400e;
  background: #fffbeb;
  font-size: 12px;
}
.course-materials ul { margin: 0 0 12px; padding-left: 20px; }
.course-materials li { margin: 3px 0; }
.course-materials a { color: #0f766e; }
.course-materials .material-size { color: #9ca3af; font-size: 12px; }
.teacher-section { margin-top: 40px; padding: 20px 22px; border-radius: 12px; background: #f8fafc; }
.teacher-section h2 { margin-top: 0; }
.teacher-script { margin: 0; padding: 14px 16px; border-radius: 10px; background: #ffffff; white-space: pre-wrap; }
.teacher-prompts { margin: 0; padding-left: 22px; }
.teacher-prompts li { margin: 5px 0; }
.course-footer { margin-top: 40px; color: #9ca3af; font-size: 12px; }
@page { size: A4; margin: 16mm 14mm; }
@media print {
  body { padding: 0; color: #000000; background: #ffffff; font-size: 12pt; line-height: 1.7; }
  main.course-export { max-width: none; margin: 0; padding: 0; border-radius: 0; box-shadow: none; }
  .print-btn { display: none; }
  h1 { font-size: 20pt; }
  h2 { font-size: 14pt; }
  a { color: #000000; text-decoration: underline; }
  a[href]::after { content: " (" attr(href) ")"; font-size: 10pt; word-break: break-all; }
  pre, .block-code { color: #000000; background: #f3f4f6; white-space: pre-wrap; overflow-wrap: break-word; }
  section, figure, pre, li, p { break-inside: avoid; page-break-inside: avoid; }
  h1, h2, h3 { break-after: avoid; page-break-after: avoid; }
}
"""


def _safe_media_url(content: str) -> str | None:
    """Return ``content`` as a usable media URL, or ``None`` when it is unsafe."""
    url = (content or "").strip()
    if not url or any(char in _FORBIDDEN_URL_CHARS for char in url):
        return None
    if "://" in url and not url.startswith(("http://", "https://")):
        return None
    if url.startswith("//"):
        return None
    if not url.startswith(_ALLOWED_MEDIA_PREFIXES):
        return None
    return url


def _multiline(text: str) -> str:
    """Escape user text and keep its line breaks."""
    return escape(text or "").replace("\n", "<br>")


def _sanitize_asset_name(filename: str | None, *, fallback: str = "file") -> str:
    """Turn an arbitrary uploaded name into a safe relative file name."""
    raw = str(filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    while ".." in raw:
        raw = raw.replace("..", ".")
    cleaned = _UNSAFE_NAME_CHARS.sub("", raw).strip().strip(".").strip()
    if len(cleaned) > _MAX_ASSET_NAME_LENGTH:
        stem, dot, suffix = cleaned.rpartition(".")
        if dot and stem and len(suffix) <= 12:
            cleaned = f"{stem[: _MAX_ASSET_NAME_LENGTH - len(suffix) - 1]}.{suffix}"
        else:
            cleaned = cleaned[:_MAX_ASSET_NAME_LENGTH]
    cleaned = cleaned.strip().strip(".")
    return cleaned or fallback


def _with_counter(name: str, counter: int) -> str:
    """Insert a numeric suffix before the extension: ``a.pdf`` -> ``a-2.pdf``."""
    stem, dot, suffix = name.rpartition(".")
    if dot and stem and len(suffix) <= 12:
        return f"{stem}-{counter}.{suffix}"
    return f"{name}-{counter}"


def _assign_asset_names(materials: tuple[ExportMaterial, ...]) -> tuple[str, ...]:
    """Resolve every material to a unique, URL safe name inside ``assets/``.

    Must stay in lockstep with :func:`build_package_zip`, otherwise the links in
    ``index.html`` point at files that do not exist after unzipping.
    """
    used: set[str] = set()
    names: list[str] = []
    for material in materials:
        base = _sanitize_asset_name(material.filename)
        candidate = base
        counter = 1
        while candidate.casefold() in used:
            counter += 1
            candidate = _with_counter(base, counter)
        used.add(candidate.casefold())
        names.append(candidate)
    return tuple(names)


def _lesson_order(course: Course) -> list[tuple[str, str]]:
    """Ordered ``(lesson_id, title)`` pairs declared on the course."""
    ordered: list[tuple[str, str]] = []
    seen: set[str] = set()
    for index, lesson in enumerate(course.lessons):
        lesson_id = str(lesson.get("lessonId", "") or "").strip()
        if not lesson_id or lesson_id in seen:
            continue
        seen.add(lesson_id)
        title = str(lesson.get("title", "") or "").strip() or f"课时 {index + 1}"
        ordered.append((lesson_id, title))
    return ordered


def _group_materials(
    course: Course,
    asset_names: tuple[str, ...],
) -> list[tuple[str, list[tuple[str, ExportMaterial]]]]:
    """Group materials by lesson, keeping the course lesson order."""
    if not course.materials:
        return []
    ordered = _lesson_order(course)
    titles = dict(ordered)
    buckets: dict[str | None, list[tuple[str, ExportMaterial]]] = {}
    for name, material in zip(asset_names, course.materials):
        key = material.lesson_id or None
        buckets.setdefault(key, []).append((name, material))
    groups: list[tuple[str, list[tuple[str, ExportMaterial]]]] = []
    if None in buckets:
        groups.append(("整门课程", buckets[None]))
    for lesson_id, title in ordered:
        if lesson_id in buckets:
            groups.append((title, buckets[lesson_id]))
    for lesson_id, items in buckets.items():
        if lesson_id is None or lesson_id in titles:
            continue
        groups.append((lesson_id, items))
    return groups


def _render_block(block: LessonBlock) -> list[str]:
    """Render a single teaching block, escaping every user provided string."""
    parts: list[str] = []
    if block.kind == "code":
        parts.append(f'<pre class="block-code"><code>{escape(block.content or "")}</code></pre>')
    elif block.kind in {"image", "video"}:
        url = _safe_media_url(block.content)
        if url is None:
            parts.append(f'<p class="block" data-kind="{escape(block.kind)}">{_multiline(block.content)}</p>')
        elif block.kind == "image":
            parts.append(f'<figure class="block-figure"><img src="{url}" alt="课程图片" loading="lazy" /></figure>')
        else:
            parts.append(f'<figure class="block-figure"><video controls preload="metadata" src="{url}"></video></figure>')
    else:
        parts.append(f'<p class="block" data-kind="{escape(block.kind)}">{_multiline(block.content)}</p>')
    if block.authored_by == "ai":
        parts.append('<p class="ai-hint">AI 生成内容，需联网核对。</p>')
    return parts


def build_offline_html(course: Course, *, audience: str = "teacher") -> str:
    """Render the whole course as one self contained, offline ready HTML file.

    Args:
        course: Course to export, materials included.
        audience: ``"teacher"`` keeps the teacher script and prompt examples,
            ``"student"`` drops them.

    Returns:
        A complete HTML document with inline styles and no external assets.
    """
    title = escape(course.title or "未命名课程")
    parts: list[str] = [
        "<!doctype html>",
        '<html lang="zh-CN"><head><meta charset="utf-8" />',
        '<meta name="viewport" content="width=device-width, initial-scale=1" />',
        f"<title>{title}</title>",
        f"<style>{_STYLE}</style>",
        "</head><body>",
        '<button class="print-btn" type="button" onclick="window.print()">打印 / 存为 PDF</button>',
        '<main class="course-export">',
        f"<header><h1>{title}</h1><p class=\"course-meta\">课程编号：{escape(course.course_id)}</p></header>",
    ]

    if (course.summary or "").strip():
        parts.append(
            '<section class="course-section course-summary"><h2>课程简介</h2>'
            f"<p>{_multiline(course.summary.strip())}</p></section>"
        )

    lessons = _lesson_order(course)
    if lessons:
        items = "".join(f"<li>{escape(item_title)}</li>" for _, item_title in lessons)
        parts.append(f'<section class="course-section course-toc"><h2>课时目录</h2><ol>{items}</ol></section>')

    blocks = [_render_block(block) for block in course.blocks]
    flat = [fragment for group in blocks for fragment in group]
    if flat:
        parts.append('<section class="course-section course-blocks"><h2>教学内容</h2>' + "".join(flat) + "</section>")

    groups = _group_materials(course, _assign_asset_names(course.materials))
    if groups:
        rendered_groups: list[str] = []
        for label, items in groups:
            links = []
            for name, material in items:
                size_label = f'<span class="material-size">（{len(material.content)} 字节）</span>'
                links.append(f'<li><a href="assets/{name}" download="{escape(name)}">{escape(name)}</a>{size_label}</li>')
            rendered_groups.append(f"<h3>{escape(label)}</h3><ul>{''.join(links)}</ul>")
        parts.append('<section class="course-section course-materials"><h2>课件资源</h2>' + "".join(rendered_groups) + "</section>")

    if audience == "teacher":
        teacher_parts: list[str] = ['<section class="course-section teacher-section"><h2>教师备课资料</h2>']
        script = (course.teacher_script or "").strip()
        if script:
            teacher_parts.append(f'<h3>逐字稿</h3><pre class="teacher-script">{escape(script)}</pre>')
        else:
            teacher_parts.append("<h3>逐字稿</h3><p>还没有填写逐字稿。</p>")
        examples = [item for item in course.prompt_examples if (item or "").strip()]
        if examples:
            items = "".join(f"<li>{_multiline(item.strip())}</li>" for item in examples)
            teacher_parts.append(f'<h3>提示词示例</h3><ol class="teacher-prompts">{items}</ol>')
        teacher_parts.append("</section>")
        parts.append("".join(teacher_parts))

    parts.append('<p class="course-footer">本文件为离线导出，双击即可在浏览器打开，用「打印 / 存为 PDF」可保存成 PDF。</p>')
    parts.append("</main></body></html>")
    return "\n".join(parts)


def export_offline_html(course: Course, *, audience: str = "teacher") -> str:
    """Backwards compatible entry point, delegates to :func:`build_offline_html`."""
    return build_offline_html(course, audience=audience)


def build_package_zip(course: Course, *, audience: str = "teacher") -> bytes:
    """Bundle the offline HTML and all materials into a ZIP archive.

    Layout::

        index.html
        assets/<material file name>

    Asset names are resolved first, then the course is rewritten with those
    names so the HTML links and the archive entries always match.

    Args:
        course: Course to package.
        audience: ``"teacher"`` or ``"student"``, forwarded to the HTML builder.

    Returns:
        Raw ZIP bytes.
    """
    asset_names = _assign_asset_names(course.materials)
    packaged = replace(
        course,
        materials=tuple(
            ExportMaterial(name, material.content, material.content_type, material.lesson_id)
            for name, material in zip(asset_names, course.materials)
        ),
    )
    html = build_offline_html(packaged, audience=audience)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("index.html", html.encode("utf-8"))
        for name, material in zip(asset_names, course.materials):
            archive.writestr(f"assets/{name}", material.content)
    return buffer.getvalue()
