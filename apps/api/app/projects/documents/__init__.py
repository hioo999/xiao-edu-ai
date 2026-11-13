"""文档类作品（pdf / docx / pptx）的校验、封面抽取与大纲解析。

设计约束（见设计文档 T04）：

* 只用标准库 ``zipfile`` + ``xml.etree.ElementTree``，**不引入 python-pptx /
  python-docx**——它们会把 worker 镜像撑大几十兆，而这里只读两三种 XML。
* 从不落盘解压：一律 ``archive.read(name)`` 进 ``BytesIO``，避免 zip 炸弹把
  磁盘写满。
* 只读白名单路径 ``ppt/media/*`` 与 ``word/media/*``，路径段数严格受限。
"""

from __future__ import annotations

from .extract import SUPPORTED_IMAGE_FORMATS, extract_cover_image
from .outline import extract_outline
from .validation import ALLOWED_DOCUMENT_EXTENSIONS, MAX_DOCUMENT_BYTES, validate_document_upload

__all__ = [
    "ALLOWED_DOCUMENT_EXTENSIONS",
    "MAX_DOCUMENT_BYTES",
    "SUPPORTED_IMAGE_FORMATS",
    "extract_cover_image",
    "extract_outline",
    "validate_document_upload",
]
