"""把上传文件名提纯成给人看的作品标题。

老师从校外汇入作品时，文件名往往是 ``太阳系小网站_v2_final(1).html`` 这种
机器名的残留；直接当标题上墙，家长在展厅里看到的就是一串版本号与下划线。
本模块是**纯函数、零依赖**的：不碰 IO、不读环境变量，因此可以在 API 进程、
worker 进程、测试里任意调用，结果完全可复现。

两条出口：

* ``normalize_title`` —— 名字本身还能读，返回 ``("太阳系小网站", "filename_clean")``；
* 名字已经无法读（``demo``、``新建文档1``、纯数字、**中转来的创作指令**），退到兜底
  命名，返回 ``(..., "fallback")``，由调用方决定是否落库；``fallback`` 的作品再由
  富化 worker 用 AI 起一个真标题（见 ``enrichment/service.py::_maybe_generate_title``）。

第三类出口是 2026-11 线上库暴露出来的：老师把「生成时发给助手的一句话」直接存成了
作品标题（``做一个魔法书首页，点击按钮后出现会发光的咒语卡片。``），它既不是文件名
也不是标题，:func:`looks_like_creation_prompt` 负责识别。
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
    # 技术后缀：``木兰诗-离线单文件`` → ``木兰诗``。只认「在结尾」的写法，
    # 否则 ``离线版小游戏`` 这种把词放在开头的真标题会被吃掉。
    r"[_\-\s]*(?:离线单文件|单文件版|离线版)\s*$",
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


#: 汇入时文件名里混着的**英文占位词**：它们不含任何内容，只是平台或导出工具的痕迹。
#: 只做全词删除（前后不能紧挨字母数字），否则 ``news`` 里的 ``new``、``indexes`` 里的
#: ``index`` 会被误伤。
LATIN_NOISE_WORDS = (
    "web", "html", "htm", "h5", "site", "website", "demo", "test",
    "new", "copy", "final", "tmp", "temp", "src", "index",
)

_LATIN_NOISE_PATTERN = re.compile(
    r"(?<![A-Za-z0-9])(?:" + "|".join(LATIN_NOISE_WORDS) + r")(?![A-Za-z0-9])",
    re.IGNORECASE,
)

#: 尾部「空格 + 全小写英文词」：作者拼音或班级缩写尾缀（``web-世说新语-xiao`` → ``xiao``）。
#: 只认全小写 2–8 个字母，且只删一次——``AI`` / ``3D`` 这类大写词必须留着。
_TRAILING_LATIN_SUFFIX = re.compile(r"\s+[a-z]{2,8}$")

#: 创作 / 交互动词。出现这些词说明这串字是「发给助手的一句话」，不是标题。
CREATION_VERBS = (
    "点击", "弹出", "帮我", "帮我想", "做一个", "做一件", "写一篇", "写一个",
    "画一张", "画一幅", "生成一个", "做成", "我要", "给我", "继续",
)

#: 指令式**开头**：这类串可能短到「继续完成」四个字，靠 :data:`CREATION_VERBS` 的
#: 长度阈值（≥10 字）永远兜不住，必须单独按开头判。
INSTRUCTION_PREFIXES = (
    "继续", "帮我", "给我", "我要", "做成", "做一个", "做一件",
    "写一篇", "写一个", "画一张", "画一幅", "生成一个",
)

#: 中转指令的固定前缀：助手对话被当成需求原句存了下来。
#: 命中后 :func:`clean_filename` 会**先剥掉前缀再清洗**，否则「我的妈妈」这种真主题
#: 会连着前缀一起塌成「未命名作品」。
_DIALOGUE_PREFIX_PATTERN = re.compile(r"^(?:AI\s*对话\s*[:：]\s*)+", re.IGNORECASE)

#: 平台自己写死的占位标题：``image 创作作品`` / ``video 创作作品``。
#: 它既不是文件名（没有机器名标记、长度合法），清洗也不会掉字，所以必须单独认。
#: 组里捕获的是 kind 短名，兜底命名据此推回类型词（``image`` → ``绘画``）。
_PLATFORM_FALLBACK_PATTERN = re.compile(
    r"^(image|video|audio|text|webpage|document)\s*创作作品$", re.IGNORECASE
)

#: kind 短名 → 类型词。只用于平台占位标题的兜底出口。
_PLATFORM_TYPE_WORDS = {
    "image": "AI 绘画",
    "video": "视频作品",
    "audio": "音乐作品",
    "text": "故事作品",
    "webpage": "网页作品",
    "document": "课件",
}

#: 中文句读：标题里不会这么用标点。
_SENTENCE_PUNCTUATION = "，、；！？…"

#: 零信息量的版本词。关键词等于它时按「没有关键词」处理，不再拼成「作品 · 第一版」。
VERSION_WORD_PATTERN = re.compile(
    r"^第\s*[一二三四五六七八九十0-9]+\s*版$|^(?:初稿|终稿|定稿|修改|新版|旧版|终版)$"
)

#: 所有「类型词」——扩展名能推出来的那些，加上兜底的「作品」。
_KNOWN_TYPE_WORDS = tuple(sorted({*_EXTENSION_TYPE_WORDS.values(), DEFAULT_TYPE_WORD}, key=len, reverse=True))

#: 兜底**出口**用的类型词映射：``AI 绘画`` 里面的「AI」在标题里很扎眼（简介与标题
#: 都明令禁用该词），兜底出口统一缩成「绘画」——``未命名AI 绘画`` → ``未命名绘画``。
FALLBACK_TYPE_WORDS = {"AI 绘画": "绘画"}

#: 兜底出口可能产出的全部类型词（含映射后的），幂等判定与形状判定都用它。
_FALLBACK_TYPE_WORDS = tuple(
    sorted({*_KNOWN_TYPE_WORDS, *FALLBACK_TYPE_WORDS.values()}, key=len, reverse=True)
)

#: 只有品类意义的词：它们不是内容，拼进标题等于自说自话。
_CATEGORY_ONLY_KEYWORDS = frozenset(
    {
        *_KNOWN_TYPE_WORDS,
        "网页", "课件", "绘画", "音乐", "视频", "故事", "课程", "报告", "图片", "文档",
        # 平台占位标题去掉前缀后剩下的部分（``image 创作作品`` → ``创作作品``）
        "创作", "创作作品",
    }
)

#: 兜底命名的形状：``类型词 · 关键词``。
_FALLBACK_SHAPE_PATTERN = re.compile(
    r"^(?:" + "|".join(_FALLBACK_TYPE_WORDS) + r")\s*·\s*(.+)$"
)

#: 旧兜底命名的形状：``{类型词} {两位数序号}``（``作品 87`` / ``网页作品 05``）。
_LEGACY_SERIAL_PATTERN = re.compile(
    r"^(?:" + "|".join(_FALLBACK_TYPE_WORDS) + r")\s+\d{1,3}$"
)


def fallback_type_word(type_word: str) -> str:
    """兜底出口的类型词：``AI 绘画`` → ``绘画``，其余原样返回。"""
    return FALLBACK_TYPE_WORDS.get((type_word or "").strip(), type_word)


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
    # 只有当「扩展名」看起来像扩展名（**ASCII** 字母数字、≤6 位）时才剥，
    # 否则 ``1.5倍速`` 这种标题会被误切成 ``1``——``str.isalnum()`` 对汉字也返回
    # True，所以必须再判一次 ``isascii()``。
    if stem and extension and extension.isascii() and extension.isalnum() and len(extension) <= 6:
        return stem
    return name


def _strip_latin_noise(value: str) -> str:
    """剥掉中文标题里混着的英文占位词与拼音尾缀。

    只在**结果含中文**时生效：``tower defense`` / ``snake game`` / ``pride and
    prejudice`` 是孩子自己起的英文名，一个词都不能动；而 ``web 世说新语 xiao``
    里的 ``web`` 与 ``xiao`` 只是导出工具和作者拼音的残渣。

    Args:
        value: 已经过分隔符归一与中文空格合并的中间结果。

    Returns:
        剥完噪声的串；若剥完一个汉字都不剩，说明命中的词本身就是内容，返回原串。
    """
    if _CJK_RUN.search(value) is None:
        return value
    stripped = re.sub(r"\s+", " ", _LATIN_NOISE_PATTERN.sub(" ", value)).strip()
    if _CJK_RUN.search(stripped) is None:
        return value
    return _TRAILING_LATIN_SUFFIX.sub("", stripped)


def clean_filename(filename: str) -> str:
    """文件名 → 干净标题（不含扩展名、版本号、日期、教学前缀、拉丁噪声）。

    不做可读性判断，也不做兜底；需要兜底请用 :func:`normalize_title`。
    """
    value = _strip_extension(_basename(filename))
    # 中转对话前缀先剥掉再清洗：``AI 对话：帮我写一篇主题“我的妈妈”作文`` 里的
    # 「我的妈妈」是真主题，不能连前缀一起扔。
    value = _DIALOGUE_PREFIX_PATTERN.sub("", value)
    for pattern in _VERSION_PATTERNS:
        value = re.sub(pattern, " ", value, flags=re.IGNORECASE)
    for pattern in _DATE_PATTERNS:
        value = re.sub(pattern, " ", value)
    for pattern in _PREFIX_PATTERNS:
        value = re.sub(pattern, "", value)
    # 分隔符归一：中文之间的下划线 / 连字符本来代表分段，改成中点保留分段信息；
    # 其余分隔符变空格，两侧都是中文时再删掉空格。
    value = re.sub(rf"(?<=[{_CJK}])\s*[_\-—–]\s*(?=[{_CJK}])", "·", value)
    value = re.sub(r"[_\-—–]+", " ", value)
    value = re.sub(r"\s+", " ", value)
    value = re.sub(f"(?<=[{_CJK}，。！？；：、])\\s+(?=[{_CJK}，。！？；：、])", "", value)
    value = _strip_latin_noise(value)
    value = _TRAILING_PUNCTUATION.sub("", value)
    # 最后一道硬约束：任何结果都不得含路径分隔符、下划线、裸版本号。
    value = re.sub(r"[\\/_]", " ", value)
    value = re.sub(r"(?<![A-Za-z0-9])v\d+", " ", value, flags=re.IGNORECASE)
    value = re.sub(r"\s+", " ", value)
    return _TRAILING_PUNCTUATION.sub("", value).strip()


def looks_like_creation_prompt(text: str) -> bool:
    """True 表示「这串字是发给助手的一句指令」，不能当标题用。

    线上真实案例：``做一个魔法书首页，点击按钮后出现会发光的咒语卡片。`` 被当成了
    作品标题，展厅里家长看到的就是一句需求原话。四条判据：

    1. 以 ``AI 对话：`` 开头 —— 中转对话被整体存了下来；
    2. 以指令式动词开头 —— 即使短到「继续完成」四个字也要判；
    3. 含句号 —— 标题不用句号；
    4. 长度 ≥ 10 且含中文句读，或长度 ≥ 10 且含创作 / 交互动词。

    Args:
        text: 待判定的串（通常是清洗后的标题候选）。

    Returns:
        是否为创作指令。
    """
    value = (text or "").strip()
    if not value:
        return False
    if _DIALOGUE_PREFIX_PATTERN.match(value):
        return True
    if value.startswith(INSTRUCTION_PREFIXES):
        return True
    if "。" in value:
        return True
    if len(value) < 10:
        return False
    if any(character in value for character in _SENTENCE_PUNCTUATION):
        return True
    return any(verb in value for verb in CREATION_VERBS)


def looks_like_filename(title: str) -> bool:
    """True 表示「这串东西看起来还是文件名，不是给人看的标题」。"""
    value = (title or "").strip()
    if not value:
        return True
    if len(value) <= 2 or len(value) >= MAX_TITLE_LENGTH:
        # 两个及以下：``AI`` / ``树`` / 纯字母缩写，读不出内容。
        # 三个汉字是合法标题（``木兰诗`` → 去掉「-离线单文件」后正好三个字），
        # 不能按「太短」判死，否则好标题会被自己的清洗结果误伤。
        return True
    # 平台自己写死的占位标题（``image 创作作品``）：既不是文件名也不是标题，
    # 但必须判成「要改」，否则回填脚本会因为 clean_filename 没变化而跳过它。
    if _PLATFORM_FALLBACK_PATTERN.match(value) is not None:
        return True
    # 只剩一个版本词（``第一版`` / ``终稿``）：没有信息量，等于没起名。
    if VERSION_WORD_PATTERN.match(value) is not None:
        return True
    # 旧兜底命名（``作品 87``）：序号是机器拼的，不是内容；判定侧也必须认，
    # 否则回填脚本会因为它「清洗前后没变化」而永远跳过这一行。
    if _LEGACY_SERIAL_PATTERN.match(value) is not None:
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


#: 引号对：引号里的内容往往才是作品名（``帮我写一篇主题“我的妈妈”作文``）。
_QUOTE_PAIRS = (("「", "」"), ("“", "”"), ("‘", "’"), ("『", "』"))


def _quoted_keyword(value: str) -> str:
    """取第一段成对引号里的内容，取不到返回 ``''``。"""
    for opening, closing in _QUOTE_PAIRS:
        start = value.find(opening)
        if start < 0:
            continue
        end = value.find(closing, start + 1)
        if end < 0:
            continue
        candidate = value[start + 1:end].strip()
        if len(candidate) >= 2:
            return candidate[:12]
    return ""


def _keyword_of(cleaned: str) -> str:
    """取关键词：**引号内优先**，取不到再退回「最长的一段中文」。

    ``截图`` / ``微信图片`` 这类标记本身不是内容，先剔掉再取关键词，否则
    ``截图_海底世界探秘.png`` 会得到「截图海底世界探秘」这种半机半人的结果。

    引号优先是为了救 ``AI 对话：帮我写一篇主题“我的妈妈”作文`` 这类作品：前缀剥掉
    之后整串仍像指令，但「我的妈妈」是货真价实的主题，最长中文片段反而是「帮我写一篇
    主题」，取它就把真主题丢了。
    """
    value = cleaned or ""
    quoted = _quoted_keyword(value)
    if quoted:
        return quoted
    for marker in FILENAME_MARKERS:
        if marker and not marker.isascii():
            value = value.replace(marker, " ")
    runs = [run for run in _CJK_RUN.findall(value) if len(run) >= 2]
    if not runs:
        return ""
    return max(runs, key=len)[:12]


def _keyword_is_informative(keyword: str) -> bool:
    """关键词是否值得拼进兜底标题里。

    「第一版」「第二版」这类版本词、以及「继续完成」「帮我写一篇主题」这类指令残片，
    对家长都是零信息量：拼成「作品 · 第一版」「作品 · 继续完成」只会比「未命名作品」
    更难看。这类一律按「没有关键词」处理，交给 AI 标题去救。

    品类词同样不算信息量：``未命名网页作品`` 剥掉「未命名」后只剩「网页作品」，再拼成
    「网页作品 · 网页作品」就是纯粹的自说自话。
    """
    if not keyword:
        return False
    if VERSION_WORD_PATTERN.match(keyword) is not None:
        return False
    if keyword in _CATEGORY_ONLY_KEYWORDS:
        return False
    return not looks_like_creation_prompt(keyword)


def _untitled_title(cleaned: str, type_word: str) -> str:
    """拼「未命名类型词」；已经是这个形状时原样返回。

    幂等性要求：``normalize_title`` 对自己产出的兜底标题必须保持不变。否则回填脚本
    第二次跑会把「未命名网页作品」改成「未命名作品」（标题里没有扩展名，类型词推不出
    来），一件作品的标题被自己的清洗逻辑反复改写。``未命名绘画`` 这种「映射后的类型词」
    同样要认，否则第二遍会退化成「未命名作品」。
    """
    value = (cleaned or "").strip()
    if value.startswith("未命名") and value[len("未命名"):] in _FALLBACK_TYPE_WORDS:
        return value
    return f"未命名{type_word}"


def _is_stale_fallback(value: str) -> bool:
    """这个串是不是**旧兜底命名**，需要按新规则重算一遍。

    两种形状：

    * ``类型词 · 关键词`` —— 关键词是版本词 / 指令残片 / 品类词时重算
      （「作品 · 第一版」→「未命名作品」）；带真关键词的必须原样保留（幂等），
      所以「绘画 · 海底世界探秘」不动。
    * ``类型词 序号`` —— 上一版会拼随机序号（「作品 87」「网页作品 05」）。
      生成侧已经不再产出，但**判定侧**也要认，否则存量里已经叫「作品 87」的行
      永远不会被挑出来。
    """
    text = (value or "").strip()
    if _LEGACY_SERIAL_PATTERN.match(text) is not None:
        return True
    matched = _FALLBACK_SHAPE_PATTERN.match(text)
    if matched is None:
        return False
    return not _keyword_is_informative(matched.group(1).strip())


def fallback_title(filename: str) -> str:
    """读不出标题时的兜底命名：``类型词 · 关键词`` / ``未命名类型词``。

    只有两个出口，**不再带随机序号**：序号（「作品 87」）对家长毫无意义，还会在后续
    的模板句里被当成「主题词」再引用一次。真需要标题的作品由富化 worker 用 AI 起名。

    类型词走 :func:`fallback_type_word` 映射（``AI 绘画`` → ``绘画``）；平台占位标题
    （``image 创作作品``）从占位名里的 kind 短名反推类型词，得到「未命名绘画」而不是
    笼统的「未命名作品」。
    """
    cleaned = clean_filename(filename)
    platform = _PLATFORM_FALLBACK_PATTERN.match(cleaned)
    if platform is not None:
        type_word = fallback_type_word(_PLATFORM_TYPE_WORDS.get(platform.group(1).lower(), type_word_for(filename)))
    else:
        type_word = fallback_type_word(type_word_for(filename))
    keyword = _keyword_of(cleaned)
    if _keyword_is_informative(keyword):
        return f"{type_word} · {keyword}"
    return _untitled_title(cleaned, type_word)


def normalize_title(filename: str) -> tuple[str, str]:
    """把文件名提纯成标题，返回 ``(title, title_source)``。

    ``title_source`` 取值：

    * ``filename_clean`` —— 文件名本身就能读，只是清了噪声；
    * ``fallback`` —— 文件名不可读，或这串字其实是创作指令，用了兜底命名。
    """
    # 先看原始文件名（未清洗）：``IMG_20241106_1430.jpg`` 里的 ``IMG_`` 会被
    # 清洗成空格，再判就晚了。命中标记直接兜底，不进清洗流程。
    if _looks_like_raw_machine_name(_strip_extension(_basename(filename))):
        return _clip(fallback_title(filename)), "fallback"
    cleaned = clean_filename(filename)
    # 文件名的三个反例：机器名、「发给助手的一句需求」（清洗后可能已经看不出句号，
    # 所以判定函数自带指令式开头规则）、以及旧版兜底命名（「作品 · 第一版」）。
    if not looks_like_filename(cleaned) and not looks_like_creation_prompt(cleaned) and not _is_stale_fallback(cleaned):
        return _clip(cleaned), "filename_clean"
    return _clip(fallback_title(filename)), "fallback"


def _clip(title: str) -> str:
    value = (title or "").strip()
    if len(value) <= MAX_TITLE_LENGTH:
        return value
    return value[:MAX_TITLE_LENGTH].strip()
