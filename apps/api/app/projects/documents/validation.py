"""文档上传的白名单与体积校验。

老师的课件多为 pdf / docx / pptx。``doc`` / ``ppt``（97-2003 老二进制格式）
无法安全解析，一律拒绝并提示另存为新格式——硬着头皮解析只会换来一堆乱码。
"""

from __future__ import annotations

from pathlib import Path

from apps.api.app.core.scanning import UnsafeUploadError
from apps.api.app.courses.file_validation import validate_office_archive

#: 允许作为 ``kind=document`` 作品上传的扩展名。
ALLOWED_DOCUMENT_EXTENSIONS = frozenset({"pdf", "docx", "pptx"})

#: 老格式：明确拒绝，而不是静默失败。
LEGACY_DOCUMENT_EXTENSIONS = frozenset({"doc", "ppt"})

#: 单份课件上限 50 MB。
MAX_DOCUMENT_BYTES = 50 * 1024 * 1024

#: PDF 文件头。真实 PDF 一定以 ``%PDF-`` 开头（个别生成器前面有 BOM/空白）。
PDF_MAGIC = b"%PDF-"

#: 可执行文件头，任何课件都不该带。
_EXECUTABLE_MAGIC = (b"MZ", b"\x7fELF", b"\xfe\xed\xfa", b"\xcf\xfa\xed\xfe", b"#!")


class DocumentValidationError(ValueError):
    """Raised when an uploaded document fails validation."""


def document_extension(filename: str) -> str:
    """Lower-cased extension of a file name, without the dot."""
    safe_name = Path((filename or "").replace("\\", "/")).name
    return safe_name.rsplit(".", 1)[-1].lower() if "." in safe_name else ""


def validate_document_upload(filename: str, content: bytes) -> str:
    """校验一份课件上传，返回归一化后的扩展名。

    抛出 :class:`DocumentValidationError`（``ValueError`` 子类），调用方据此
    返回 422；``UnsafeUploadError`` 会被统一收敛成同一类错误，避免路由层
    出现两条不同的捕获分支。
    """
    safe_name = Path((filename or "").replace("\\", "/")).name
    if not safe_name or safe_name != (filename or "").replace("\\", "/"):
        raise DocumentValidationError("文档文件名不合法")
    extension = document_extension(safe_name)
    if extension in LEGACY_DOCUMENT_EXTENSIONS:
        raise DocumentValidationError("请另存为 .docx / .pptx 后再上传")
    if extension not in ALLOWED_DOCUMENT_EXTENSIONS:
        raise DocumentValidationError("只支持 pdf / docx / pptx 文档")
    if not content:
        raise DocumentValidationError("上传的文档是空的")
    if len(content) > MAX_DOCUMENT_BYTES:
        raise DocumentValidationError("文档超过 50 MB 上限")
    if content.startswith(_EXECUTABLE_MAGIC):
        raise DocumentValidationError("不支持可执行文件")
    if extension == "pdf":
        if not content.lstrip()[:5].startswith(PDF_MAGIC):
            raise DocumentValidationError("文件内容与 .pdf 扩展名不符")
        return extension
    try:
        validate_office_archive(content, label="课件压缩包")
    except UnsafeUploadError as exc:  # pragma: no cover - 兼容性兜底
        raise DocumentValidationError(str(exc)) from exc
    except ValueError as exc:
        raise DocumentValidationError(str(exc)) from exc
    return extension
