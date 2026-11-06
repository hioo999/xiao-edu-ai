from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

from packages.sandbox.src.html_sanitizer import prepare_interactive_html, sanitize_html


@dataclass(frozen=True)
class HtmlVersion:
    version_id: str
    title: str
    html: str
    teaching_steps: list[str]


@dataclass
class HtmlProject:
    project_id: str
    owner_user_id: str
    versions: list[HtmlVersion] = field(default_factory=list)
    current_version_id: str | None = None
    # 三态分离 / 版本审核（2026-11-06 拍板，D2 旧版本下架）：当前对外生效的版本。
    # 默认空串兼容存量数据（无版本实体，文件即唯一版本）。
    active_version_id: str = ""


def create_version(project: HtmlProject, *, title: str, html: str, teaching_steps: list[str], interactive: bool = False) -> HtmlVersion:
    # 版本主键用 uuid（S4）：每次生成都是独立不可预测的版本实体，避免顺序号被猜解，
    # 也保证「重新生成」产生新版本而不会覆盖已审版本的审核态（见 html_service._persist 增量 upsert）。
    version = HtmlVersion(
        version_id=f"ver-{uuid.uuid4().hex[:12]}",
        title=title,
        html=prepare_interactive_html(html) if interactive else sanitize_html(html),
        teaching_steps=list(teaching_steps),
    )
    project.versions.append(version)
    project.current_version_id = version.version_id
    return version


def restore_version(project: HtmlProject, version_id: str) -> None:
    if not any(version.version_id == version_id for version in project.versions):
        raise LookupError("HTML version not found")
    project.current_version_id = version_id


def current_version(project: HtmlProject) -> HtmlVersion:
    if project.current_version_id is None:
        raise LookupError("HTML project has no version")
    return next(version for version in project.versions if version.version_id == project.current_version_id)


def download_html(project: HtmlProject) -> str:
    return current_version(project).html


def download_zip(project: HtmlProject) -> bytes:
    version = current_version(project)
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        archive.writestr("index.html", version.html)
        archive.writestr("teaching-steps.txt", "\n".join(version.teaching_steps))
    return buffer.getvalue()
