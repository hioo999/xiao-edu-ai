"""一次性修复：把示例作品的线上 404 预览地址改成本地静态路径。

背景（2026-11-07 核查）：
- ``creative_assets`` 中 8 件导入案例的 ``preview_url`` 指向
  ``https://shaoer.seaai.com.cn/imported/...``，实测 7 件返回 404。
- 其中 4 件的静态文件已在 ``apps/web/public/imported/``（且已被
  ``docker-compose.yml`` 以只读卷挂进 web 容器），只需把 DB 里的地址改成同源相对路径。
- 另外 3 件的源文件是 ``var/work-artifacts/*.zip``，解压后合计约 1.1 GB，
  不适合进 git。本脚本只提取**最小可运行子集**：
    * 水浒外传：``index.html`` 自包含（图片 base64 内联），6.3 MB
    * 古诗文旅行：``dist/古诗文旅行-标准版.html`` 自包含单文件，74 MB
    * 世说新语：完整运行目录（css/js/img/audio），28.5 MB
  三个目标目录都在已挂载的 ``public/imported/web---xiao/`` 下，无需改 compose。

约束：
- 默认 dry-run，必须显式 ``--confirm`` 才解包与写库。
- 纯 ``UPDATE``，按 ``asset_id + 旧 URL`` 双条件命中，幂等且不会误伤已改过的行。
- 解包做 zip-slip 防护，拒绝绝对路径与 ``..``。
- 新增的 3 个目录由 ``.gitignore`` 排除，属部署数据；新环境需重跑本脚本。

用法：
    python scripts/fix_imported_previews.py
    python scripts/fix_imported_previews.py --confirm
"""
from __future__ import annotations

import argparse
import sqlite3
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "apps/web/public/imported"
ARTIFACTS = ROOT / "var/work-artifacts"
DB_PATH = ROOT / "var/platform.db"
HOST = "https://shaoer.seaai.com.cn/imported/"


@dataclass(frozen=True)
class Fix:
    asset_id: str
    title: str
    path: str                 # /imported/ 之后的相对路径
    zip_glob: str = ""        # 非空表示需要从 zip 解包
    mode: str = ""            # single | tree
    entry: str = ""           # single 模式的 zip 内入口文件

    @property
    def old_url(self) -> str:
        return HOST + self.path

    @property
    def new_url(self) -> str:
        return "/imported/" + self.path

    @property
    def target(self) -> Path:
        return PUBLIC / PurePosixPath(self.path)


FIXES = (
    # 4 件：静态文件已在仓库，仅改 DB 地址
    Fix("asset-0cd8dace0305", "玉兔登月记", "asset-0cd8dace0305/玉兔登月记/index.html"),
    Fix("asset-8e6997364625", "web-广西英语-5年级", "web---5/web-广西英语-5年级/index.html"),
    Fix("asset-c02274c26927", "web-AI识别展台-xiao", "web-ai--xiao/web-AI识别展台-xiao/index.html"),
    Fix("asset-21c52372531c", "web-一年级数学-xiao", "web---xiao/web-一年级数学-xiao/index.html"),
    # 3 件：从 zip 解包最小可运行子集
    Fix("asset-f949651bc4b3", "web-水浒外传-xiao", "web---xiao/web-水浒外传-xiao/index.html",
        zip_glob="*水浒外传*", mode="single", entry="web-水浒外传-xiao/index.html"),
    Fix("asset-9ef0f22cf2fe", "web-古诗文旅行-xiao", "web---xiao/web-古诗文旅行-xiao/index.html",
        zip_glob="*古诗文旅行*", mode="single",
        entry="web-古诗文旅行-xiao/dist/古诗文旅行-标准版.html"),
    Fix("asset-0f064c902530", "web-世说新语-xiao", "web---xiao/web-世说新语-xiao/index.html",
        zip_glob="*世说新语*", mode="tree", entry="web-世说新语-xiao/"),
)

# 第 8 件「3D 太阳系」外链实测 200，不在本批修改范围内。


def _safe_relative(name: str) -> PurePosixPath:
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or "\\" in name:
        raise ValueError(f"unsafe zip entry: {name}")
    return path


def extract(fix: Fix, *, confirm: bool) -> list[str]:
    matches = sorted(ARTIFACTS.glob(fix.zip_glob))
    if len(matches) != 1:
        raise RuntimeError(f"{fix.title}: 期望 1 个 zip，实际 {len(matches)} 个：{matches}")
    archive = zipfile.ZipFile(matches[0])
    actions: list[str] = []
    with archive:
        if fix.mode == "single":
            data = archive.read(fix.entry)
            actions.append(f"写出 {fix.target.relative_to(ROOT)} <- {fix.entry} ({len(data) / 1e6:.1f} MB)")
            if confirm:
                fix.target.parent.mkdir(parents=True, exist_ok=True)
                fix.target.write_bytes(data)
        elif fix.mode == "tree":
            prefix = fix.entry
            members = [n for n in archive.namelist()
                       if n.startswith(prefix) and not n.endswith("/")
                       and not PurePosixPath(n).name.startswith(".")]
            destination = fix.target.parent
            for name in members:
                relative = _safe_relative(name).relative_to(PurePosixPath(prefix))
                target = destination / relative
                if confirm:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(archive.read(name))
            total = sum(archive.getinfo(n).file_size for n in members)
            actions.append(f"解出 {len(members)} 个文件到 {destination.relative_to(ROOT)} ({total / 1e6:.1f} MB)")
        else:
            raise ValueError(f"unknown mode: {fix.mode}")
    return actions


def main() -> None:
    parser = argparse.ArgumentParser(description="修复导入案例的 404 预览地址")
    parser.add_argument("--sqlite-path", default=str(DB_PATH))
    parser.add_argument("--confirm", action="store_true", help="实际解包并写库（默认仅 dry-run）")
    args = parser.parse_args()

    with sqlite3.connect(args.sqlite_path) as connection:
        connection.row_factory = sqlite3.Row
        print("[环境] sqlite:", args.sqlite_path, "| public:", PUBLIC)
        print("[修复清单]")
        for fix in FIXES:
            row = connection.execute(
                "select preview_url from creative_assets where asset_id = ?", (fix.asset_id,)
            ).fetchone()
            current = row["preview_url"] if row else "<asset 不存在>"
            status = "待改" if current == fix.old_url else ("已改" if current == fix.new_url else "跳过(地址不符)")
            print(f"  {status:14} {fix.asset_id} {fix.title}")
            print(f"                 新地址 {fix.new_url}")
            if not fix.zip_glob:
                print(f"                 静态文件 {'已存在' if fix.target.exists() else '!! 缺失'}")
        if not args.confirm:
            print("\n[dry-run] 未指定 --confirm，仅预览。加 --confirm 才会解包与写库。")
            return

        print("\n[解包]")
        for fix in FIXES:
            if not fix.zip_glob:
                if not fix.target.exists():
                    raise RuntimeError(f"{fix.title}: 缺少静态文件 {fix.target}")
                continue
            for line in extract(fix, confirm=True):
                print("  " + line)

        print("\n[写库]")
        changed = 0
        for fix in FIXES:
            cursor = connection.execute(
                "update creative_assets set preview_url = ? "
                "where asset_id = ? and preview_url = ?",
                (fix.new_url, fix.asset_id, fix.old_url),
            )
            changed += cursor.rowcount
            print(f"  {fix.asset_id}: 更新 {cursor.rowcount} 行")
        print(f"[OK] 共更新 {changed} 行。")


if __name__ == "__main__":
    main()
