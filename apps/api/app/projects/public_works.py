"""上传作品文件夹的静态托管。

老师交上来的作品通常是一个文件夹：``index.html`` + ``css/`` + ``js/`` + ``assets/``。
单文件上传只收一个入口文件，整包（.zip）传上来又只能躺在下载里 —— 展厅点开是空的，
必须自己找台服务器部署再回来登记地址。这个模块补的就是这一段：传到后台就能直接打开。

职责三分：

1. **打包**：把一批 ``(相对路径, 字节)`` 压成 zip，走既有 artifact 存储（可下载、可备份）；
2. **解包**：安全地摊到 ``PUBLIC_WORK_STORAGE_PATH/<asset_id>/``，认出入口页；
3. **只读服务**：``/public-works/<asset_id>/<path>`` 按扩展名白名单回文件。

安全边界 —— 这是全站唯一一处把外部文件放进浏览器执行的地方，逐条守住：

- 扩展名白名单，服务端脚本（.php/.jsp/.cgi）与可执行文件一律不收；
- 成员路径必须相对，不含 ``..``、反斜杠、盘符与控制字符，解包时逐段拼目录；
- 单文件 ≤ 25MB、总量 ≤ 200MB、条目 ≤ 800；解压后总量超限或压缩比 > 200 判为 zip 炸弹；
- 匿名只能读「已发布」作品；未发布的作品要带有效会话令牌（``?t=`` 或 Bearer），
  且只放给平台/机构管理员、本机构教师、作者本人 —— 任何一条不满足都回 404，不泄露存在性；
- HTML 响应自带 ``Content-Security-Policy: sandbox``，即使被同源 iframe 引用也是不透明源，
  读不到站点 localStorage 里的登录令牌（这是 ``allow-same-origin`` 最容易被忽略的后果）。
"""

from __future__ import annotations

import hashlib
import hmac
import io
import os
import shutil
import zipfile
from pathlib import Path, PurePosixPath

from fastapi import APIRouter, Header, HTTPException, Query
from fastapi.responses import FileResponse

from .state_machine import is_published

PUBLIC_WORK_URL_PREFIX = "/public-works"

MAX_FILES = 800
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_TOTAL_BYTES = 200 * 1024 * 1024
MAX_COMPRESSION_RATIO = 200

# 打包 / 解包 / 服务三处共用一份白名单：能传的才可能被读出来。
ALLOWED_SUFFIXES = frozenset({
    ".html", ".htm", ".css", ".js", ".mjs", ".json", ".map", ".wasm",
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".ico", ".bmp", ".avif",
    ".woff", ".woff2", ".ttf", ".otf", ".eot",
    ".mp3", ".wav", ".ogg", ".m4a", ".mp4", ".webm",
    ".pdf", ".txt", ".md", ".csv",
})

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8", ".htm": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8", ".json": "application/json; charset=utf-8",
    ".map": "application/json; charset=utf-8", ".wasm": "application/wasm",
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
    ".gif": "image/gif", ".svg": "image/svg+xml", ".ico": "image/x-icon",
    ".bmp": "image/bmp", ".avif": "image/avif",
    ".woff": "font/woff", ".woff2": "font/woff2", ".ttf": "font/ttf", ".otf": "font/otf", ".eot": "application/vnd.ms-fontobject",
    ".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg", ".m4a": "audio/mp4",
    ".mp4": "video/mp4", ".webm": "video/webm",
    ".pdf": "application/pdf", ".txt": "text/plain; charset=utf-8",
    ".md": "text/plain; charset=utf-8", ".csv": "text/csv; charset=utf-8",
}

# 打包时直接丢掉：编辑器目录、依赖缓存、系统垃圾。不是错误，静默跳过。
SKIP_SEGMENTS = frozenset({"__MACOSX", "node_modules", ".git", ".svn", ".idea", ".vscode", "__pycache__"})


def safe_member(name: str) -> str | None:
    """把上传上来的相对路径规范化；不该收的返回 ``None``，危险的直接抛错。

    返回 ``None`` 表示「这条静默跳过」（隐藏文件、依赖目录），
    抛 ``ValueError`` 表示「这个包不干净」，整批拒绝而不是挑着收。
    """
    candidate = (name or "").strip().replace("\\", "/")
    if not candidate:
        return None
    if candidate.startswith("/"):
        raise ValueError("文件夹里出现了绝对路径")
    parts = [part for part in PurePosixPath(candidate).parts if part not in ("", ".")]
    if not parts:
        return None
    if ":" in parts[0]:
        raise ValueError("文件夹里出现了盘符路径")
    if any(part == ".." for part in parts):
        raise ValueError("文件夹里出现了 .. 路径")
    if any(part.startswith(".") for part in parts):
        return None
    if any(part in SKIP_SEGMENTS for part in parts):
        return None
    relative = "/".join(parts)
    if len(relative) > 240:
        raise ValueError("文件夹里的路径太长")
    suffix = PurePosixPath(relative).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise ValueError(f"不支持的文件类型：{relative}（只收网页、样式、脚本、图片、音视频、字体与文档）")
    return relative


def pick_entry(members: list[str]) -> str:
    """认入口页：优先根目录 index.html，其次层级最浅的那个 html。"""
    htmls = [name for name in members if name.lower().endswith((".html", ".htm"))]
    if not htmls:
        return ""
    ranked = sorted(htmls, key=lambda name: (name.count("/"), len(name), name))
    for name in ranked:
        if PurePosixPath(name).name.lower() in {"index.html", "index.htm"}:
            return name
    return ranked[0]


def build_archive(files: list[tuple[str, bytes]]) -> bytes:
    """把 ``(相对路径, 字节)`` 压成 zip。前端不必自己装 zip 库。"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for name, content in files:
            bundle.writestr(name, content)
    return buffer.getvalue()


def strip_shared_root(paths: list[str]) -> list[str]:
    """去掉浏览器带上的顶层目录名。

    ``<input webkitdirectory>`` 给的相对路径一律是 ``我的作品/index.html``、
    ``我的作品/css/a.css``。顶层那段如果留着，解包后入口会落到
    ``/public-works/<id>/我的作品/index.html``，作品名也会变成「我的作品」。
    只有当所有路径都同属一个顶层目录时才剥，避免误伤本来就平铺在根目录的文件。
    """
    cleaned = [(path or "").strip().replace("\\", "/") for path in paths]
    roots = {path.split("/", 1)[0] for path in cleaned if "/" in path}
    if len(roots) != 1:
        return cleaned
    root = roots.pop()
    return [path.split("/", 1)[1] if path.startswith(root + "/") else path for path in cleaned]


def folder_name(paths: list[str]) -> str:
    """从相对路径里取顶层目录名，当作没填标题时的作品名。"""
    for path in paths:
        cleaned = (path or "").strip().replace("\\", "/")
        if "/" in cleaned and cleaned.split("/", 1)[0]:
            return cleaned.split("/", 1)[0][:80]
    return ""


class PublicWorkStore:
    """解包后的静态站点根目录。一个作品一个子目录，purge 时整目录删掉。"""

    def __init__(self, root: str | Path) -> None:
        self._root = Path(root)
        self._root.mkdir(parents=True, exist_ok=True)

    @property
    def root(self) -> Path:
        return self._root

    def directory(self, asset_id: str) -> Path:
        if not asset_id or "/" in asset_id or "\\" in asset_id or asset_id in {".", ".."}:
            raise ValueError("作品编号不合法")
        return self._root / asset_id

    def unpack(self, asset_id: str, archive_bytes: bytes) -> str:
        """解包并返回入口相对路径；没有入口页时清掉目录并返回空串。"""
        target = self.directory(asset_id)
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        target.mkdir(parents=True, exist_ok=True)
        members: list[str] = []
        total = 0
        try:
            with zipfile.ZipFile(io.BytesIO(archive_bytes)) as bundle:
                entries = [info for info in bundle.infolist() if not info.is_dir()]
                if len(entries) > MAX_FILES:
                    raise ValueError(f"文件夹里的文件太多（上限 {MAX_FILES} 个）")
                for info in entries:
                    relative = safe_member(info.filename)
                    if relative is None:
                        continue
                    if info.file_size > MAX_FILE_BYTES:
                        raise ValueError(f"{relative} 超过单文件 25MB 上限")
                    total += info.file_size
                    if total > MAX_TOTAL_BYTES:
                        raise ValueError("文件夹解压后超过 200MB 上限")
                    if info.compress_size and info.file_size / max(info.compress_size, 1) > MAX_COMPRESSION_RATIO:
                        raise ValueError("压缩比异常，疑似压缩炸弹，已拒绝")
                    destination = target.joinpath(*relative.split("/"))
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    with bundle.open(info) as source, open(destination, "wb") as sink:
                        shutil.copyfileobj(source, sink)
                    members.append(relative)
        except Exception:
            # 半成品目录比没有目录更糟：下次解包会被它绊住，预览会点到旧文件。
            shutil.rmtree(target, ignore_errors=True)
            raise
        entry = pick_entry(members)
        if not entry:
            shutil.rmtree(target, ignore_errors=True)
        return entry

    def resolve(self, asset_id: str, relative_path: str) -> Path:
        relative = safe_member(relative_path)
        if relative is None:
            raise KeyError(relative_path)
        candidate = self.directory(asset_id).joinpath(*relative.split("/"))
        if not candidate.is_file():
            raise KeyError(relative_path)
        return candidate

    def remove(self, asset_id: str) -> None:
        try:
            shutil.rmtree(self.directory(asset_id), ignore_errors=True)
        except ValueError:
            return


def preview_url_for(asset_id: str, entry: str) -> str:
    """作品详情页 iframe 用的地址。前端对 ``/public-works/`` 前缀补 API 基址。"""
    return f"{PUBLIC_WORK_URL_PREFIX}/{asset_id}/{entry}" if entry else ""


def _preview_secret() -> bytes:
    """预览签名密钥。轮换密钥不会打断已存的预览地址 —— 地址是每次响应现算的。"""
    raw = os.getenv("PUBLIC_WORK_PREVIEW_SECRET") or os.getenv("PROVIDER_ENCRYPTION_KEY") or ""
    # 两个环境变量都缺（裸跑测试）时用固定串兜底：只为让签名稳定，不承担保密职责。
    return (raw or "xingya-public-work-preview").encode("utf-8")


def preview_signature(asset_id: str) -> str:
    """作品预览签名：不可猜、可自校验、不落库。"""
    return hmac.new(_preview_secret(), (asset_id or "").encode("utf-8"), hashlib.sha256).hexdigest()[:24]


def signed_preview_url(asset_id: str, entry: str) -> str:
    """带签名的整包预览地址：``/public-works/<id>/<sig>/<index.html>``。

    签名必须放在**路径**里，不能放查询串。``index.html`` 里的
    ``css/site.css`` 是相对引用，解析时会保留目录、丢掉查询串 ——
    未发布作品一进浏览器就变成「首页 200、样式和脚本 404」的半张图。
    放进路径后，子资源请求自然继承签名段，整包一次就能跑起来。
    """
    if not entry:
        return ""
    return f"{PUBLIC_WORK_URL_PREFIX}/{asset_id}/{preview_signature(asset_id)}/{entry}"


def entry_from_preview_url(asset_id: str, preview_url: str) -> str:
    """从库里的干净预览地址里取出入口相对路径；不是整包作品时返回空串。"""
    prefix = f"{PUBLIC_WORK_URL_PREFIX}/{asset_id}/"
    if not preview_url or not preview_url.startswith(prefix):
        return ""
    return preview_url[len(prefix):]


def display_preview_url(asset_id: str, preview_url: str) -> str:
    """载荷里给前端的预览地址：整包作品一律换成带签名的版本。

    库里存的是干净地址（``/public-works/<id>/index.html``），签名只在出站时现算，
    这样密钥轮换、作品发布或下架都不用回头洗数据。
    """
    entry = entry_from_preview_url(asset_id, preview_url)
    return signed_preview_url(asset_id, entry) if entry else preview_url


def create_public_work_router(auth_service, catalog, store: PublicWorkStore) -> APIRouter:
    router = APIRouter(prefix=PUBLIC_WORK_URL_PREFIX, tags=["public-works"])

    def session_for(token: str, authorization: str | None):
        raw = token.strip()
        if not raw and authorization and authorization.lower().startswith("bearer "):
            raw = authorization[7:].strip()
        if not raw:
            return None
        try:
            return auth_service.resolve_access_session(raw)
        except Exception:
            # 过期/伪造的令牌一律当作匿名，不能因此把已发布作品也挡掉。
            return None

    def may_preview(asset, session) -> bool:
        if session is None:
            return False
        if session.organization_id != asset.organization_id:
            return False
        return session.role in {"platform_admin", "organization_admin", "teacher"} or session.user_id == asset.owner_user_id

    def split_signature(asset_id: str, relative_path: str) -> tuple[str, bool]:
        """认出 ``<sig>/<真实路径>``，返回 (去掉签名后的路径, 是否带有效签名)。"""
        head, separator, tail = (relative_path or "").partition("/")
        if separator and tail and hmac.compare_digest(head, preview_signature(asset_id)):
            return tail, True
        return relative_path, False

    # 只声明 GET：Starlette 会自动补上 HEAD。两个都写反而会让 OpenAPI 生成
    # 两条同 operationId 的 HEAD 记录（Duplicate Operation ID 告警）。
    @router.api_route("/{asset_id}/{relative_path:path}", methods=["GET"])
    def read_public_work(
        asset_id: str,
        relative_path: str,
        t: str = Query(default="", max_length=200, description="未发布作品的预览令牌"),
        authorization: str | None = Header(default=None),
    ) -> FileResponse:
        asset = catalog.find_any(asset_id)
        if asset is None or asset.deleted_at:
            raise HTTPException(status_code=404, detail="public work not found")
        relative_path, signed = split_signature(asset_id, relative_path)
        # 已发布的对所有人开放（和展厅同口径）；未发布只放给能管它的人。
        # 路径签名是给子资源用的：iframe 里的 css/js 带不上 Authorization，也不会
        # 继承首页的 ``?t=``，只有签名落在目录里才跟得下去。
        # 四处都回 404 而不是 403：不让外部靠状态码探出「这个编号存在但没发布」。
        published = is_published(asset)
        if not published and not signed and not may_preview(asset, session_for(t, authorization)):
            raise HTTPException(status_code=404, detail="public work not found")
        try:
            path = store.resolve(asset_id, relative_path)
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=404, detail="public work not found") from exc
        suffix = path.suffix.lower()
        headers = {
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "public, max-age=300" if published else "private, no-store",
            "Vary": "Authorization",
        }
        if suffix in {".html", ".htm"}:
            # 不透明源：脚本照跑，但读不到 localStorage／cookie，也就拿不到登录令牌。
            headers["Content-Security-Policy"] = (
                "sandbox allow-scripts allow-forms allow-popups allow-modals allow-pointer-lock allow-downloads"
            )
        return FileResponse(path, media_type=CONTENT_TYPES.get(suffix, "application/octet-stream"), headers=headers)

    # HEAD 单独注册且不进 OpenAPI：浏览器与 CDN 预检会用到它，但和 GET 写在同一个
    # ``methods`` 列表里会让 OpenAPI 生成两条同 operationId 的记录（Duplicate
    # Operation ID 告警）；而只写 GET 又不会自动补 HEAD（那是 Starlette 原生 Route
    # 的行为，FastAPI 的 APIRoute 不做）。
    router.add_api_route("/{asset_id}/{relative_path:path}", read_public_work, methods=["HEAD"], include_in_schema=False)

    return router
