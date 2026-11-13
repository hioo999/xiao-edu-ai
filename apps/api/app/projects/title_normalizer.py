"""把上传文件名提纯成给人看的作品标题。

老师从校外汇入作品时，文件名往往是 ``太阳系小网站_v2_final(1).html`` 这种
机器名的残留；直接当标题上墙，家长在展厅里看到的就是一串版本号与下划线。
本模块是**纯函数、零依赖**的：不碰 IO、不读环境变量，因此可以在 API 进程、
worker 进程、测试里任意调用，结果完全可复现。

两条出口：

* ``normalize_title`` —— 名字本身还能读，返回 ``("太阳系小网站", "filename_clean")``；
* 名字已经无法读（``demo``、``新建文档1``、纯数字），退到兜底命名，返回
  ``(..., "fallback")``，由调用方决定是否落库。
"""

from __future__ import annotations

import re

#: 标题长度上限。超长的文件名基本不是人写的标题，截断后仍需可读。
MAX_TITLE_LENGTH = 40

#: 一眼就是「机器名」的标记，命中即判定不能直接当标题用。
FILENAME_MARKERS = (
    "未命名",
    "新建",
    "untitled",
    "draft",
    "document",
    "img_",
    "dsc_",
    "screenshot",
    "截图",
    "微信图片",
    "copy",
)

#: 相机 / 手机 / 截图工具的默认前缀。必须**保留原始分隔符**再判：
#: ``clean_filename`` 会先把 ``_`` 换成空格，``img_`` / ``dsc_`` 这些标记
#: 清洗之后就永远匹配不上了（P1 回归点）。
CAMERA_PREFIX_PATTERN = re.compile(r"^(?:img|dsc|dscn|pxl|mvimg|scan|screenshot)[\s_\-]", re.IGNORECASE)

#: 纯数字 / 纯数字加空格：日期戳或序号，一律当机器名。
_NUMERIC_ONLY_PATTERN = re.compile(r"[0-9\s]+")

#: 扩展名 → 兜底命名使用的类型词。与 ``asset_routes`` 的 kind 推断保持一致。
_EXTENSION_TYPE_WORDS: dict[str, str] = {
    "html": "网页作品",
    "htm": "网页作品",
    "zip": "网页作品",
    "pdf": "课件",
    "doc": "课件",
    "docx": "课件",
    "ppt": "课件",
    "pptx": "课件",
    "png": "AI 绘画",
    "jpg": "AI 绘画",
    "jpeg": "AI 绘画",
    "webp": "AI 绘画",
    "gif": "AI 绘画",
    "mp3": "音乐作品",
    "wav": "音乐作品",
    "m4a": "音乐作品",
    "mp4": "视频作品",
    "webm": "视频作品",
    "txt": "故事作品",
    "md": "故事作品",
}

DEFAULT_TYPE_WORD = "作品"

#: 版本 / 副本标记。顺序有意义：先删 ``_v2``，再删裸 ``final``。
_VERSION_PATTERNS = (
    r"[_\-\s]*v(?:er)?\.?\s*\d+(?:[._]\d+)*",  # _v2 / -v3 / v1.2
    r"[_\-\s]*final(?:[_\-\s]*\d+)?",  # final / final2
    r"[_\-\s]*(?:最终版|终版|定稿|修改版|修订版|副本|备份)",
    r"[_\-\s]*copy(?:[_\-\s]*\d+)?",
    r"[_\-\s]*bak(?:[_\-\s]*\d+)?",
    r"\s*[\(（]\s*\d{1,3}\s*[\)）]",  # (1) / （2）
)

#: 日期 / 时间戳。``20240101`` 这类 8 位数字既可能是日期也可能是垃圾，一并删。
_DATE_PATTERNS = (
    r"\d{4}\s*[-_年]\s*\d{1,2}\s*[-_月]\s*\d{1,2}\s*日?",
    r"(?:^|[_\-\s])\d{8}[_\-T ]?\d{6}(?:$|[_\-\s])",
    r"(?:^|[_\-\s])\d{8}(?:$|[_\-\s])",
)

#: 教学前缀：``第3课``、``第三章``、``03_``、``(2)``。
_PREFIX_PATTERNS = (
    r"^第\s*[0-9一二三四五六七八九十百零两]+\s*[课章节单元讲篇]",
    r"^\d{1,3}\s*[_\-—–.、)）]\s*",
    r"^[\(（]\s*\d{1,3}\s*[\)）]\s*",
)

_CJK = r"\u3400-\u4dbf\u4e00-\u9fff"
_CJK_RUN = re.compile(f"[{_CJK}]+")
_TRAILING_PUNCTUATION = re.compile(r"^[\s\-—–_.,，。、!！?？;；:：·…]+|[\s\-—–_.,，。、!！?？;；:：·…]+$")


def type_word_for(filename: str) -> str:
    """Returns the human type noun for a file name's extension."""
    extension = _extension_of(filename)
    return _EXTENSION_TYPE_WORDS.get(extension, DEFAULT_TYPE_WORD)


def _extension_of(filename: str) -> str:
    safe_name = _basename(filename)
    return safe_name.rsplit(".", 1)[-1].lower() if "." in safe_name else ""


def _basename(filename: str) -> str:
    """Last path segment of either separator convention."""
    value = (filename or "").replace("\\", "/").strip()
    return value.rsplit("/", 1)[-1].strip()


def _strip_extension(name: str) -> str:
    if "." not in name:
        return name
    stem, _, extension = name.rpartition(".")
    # 只有当「扩展名」看起来像扩展名（字母数字、≤6 位）时才剥，
    # 否则 ``1.5倍速`` 这种标题会被误切成 ``1``。
    if stem and extension and extension.isalnum() and len(extension) <= 6:
        return stem
    return name


def clean_filename(filename: str) -> str:
    """文件名 → 干净标题（不含扩展名、版本号、日期、教学前缀）。

    不做可读性判断，也不做兜底；需要兜底请用 :func:`normalize_title`。
    """
    value = _strip_extension(_basename(filename))
    for pattern in _VERSION_PATTERNS:
        value = re.sub(pattern, " ", value, flags=re.IGNORECASE)
    for pattern in _DATE_PATTERNS:
        value = re.sub(pattern, " ", value)
    for pattern in _PREFIX_PATTERNS:
        value = re.sub(pattern, "", value)
    # 分隔符归一：下划线 / 连字符 / 破折号都变空格，两侧都是中文时删掉空格。
    value = re.sub(r"[_\-—–]+", " ", value)
    value = re.sub(r"\s+", " ", value)
    value = re.sub(f"(?<=[{_CJK}，。！？；：、])\\s+(?=[{_CJK}，。！？；：、])", "", value)
    value = _TRAILING_PUNCTUATION.sub("", value)
    # 最后一道硬约束：任何结果都不得含路径分隔符、下划线、裸版本号。
    value = re.sub(r"[\\/_]", " ", value)
    value = re.sub(r"(?<![A-Za-z0-9])v\d+", " ", value, flags=re.IGNORECASE)
    value = re.sub(r"\s+", " ", value)
    return _TRAILING_PUNCTUATION.sub("", value).strip()


def looks_like_filename(title: str) -> bool:
    """True 表示「这串东西看起来还是文件名，不是给人看的标题」。"""
    value = (title or "").strip()
    if not value:
        return True
    if len(value) <= 3 or len(value) >= MAX_TITLE_LENGTH:
        return True
    # 纯数字 / 数字加空格：日期戳、序号，读不出内容。
    if _NUMERIC_ONLY_PATTERN.fullmatch(value) is not None:
        return True
    # 相机 / 手机 / 截图工具的默认前缀（``IMG 1430``、``DSC 0123``）。
    if CAMERA_PREFIX_PATTERN.match(value) is not None:
        return True
    lowered = value.lower()
    if any(marker in lowered for marker in FILENAME_MARKERS):
        return True
    if re.search(r"doc\d+", lowered):
        return True
    # 纯 ASCII 且没有空格：只可能是英文机器名，命中下列任一特征即判定为文件名。
    if value.isascii() and " " not in value:
        if re.search(r"[_\-]\d", value):
            return True
        if any(word in lowered for word in ("demo", "test", "new")):
            return True
        if re.search(r"game\d+", lowered):
            return True
    # 单个英文单词 / 单个汉字：没有信息量，走兜底。
    if " " not in value and (re.fullmatch(r"[A-Za-z]+", value) is not None or len(value) == 1):
        return True
    return False


def _looks_like_raw_machine_name(raw_stem: str) -> bool:
    """在**清洗之前**用原始文件名（已去扩展名）判一次机器名标记。

    清洗会把 ``IMG_20241106_1430`` 变成 ``IMG 1430``，此时 ``img_`` 标记已经不
    存在了；所以标记必须在原始串上先判。命中即直接走兜底，不再进入清洗流程。
    """
    value = (raw_stem or "").strip()
    if not value:
        return False
    lowered = value.lower()
    if any(marker in lowered for marker in FILENAME_MARKERS):
        return True
    return CAMERA_PREFIX_PATTERN.match(value) is not None


def _keyword_of(cleaned: str) -> str:
    """取最长的一段中文字符当作关键词，``''`` 表示没有可用关键词。

    ``截图`` / ``微信图片`` 这类标记本身不是内容，先剔掉再取关键词，否则
    ``截图_海底世界探秘.png`` 会得到「截图海底世界探秘」这种半机半人的结果。
    """
    value = cleaned or ""
    for marker in FILENAME_MARKERS:
        if marker and not marker.isascii():
            value = value.replace(marker, " ")
    runs = [run for run in _CJK_RUN.findall(value) if len(run) >= 2]
    if not runs:
        return ""
    return max(runs, key=len)[:12]


def _sequence_number(filename: str) -> int:
    """由文件名派生的两位数序号（10-99），保证同名文件每次结果一致。"""
    import hashlib

    digest = hashlib.sha1(filename.encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % 90 + 10


def fallback_title(filename: str) -> str:
    """读不出标题时的兜底命名：``类型词 · 关键词`` / ``类型词 NN`` / ``未命名类型词``。"""
    type_word = type_word_for(filename)
    cleaned = clean_filename(filename)
    keyword = _keyword_of(cleaned)
    if keyword:
        return f"{type_word} · {keyword}"
    if cleaned and any(character.isalnum() for character in cleaned):
        return f"{type_word} {_sequence_number(filename):02d}"
    return f"未命名{type_word}"


def normalize_title(filename: str) -> tuple[str, str]:
    """把文件名提纯成标题，返回 ``(title, title_source)``。

    ``title_source`` 取值：

    * ``filename_clean`` —— 文件名本身就能读，只是清了噪声；
    * ``fallback`` —— 文件名不可读，用了兜底命名。
    """
    # 先看原始文件名（未清洗）：``IMG_20241106_1430.jpg`` 里的 ``IMG_`` 会被
    # 清洗成空格，再判就晚了。命中标记直接兜底，不进清洗流程。
    if _looks_like_raw_machine_name(_strip_extension(_basename(filename))):
        return _clip(fallback_title(filename)), "fallback"
    cleaned = clean_filename(filename)
    if not looks_like_filename(cleaned):
        return _clip(cleaned), "filename_clean"
    return _clip(fallback_title(filename)), "fallback"


def _clip(title: str) -> str:
    value = (title or "").strip()
    if len(value) <= MAX_TITLE_LENGTH:
        return value
    return value[:MAX_TITLE_LENGTH].strip()
