"""富化用的提示词与文案校验。

两个维度各有一套「不能出现什么」的硬清单，全部写成可执行的判定函数，而不是
靠人肉 review：

* 封面图 —— 不能出现任何文字/水印。孩子看到的封面一旦带英文字母，家长第一反应
  就是「这是网上抄的图」。
* 简介 —— 不能出现「AI / 大模型」、不能有套话腔、不能有 emoji、不能照抄提示词。
  展厅里的每一句介绍都会印在家长手机上，语气必须像老师写的。
"""

from __future__ import annotations

from dataclasses import dataclass
import re

from apps.api.app.projects.title_normalizer import looks_like_creation_prompt, looks_like_filename

#: 作品类型词。与 frontend 的 kind 一一对应。
KIND_NOUNS: dict[str, str] = {
    "webpage": "网页作品",
    "image": "AI 绘画",
    "music": "音乐作品",
    "video": "视频作品",
    "text": "故事作品",
    "document": "课件",
    "lesson": "课程",
    "report": "报告",
}

DEFAULT_KIND_NOUN = "作品"

#: 兜底句里用的「基础类型词」（后面要接「作品」二字，所以不能再带「作品」后缀）。
KIND_BASE_NOUNS: dict[str, str] = {
    "webpage": "网页",
    "image": "绘画",
    "music": "音乐",
    "video": "视频",
    "text": "故事",
    "document": "课件",
    "lesson": "课程",
    "report": "报告",
}

DEFAULT_BASE_NOUN = "创作"

#: 封面风格的固定前缀。整段风格描述刻意写死，避免每件作品风格漂移。
COVER_STYLE_PREFIX = "儿童友好的扁平插画风格，明亮通透的配色，简洁构图，留白充足，画面中心一个明确的视觉主体"

#: 封面的负面约束。放在提示词最后，权重最高。
COVER_NEGATIVE = "画面中不要出现任何文字、字母、数字、水印、logo"

#: 封面的**去字硬约束**（2026-11 线上实测有效）。
#:
#: 只写「不要文字」不够：``doubao-seedream-4-0`` 仍会往屏幕、书页、招牌上添乱码英文
#: （``PLONER · PLIGS``、``WEBPROCCT``）和整段假汉字，甚至画出假表头与对话气泡。
#: 必须连「写字的载体」一起点名，它才会改成空白页 / 纯色块 / 插图示意。
COVER_NO_TEXT_RULES = "\n".join(
    [
        "整幅画面上不出现任何文字、字母、数字、汉字或书写符号；",
        "屏幕、书本内页、黑板、墙面一律用空白页、纯色块或插图示意，不要画出任何字迹线条；",
        "不要招牌、标签、水印、logo、签名。",
    ]
)

#: 作品本体是「界面」的类型：不显式禁止的话，模型会给封面补一个带假菜单文字的
#: 浏览器窗口 / 文档编辑器外框，比纯插画更像糊弄。
UI_KINDS = frozenset({"webpage", "document"})

#: 构图约束：只画一个人物场景或一组静物。
#: 线上实测，模型一旦决定「画一个页面」，就会把整页填满假汉字——必须从构图源头
#: 排掉版式类主体（书本内页、卡片墙、九宫格、对话气泡）。
COVER_SCENE_RULES = "用一个人物场景或一组静物表现题材，不要画书本内页、卡片墙、九宫格排版、对话气泡"

#: 界面类作品额外一条：别画浏览器 / 编辑器外框。
COVER_NO_UI_RULES = "不要画浏览器窗口、网址栏、菜单、按钮、输入框等任何界面元素"


#: 简介的结构要求。默认按「能玩什么」写——网页 / 视频这类作品本体就有可玩可看的东西。
SUMMARY_STRUCTURE_DEFAULT = "结构：做了什么 / 能玩什么或看到什么 / 一个亮点。"

#: 课件类的结构要求（按 kind 覆盖默认值）。
#:
#: 线上实测背景：静态 PPT / Word 讲义根本没有「能玩」这回事，逼模型按默认结构写，
#: 它只能编出「可以在互动页面里拖拽叶片」「逐关答题，答对后进入下一关」这类不存在的
#: 交互。课件换成「分成哪几个部分 / 什么场景用 / 一个特点」，每一个都能从提纲里答出来，
#: 模型不必也不该往「玩法」上凑。
SUMMARY_STRUCTURE_BY_KIND: dict[str, str] = {
    "document": "结构：这份课件分成哪几个部分 / 适合在什么场景用（课前预习、课堂讲解或课后复习） / 一个特点。",
}

#: 防编造硬约束。简介是写给家长的，编出课件里不存在的按钮、闯关、章节名，老师拿它
#: 当正式课件用时就是当场打脸。四类必须逐个点名——只说「不要编造」模型照编不误。
SUMMARY_NO_FABRICATION_RULE = (
    "只写提纲和标题里确实出现的内容：不要描述{noun}里没有的按钮、动画、互动；"
    "不要编造闯关、过关、答题反馈这类玩法；不要编造小标题、页码或章节名；"
    "提纲里没有的具体例子一律不写。"
)

#: 「出处约束」，所有 kind 共用（2026-11 线上实测：40 件网页作品的简介在编）。
#:
#: 课件那条（:data:`SUMMARY_NO_FABRICATION_RULE`）只在有提纲时有意义，而网页作品
#: 从来不传提纲，模型手里只有一行「做一个海底世界网页」，简介却写出「可以拖动画面
#: 观察不同角落」「光线会随下潜深度逐渐变暗」。要拦的不是「写了细节」——第 4 件作品
#: 里「按钮、咒语卡片、光晕」原话都有，写出来是对的——而是「细节没有出处」。
#:
#: 所以这条的语义是「有出处才写」而不是「一律不写」，并把可编造项逐类点名：只写
#: 「不要编造」时模型照编不误，点名到「渐变 / 光晕 / 音效」这一级才会收敛。
SUMMARY_PROVENANCE_RULE = (
    "简介里的每一个具体元素都必须有出处：只有在「作品标题 / 创作者需求 / 内容提纲」"
    "三处里找得到的才写，找不到出处的一律不写。以下各类逐项对照——"
    "按钮、输入框、菜单这类控件；动画、渐变、光晕、粒子这类视觉效果；"
    "拖动、滑动、点击之后会有什么反应；音效、配乐；"
    "关卡、闯关、答对答错、积分这类玩法；章节名、页码、小标题；具体颜色、数量、时长。"
)

#: 提纲进提示词时的压缩规则。三档上限合起来把提示词稳定控制在 400 字内：
#: 6 页 × （20 字标题 + 2 × 30 字要点）已经超了，所以整串还要再兜一次底。
OUTLINE_TITLE_CHARS = 20
OUTLINE_BULLET_CHARS = 30
OUTLINE_BULLETS_PER_SLIDE = 2
OUTLINE_MAX_SLIDES = 6
OUTLINE_MAX_CHARS = 400

#: 简介字数目标区间（写进提示词）与校验区间（判文案）。
SUMMARY_TARGET_RANGE = (80, 120)

#: 材料过薄时的目标区间（写进提示词）。
#:
#: 线上 40 件网页作品的原话是「继续完成。」「第一版」甚至空串，此时 80–120 字的篇幅
#: 本身就是「必须编」的邀请：模型只有一行材料，要凑满 100 字只能补交互、补视觉效果。
#: 篇幅缩短后，缺口从「编细节」变成「少写两句」。
SUMMARY_THIN_TARGET_RANGE = (60, 90)

#: 判定「材料过薄」的字数门槛：标题 + 需求原话合计不足这么多字。
SUMMARY_THIN_MATERIAL_CHARS = 20

#: 材料过薄时追加的写法要求。刻意不去改动上面的结构行（默认结构是它自己的语义），
#: 而是紧跟着说明「材料里没有的部分直接不写」——两者合起来读是「结构留着，缺口留白」。
SUMMARY_THIN_STRUCTURE_HINT = (
    "材料不足时的写法（以上面的结构为参考，材料里没有的部分直接不写）："
    "只写这件作品是什么题材、属于哪一类东西（网页、绘画、课件这类大类）和一个整体印象；"
    "原话里没有的玩法、效果、按钮一律不写，宁可写短，不要补细节。"
)

#: 校验下限刻意低于目标区间：兜底模板句本身只有三十来字，若下限写成 40，
#: 模板句会被自己的校验器判为不合格，进入「越兜底越不合格」的死循环。
SUMMARY_MIN_CHARS = 24
SUMMARY_MAX_CHARS = 160

#: 「疑似编造」词表：简介里出现这些词，而标题与需求原话里都找不到它的任何一种
#: 出处写法时，判为疑似编造，交回上层重写一轮（不直接判死成模板句）。
#:
#: 校验器能看到的材料只有标题与需求原话（提纲不进校验器，service 的调用签名如此），
#: 所以判据必须和提示词那条出处约束**完全一致**：材料里有就放过，没有才算编。
#:
#: 值是「算作出处的写法」：允许同义转述，否则一句「会发光的咒语卡片」被写成
#: 「带光晕的卡片」就会误判——线上抽样里，这一句恰好是合法的（原话有光）。
#:
#: 刻意不收的词，以及为什么：
#:
#: * ``点击`` —— 已在 :data:`FORBIDDEN_SUMMARY_PHRASES` 里硬禁，不必重复；
#: * ``拖动`` / ``滑动`` —— 既有语料里正是「合法细节」的样板句（拖动星球、拖动行星），
#:   进词表会把现有合格文案判死，误杀率远高于收益；
#: * ``答对`` / ``答错`` —— 原话写「答题」时这两个词是必然的隐含结果，判不准。
SUMMARY_INVENTION_SOURCES: dict[str, tuple[str, ...]] = {
    # 「逐渐变暗」这类写法里天然含「渐变」两个字，所以渐变那一档的出处要收到「变化」这一级，
    # 否则原话写「颜色会变化」就会被误判。
    "渐变": ("渐变", "过渡", "变化", "变暗", "变亮", "变色", "变深", "变浅"),
    "光晕": ("光晕", "发光", "发亮", "光芒", "光效", "闪光"),
    "粒子": ("粒子", "碎屑", "星光", "雪花", "星星"),
    "音效": ("音效", "声音", "音乐", "配乐", "响声"),
    "配乐": ("配乐", "音乐", "声音", "音效", "背景乐"),
    "逐关": ("逐关", "闯关", "关卡", "过关", "每一关", "下一关"),
}

#: 简介里一律不许出现的英文词/缩写。必须按单词边界匹配，否则 ``detail`` 里的
#: ``ai`` 会被误判成「AI」。
FORBIDDEN_SUMMARY_ASCII = ("AI",)

#: 例外：「AI 绘画」是品类名（学生选的就是这个品类），不是技术炫耀，判 AI 之前
#: 先把它剔掉，否则所有绘画类简介都会因为品类名被判违规。
ALLOWED_SUMMARY_PHRASES = ("AI 绘画", "AI绘画", "AI 绘画作品")

#: 简介里一律不许出现的中文表述：技术词、套话腔、行动号召、第一人称。
#: 「请」「我」不在这里——单字全文匹配会把「邀请朋友一起玩」「我们自己想的点子」
#: 这类正常表达一起打死，它们改由下面的 :data:`FORBIDDEN_SUMMARY_PATTERNS`
#: 按句式匹配。
FORBIDDEN_SUMMARY_PHRASES = (
    "人工智能",
    "大模型",
    "智能",
    "本作品",
    "该作品",
    "旨在",
    "充分体现",
    "展现出",
    "展现了",
    "点击",
    "快去",
    "快来",
    "同学们快",
)

#: 需要按句式（而不是单字）匹配的禁用表达：
#:
#: * 祈使 / 号召式：「请点击」「请使用」「快请」——但「邀请朋友一起玩」不算；
#: * 第一人称开篇：「我做了一个…」「，我们班一起…」——但「是我们自己想的点子」
#:   这种句子中段的「我们」不算。
FORBIDDEN_SUMMARY_PATTERNS = (
    r"请(?:你|您|大家|同学|点击|点开|使用|先|记得|务必|注意|尝试|观看|欣赏)",
    r"(?:快请|敬请|务必请)",
    r"(?:^|[。！？；，、\n])\s*我(?:们)?",
)

#: 引号内的内容是**被引用的作品名 / 主题词**，不是作者的自述：
#: 「主题是「我的妈妈」」里的「我」是标题的一部分，「主题是「AI 识别展台」」里的
#: AI 也是作品名。所以判「我 / AI / 祈使句」之前，先把引号内的内容挖掉。
#: 只认成对的中文引号；落单的引号不挖（宁可多判，不可漏判）。
_QUOTED_SPAN_PATTERN = re.compile(r"「[^」]*」|“[^”]*”|『[^』]*』")

#: emoji / 特殊图形符号的粗略区间。
_EMOJI_PATTERN = re.compile(
    "[" "\U0001f300-\U0001faff" "\U00002600-\U000027bf" "\U0001f1e6-\U0001f1ff" "\U00002190-\U000021ff" "\U00002b00-\U00002bff" "\ufe0f" "\u2049" "\u203c" "]+"
)


def _strip_quoted(text: str) -> str:
    """挖掉引号内的引用内容，只留下叙述部分。"""
    return _QUOTED_SPAN_PATTERN.sub("", text or "")

#: 中文按字计数，英文按词计数——否则英文简介会被误判成字数不足。
_CJK_PATTERN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
_LATIN_WORD_PATTERN = re.compile(r"[A-Za-z]+")


def kind_noun(kind: str) -> str:
    return KIND_NOUNS.get((kind or "").strip(), DEFAULT_KIND_NOUN)


def grade_band(grade_min: int, grade_max: int) -> str:
    """「小学 X 到 Y 年级」；两端相同则只说一个年级。"""
    low = max(1, int(grade_min or 1))
    high = max(low, int(grade_max or low))
    return f"小学 {low} 年级" if low == high else f"小学 {low} 到 {high} 年级"


def cover_prompt(*, title: str, summary: str = "", kind: str = "", grade_min: int = 3, grade_max: int = 6) -> str:
    """拼出封面图提示词（中文，供应商按中文提示词出图更贴合国内课件题材）。

    末尾固定接 :data:`COVER_NO_TEXT_RULES`：封面是给家长看的第一眼，画面里冒出乱码
    英文或假汉字，比没有封面更像「网上抄的」。

    主题必须包在「仅作构图依据」里：直接写 ``主题：xxx`` 时，模型会把标题当成要画在
    画面上的大标题，实测出现过把「web-世说新语-xiao」这种原始文件名整串画进图里。

    ``summary`` 故意**不进提示词**：简介里常带「可以翻阅的网页」「每则故事配人物小
    卡片」这类版式描述，模型会当成排版指令，把整页画满假汉字（线上 44 张里大面积
    复现）。形参保留只为兼容既有调用方。
    """
    parts = [
        COVER_STYLE_PREFIX,
        f"题材（仅提示要画什么内容，禁止把主题词写成画面上的文字、标题或横幅）：{_clip(title.strip(), 40) or '儿童创作'}",
        COVER_SCENE_RULES,
        f"适合{grade_band(grade_min, grade_max)}学生观看",
        f"作品类型：{kind_noun(kind)}",
    ]
    if (kind or "").strip() in UI_KINDS:
        parts.append(COVER_NO_UI_RULES)
    parts.append(COVER_NEGATIVE)
    parts.append(COVER_NO_TEXT_RULES)
    return "；".join(parts)


def summary_prompt(*, title: str, kind: str = "", prompt: str = "", grade_min: int = 3, grade_max: int = 6, outline: dict[str, object] | None = None) -> str:
    """拼出简介生成的系统指令。

    给模型的是「写什么、写成什么样、不能写什么」，不要求它复述作品内容——
    它看不到作品本体，复述只会编。

    三段材料（标题 / 需求原话 / 内容提纲）都会被拼进指令，其中提纲只对课件这类能
    抽大纲的作品存在。材料过薄（见 :func:`_material_is_thin`）时字数要求降到
    :data:`SUMMARY_THIN_TARGET_RANGE` 并追加 :data:`SUMMARY_THIN_STRUCTURE_HINT`。

    「出处约束」（:data:`SUMMARY_PROVENANCE_RULE`）对所有 kind 无条件生效：简介里
    每个具体元素都要能在材料里找到出处，找不到就不写。

    Args:
        title: 作品标题，多半已经被 :mod:`title_normalizer` 洗过。
        kind: 作品类型，决定品类词与结构要求（课件有独立结构）。
        prompt: 创作者当时的创作需求原句，常常只有三五个字甚至为空。
        grade_min: 年级下限，只影响「读者是谁」这句。
        grade_max: 年级上限。
        outline: 课件大纲，形如 ``{"slides": [...]}``；网页作品恒为 ``None``。

    Returns:
        一段中文指令，按行分隔，最后一行固定是读者定位。
    """
    kind_key = (kind or "").strip()
    outline_text = _outline_text(outline)
    thin_material = _material_is_thin(title=title, prompt=prompt, outline_text=outline_text)
    low, high = SUMMARY_THIN_TARGET_RANGE if thin_material else SUMMARY_TARGET_RANGE
    lines = [
        # 品类词已经自带「作品」后缀（网页作品 / 课件 / AI 绘画），这里不能再补一个，
        # 否则会拼出「一件网页作品作品写一段介绍」。
        f"你要为一件{kind_noun(kind)}写一段给家长看的介绍。",
        f"作品标题：{_clip(title.strip(), 40) or '未命名作品'}",
    ]
    if prompt.strip():
        lines.append(f"创作者当时的需求（仅供理解，不要照抄原句）：{_clip(prompt.strip(), 120)}")
    if outline_text:
        lines.append(f"作品内容提纲（仅供理解，不要照抄）：{outline_text}")
    lines.extend(
        [
            f"要求：{low}–{high} 字，2–3 句话。",
            SUMMARY_STRUCTURE_BY_KIND.get(kind_key, SUMMARY_STRUCTURE_DEFAULT),
        ]
    )
    if thin_material:
        lines.append(SUMMARY_THIN_STRUCTURE_HINT)
    lines.extend(
        [
            "语气像老师写给家长的介绍，平实、具体，不要夸张。",
            "禁止出现：AI、人工智能、大模型、智能；禁止套话（本作品、该作品、旨在、充分体现）；",
            "禁止 emoji；禁止照抄上面的需求原句；禁止出现真实姓名与班级；禁止「点击/请/快去」这类号召；禁止第一人称「我」。",
            SUMMARY_NO_FABRICATION_RULE.replace("{noun}", kind_noun(kind)),
            SUMMARY_PROVENANCE_RULE,
            f"读者是{grade_band(grade_min, grade_max)}学生的家长。",
        ]
    )
    return "\n".join(lines)


def _material_is_thin(*, title: str, prompt: str, outline_text: str) -> bool:
    """材料是否薄到无法支撑 :data:`SUMMARY_TARGET_RANGE` 的篇幅。

    判定只看标题与需求原话的字数，**有提纲就直接算材料充足**：提纲是「页标题 + 要点」，
    信息密度远高于字数，课件这条链路刚在线上验过是对的，不在这里动它。

    Args:
        title: 作品标题。
        prompt: 创作需求原句，可为空或空串。
        outline_text: :func:`_outline_text` 的结果，无提纲时为空串。

    Returns:
        材料过薄返回 ``True``，此时提示词换用更短的字数区间并追加写法要求。
    """
    if outline_text:
        return False
    return len((title or "").strip()) + len((prompt or "").strip()) < SUMMARY_THIN_MATERIAL_CHARS


def _outline_text(outline: dict[str, object] | None) -> str:
    """把大纲压成一行：``标题：要点1；要点2 / 标题：要点1``。

    只喂页标题信息量太少：线上四页静态课件的提纲就是四行标题，模型为了凑满
    「做了什么 / 能玩什么 / 一个亮点」的结构，直接编出「在互动页面里拖拽叶片、
    配对结构」——课件里根本没有互动页。要点必须一起进提示词，模型才有真东西可写。

    只有标题没有要点的页照旧只输出标题（纯封面页 / 旧版大纲都是这个形态）。
    整串超过 :data:`OUTLINE_MAX_CHARS` 时截断并以「…」结尾。

    Args:
        outline: :func:`extract_outline` 的产物，形如
            ``{"kind": "pptx", "slides": [{"title": "...", "bullets": ["..."]}]}``。

    Returns:
        单行提纲文本；没有可用内容时返回空串。
    """
    if not outline:
        return ""
    slides = outline.get("slides") or []
    if not isinstance(slides, list):
        return ""
    parts: list[str] = []
    for slide in slides[:OUTLINE_MAX_SLIDES]:
        if not isinstance(slide, dict):
            continue
        part = _slide_outline_part(slide)
        if part:
            parts.append(part)
    joined = " / ".join(parts)
    if len(joined) <= OUTLINE_MAX_CHARS:
        return joined
    head = joined[:OUTLINE_MAX_CHARS - 1].rstrip()
    # 截断点可能正好落在分隔符上，先剪掉悬挂的「/」「；」，再补省略号，
    # 避免提示词以「…第二课时 · 叶子为什么是绿的 /」这种半句话收尾。
    for separator in (" /", "；"):
        if head.endswith(separator):
            head = head[: -len(separator)].rstrip()
    return head + "…"


def _slide_outline_part(slide: dict[str, object]) -> str:
    """单页提纲：``标题：要点1；要点2``，每页最多取 2 条要点、每条截断到 30 字。"""
    title = _clip(str(slide.get("title") or ""), OUTLINE_TITLE_CHARS)
    bullets: list[str] = []
    raw_bullets = slide.get("bullets") or []
    if isinstance(raw_bullets, list):
        for item in raw_bullets:
            if len(bullets) >= OUTLINE_BULLETS_PER_SLIDE:
                break
            text = _clip(str(item or ""), OUTLINE_BULLET_CHARS)
            if text:
                bullets.append(text)
    if not title:
        return "；".join(bullets)
    if not bullets:
        return title
    return title + "：" + "；".join(bullets)


def base_noun(kind: str) -> str:
    """「基础类型词」（不带「作品」后缀）。保留给调用方与既有测试使用。"""
    return KIND_BASE_NOUNS.get((kind or "").strip(), DEFAULT_BASE_NOUN)


@dataclass(frozen=True)
class TemplateSentence:
    """兜底句的三段式模板。

    关键词一律用中文引号「」包住，而不是直接拼进句子里：模板拿到的关键词
    常常是 fallback 标题（「作品 87」「网页作品 05」）或一截文件名，只有加了
    引号，任何形态的字符串塞进去都读得通，也不会出现数字直接接汉字。

    Attributes:
        opening: 句首，含 ``{g}`` 年级占位符。
        with_keyword: 带主题时接在后面的一段，含 ``{kw}`` 占位符。
        without_keyword: 关键词为空、不可用（只剩品类词）或让整句过不了校验时的退化段落。
    """

    opening: str
    with_keyword: str
    without_keyword: str


#: 每个 kind 一套句式。刻意按品类写具体动作（点开就能玩 / 逐页浏览要点），
#: 比「…是它最想让人看到的地方」这种万能句更像老师写的。
_TEMPLATE_SENTENCES: dict[str, TemplateSentence] = {
    "webpage": TemplateSentence(
        opening="这是一件{g}年级同学创作的网页作品",
        with_keyword="，主题是「{kw}」，点开就能玩，页面上还留了几处能点的小机关",
        without_keyword="，点开就能玩，页面上还留了几处能点的小机关",
    ),
    "document": TemplateSentence(
        opening="这是一份{g}年级课堂使用的学习资料",
        with_keyword="，主题是「{kw}」，可以逐页浏览要点，每页后面都留了思考题",
        without_keyword="，可以逐页浏览要点，每页后面都留了思考题",
    ),
    "image": TemplateSentence(
        opening="这是一幅{g}年级同学创作的 AI 绘画",
        with_keyword="，画的是「{kw}」，画面完整，配色明亮又耐看",
        without_keyword="，画面完整，配色明亮又耐看，看得出反复调整过",
    ),
    "video": TemplateSentence(
        opening="这是一段{g}年级同学创作的视频作品",
        with_keyword="，主题是「{kw}」，画面和旁白是一点点剪出来的，节奏很稳",
        without_keyword="，画面和旁白是一点点剪出来的，节奏很稳",
    ),
    "music": TemplateSentence(
        opening="这是一首{g}年级同学创作的音乐作品",
        with_keyword="，主题是「{kw}」，旋律简单上口，听两遍就能跟着哼",
        without_keyword="，旋律简单上口，听两遍就能跟着哼",
    ),
    "text": TemplateSentence(
        opening="这是一篇{g}年级同学写的故事",
        with_keyword="，主题是「{kw}」，情节一步步往前推，结尾还留了个小转折",
        without_keyword="，情节一步步往前推，结尾还留了个小转折",
    ),
}

#: 未登记的 kind 用这套通用句式。
DEFAULT_TEMPLATE_SENTENCE = TemplateSentence(
    opening="这是一件{g}年级同学创作的作品",
    with_keyword="，主题是「{kw}」，里面的想法和做法都能看出反复修改的痕迹",
    without_keyword="，里面的想法和做法都能看出反复修改的痕迹",
)

#: 判断关键词「是不是一个能当主题的词」时要忽略的通用写作词（品类词、泛称）。
_GENERIC_KEYWORD_TOKENS = (
    "创作",
    "作品",
    "图片",
    "绘画",
    "照片",
    "课件",
    "课程",
    "报告",
    "视频",
    "音乐",
    "故事",
    "网页",
    "文档",
    "未命名",
)

_DIGIT_PATTERN = re.compile(r"\d")

#: 品类 / 泛称名词。标题**以它们开头**说明这串字本身就是个兜底标题
#: （「AI 绘画 72」「网页作品 05」「作品 · 第二版」），再拼进「主题是「…」」会让
#: 同一个词在一句里出现两次：「这是一幅…创作的 AI 绘画，画的是「AI 绘画 72」」。
CATEGORY_NOUN_PREFIXES = tuple(
    sorted({*KIND_NOUNS.values(), DEFAULT_KIND_NOUN, "未命名"}, key=len, reverse=True)
)


def _starts_with_category_noun(focus: str) -> bool:
    return focus.startswith(CATEGORY_NOUN_PREFIXES)


#: 兜底标题的形状：``类型词 · 主题``。主题那一段才是能放进「主题是「…」」的内容。
_FALLBACK_TITLE_THEME_PATTERN = re.compile(
    r"^(?:" + "|".join(CATEGORY_NOUN_PREFIXES) + r")\s*·\s*(.+)$"
)

#: 只由一个版本词构成的主题（``作品 · 第二版``）：对家长零信息量，按「没有主题」处理。
_THEME_VERSION_WORD_PATTERN = re.compile(
    r"^第\s*[一二三四五六七八九十0-9]+\s*版$|^(?:初稿|终稿|定稿|修改|新版|旧版|终版)$"
)


def _repeats_type_noun(focus: str, kind: str) -> bool:
    """兜底双保险：关键词去掉数字 / 序号 / 标点后与句中类型名词相同即判重复。

    ``_starts_with_category_noun`` 处理「AI 绘画 72」这种前缀命中；这里再覆盖一次
    「序号被揉进词中间」的写法（如 ``网 页 作 品 ２``），两道都过不了才允许拼主题。
    """
    squeezed = re.sub(r"[\d\s·\-—–._，。、:：()（）]+", "", focus)
    if not squeezed:
        return False
    candidates = {kind_noun(kind), f"{base_noun(kind)}作品", DEFAULT_KIND_NOUN, *KIND_NOUNS.values()}
    return any(squeezed == re.sub(r"\s+", "", noun) for noun in candidates)


def _keyword_is_usable(focus: str, kind: str) -> bool:
    """关键词放进「主题是「…」」里是否像人写的。

    三类词只会让句子显得是机器拼的：与品类重复的（「网页作品」「AI 绘画」「AI 绘画
    72」——库里回填后 8 件绘画作品的标题就长这样）、只剩通用词的（「image 创作
    作品」）、以及以品类名词开头的兜底标题。这类关键词直接退化成不带主题的句子。

    两颗「保留」的种子：带数字的普通关键词（「3D 太阳系」）至少指向具体那一件；
    纯英文标题是孩子自己起的名字（「snake game」「super mario」），照原样引用自然。
    """
    if _starts_with_category_noun(focus):
        return False
    residue = focus
    for token in (*_GENERIC_KEYWORD_TOKENS, kind_noun(kind), base_noun(kind)):
        residue = residue.replace(token, "")
    if len(_CJK_PATTERN.findall(residue)) >= 2:
        return True
    if _DIGIT_PATTERN.search(focus):
        return True
    # 一个汉字都没有：可能是纯英文标题，取最长的一个英文词判断
    if not _CJK_PATTERN.search(focus):
        return any(len(word) >= 3 for word in _LATIN_WORD_PATTERN.findall(focus))
    return False


def _theme_of(keyword: str) -> str:
    """兜底标题 ``故事作品 · 我的妈妈`` 里的主题是「我的妈妈」，不是整串。

    ``normalize_title`` 现在会保留分段与引号主题，标题形如 ``故事作品 · 我的妈妈``；
    照整串拼进「主题是「…」」会同时出现品类词与分隔点，等于把好不容易救回来的主题
    又埋掉。只由一个版本词构成的主题（``作品 · 第二版``）照旧按「没有主题」处理。
    """
    matched = _FALLBACK_TITLE_THEME_PATTERN.match((keyword or "").strip())
    if matched is None:
        return keyword
    tail = matched.group(1).strip()
    if _THEME_VERSION_WORD_PATTERN.match(tail) is not None:
        return ""
    return tail


def template_summary(*, kind: str = "", grade: int = 3, keyword: str = "") -> str:
    """改写全部失败时的兜底句，保证作品永远有简介可展示。

    三段式降级，任何一步都不会产出「不合格的兜底句」：

    1. 先试「带主题」的句子（关键词用中文引号包住，杜绝数字直接接汉字）；
    2. 关键词不可用（为空 / 只剩品类词 / **以品类名词开头**，如「AI 绘画 72」
       「网页作品 05」「作品 · 第二版」）→ 退化成不带主题的句子，避免同一个词在
       一句话里出现两次；
    3. 退化句是固定文案，必须能通过 :func:`summary_violations`。

    Args:
        kind: 作品类型，决定句式（见 ``_TEMPLATE_SENTENCES``）。
        grade: 年级，写进句首。
        keyword: 主题词，通常取标题或从标题清洗出的关键词；过长会截断加「…」。

    Returns:
        一句 24–60 字的中文简介，结尾带句号。
    """
    sentence = _TEMPLATE_SENTENCES.get((kind or "").strip(), DEFAULT_TEMPLATE_SENTENCE)
    opening = sentence.opening.replace("{g}", str(max(1, int(grade or 1))))
    focus = _clean_keyword(_theme_of(keyword))
    if focus and _keyword_is_usable(focus, kind) and not _repeats_type_noun(focus, kind):
        candidate = f"{opening}{sentence.with_keyword.replace('{kw}', focus)}。"
        if not summary_violations(candidate):
            return candidate
    return f"{opening}{sentence.without_keyword}。"


def _clean_keyword(text: str, limit: int = 20) -> str:
    """把关键词修成能塞进引号里的样子：压平空白、去 emoji、去首尾引号、超长截断。"""
    value = re.sub(r"\s+", " ", (text or "").strip())
    value = _EMOJI_PATTERN.sub("", value)
    value = value.strip("「」“”\"'《》〈〉·-—… ,，。;；:：")
    if len(value) > limit:
        return value[:limit].rstrip() + "…"
    return value


def summary_length(text: str) -> int:
    """按「中文字 + 英文词」计数。"""
    value = text or ""
    return len(_CJK_PATTERN.findall(value)) + len(_LATIN_WORD_PATTERN.findall(value))


def summary_violations(text: str, *, prompt: str = "", title: str = "") -> list[str]:
    """返回违规原因列表；空列表表示合格。"""
    value = (text or "").strip()
    problems: list[str] = []
    if not value:
        return ["简介为空"]
    length = summary_length(value)
    if length < SUMMARY_MIN_CHARS:
        problems.append(f"简介过短（{length} 字）")
    if length > SUMMARY_MAX_CHARS:
        problems.append(f"简介过长（{length} 字）")
    lowered = value.lower()
    # 先挖掉引号内的引用内容（作品名 / 主题词），只审叙述部分：
    # 「主题是「我的妈妈」」不算第一人称自述，「我创作了这件作品」才算。
    narrative = _strip_quoted(value)
    # 品类名例外：先剔掉「AI 绘画」再判 AI，避免绘画类简介被自己的品类名判死。
    ascii_probe = narrative
    for allowed in ALLOWED_SUMMARY_PHRASES:
        ascii_probe = ascii_probe.replace(allowed, "")
    for phrase in FORBIDDEN_SUMMARY_ASCII:
        if re.search(rf"(?<![A-Za-z]){re.escape(phrase)}(?![A-Za-z])", ascii_probe, flags=re.IGNORECASE) is not None:
            problems.append(f"含禁用表述「{phrase}」")
    for phrase in FORBIDDEN_SUMMARY_PHRASES:
        if phrase.lower() in lowered:
            problems.append(f"含禁用表述「{phrase}」")
    for pattern in FORBIDDEN_SUMMARY_PATTERNS:
        matched = re.search(pattern, narrative)
        if matched is not None:
            # 反斜杠先算在 f-string 外面：部署镜像是 Python 3.11，
            # 该版本不允许 f-string 表达式内出现反斜杠（3.12 才放开）。
            excerpt = re.sub(r"^[。！？；，、 \n]+", "", matched.group(0))
            problems.append(f"含禁用表述「{excerpt}」")
    if _EMOJI_PATTERN.search(value):
        problems.append("含 emoji")
    for word in _unsourced_invention_words(value, prompt=prompt, title=title):
        problems.append(f"疑似编造「{word}」（标题与需求原话里都没有提到）")
    if _copies_prompt(value, prompt):
        problems.append("照抄了需求原句")
    if title.strip() and _is_only_title(value, title):
        problems.append("正文只有标题")
    if value.count("。") > 4:
        problems.append("句子过多")
    return problems


def _unsourced_invention_words(value: str, *, prompt: str, title: str) -> list[str]:
    """简介里出现、但标题与需求原话里找不到出处写法的词。

    词表与判据见 :data:`SUMMARY_INVENTION_SOURCES`。这是提示词那条出处约束的程序化
    兜底：提示词是软的，模型偶尔照编不误，而编出来的视觉效果词是可枚举的。

    Args:
        value: 模型给出的简介正文。
        prompt: 创作者当时的需求原句。
        title: 作品标题。

    Returns:
        找不到出处的词，按词表顺序；空列表表示没有发现疑似编造。
    """
    material = (title or "") + (prompt or "")
    return [
        word
        for word, sources in SUMMARY_INVENTION_SOURCES.items()
        if word in value and not any(source in material for source in sources)
    ]


def _copies_prompt(value: str, prompt: str) -> bool:
    """连续 12 个字与需求原句完全重合即视为照抄。"""
    source = re.sub(r"\s+", "", prompt or "")
    if len(source) < 12:
        return False
    normalised = re.sub(r"\s+", "", value)
    for index in range(0, len(source) - 12 + 1):
        if source[index:index + 12] in normalised:
            return True
    return False


def _is_only_title(value: str, title: str) -> bool:
    return re.sub(r"[\s。，,.]", "", value) == re.sub(r"[\s。，,.]", "", title)


def _clip(text: str, limit: int) -> str:
    value = (text or "").strip()
    return value[:limit]


# ---------------------------------------------------------------------------
# AI 标题：兜底命名（未命名作品 / 作品 · 第一版）的最后一根救命稻草
# ---------------------------------------------------------------------------

#: 给模型的期望字数区间（写进提示词）与校验区间（判候选标题）。
#: 校验区间刻意比期望宽：模型偶尔会给到 15 个字，只要不失礼就别浪费一次调用。
TITLE_TARGET_RANGE = (4, 14)
TITLE_MIN_CHARS = 2
TITLE_MAX_CHARS = 16

#: 标题里一律不许出现的标点：书名号、引号、括号、句读。
#: 分隔点 ``·`` 不在此列——「飞天梦·时间轴宣讲卡」这种写法是合理的标题。
FORBIDDEN_TITLE_CHARS = "，。、；：！？…《》〈〉「」『』“”‘’\"'（）()【】[]"

#: 标题里的版本词 / 版本号。对家长零信息量，且会让同一作品的标题在一轮轮重生成中漂移。
#: ``v2`` 这类写法也要拦：它和被清洗掉的文件名残留是同一类东西。
TITLE_VERSION_PATTERN = re.compile(
    r"第\s*[一二三四五六七八九十0-9]+\s*版|(?:初稿|终稿|定稿|修改版|新版|旧版|终版)|final|(?<![A-Za-z0-9])v\d+",
    re.IGNORECASE,
)


def title_prompt(*, kind: str = "", prompt: str = "", grade_min: int = 3, grade_max: int = 6, current_title: str = "") -> str:
    """拼出「给这件作品起一个中文标题」的指令。

    给模型的只有两样东西：这件作品是什么品类，以及创作者当时的需求原句。原句常常
    就是被误当成标题的那句话，所以必须显式禁止照抄——否则模型会把
    「做一个魔法书首页，点击按钮后出现会发光的咒语卡片」原样还回来。

    Args:
        kind: 作品类型，决定「网页作品 / AI 绘画」这类品类词。
        prompt: 创作者当时的需求原句，可为空。
        grade_min: 年级下限，只影响「读者是谁」这句。
        grade_max: 年级上限。
        current_title: 当前标题（多半是「未命名作品」），用于提醒模型别照抄。

    Returns:
        一段中文指令，只要求模型输出标题本身。
    """
    low, high = TITLE_TARGET_RANGE
    lines = ["你要给一件" + kind_noun(kind) + "作品起一个中文标题。"]
    if current_title.strip():
        lines.append("现在的标题（多半是文件名清洗出来的，几乎没有信息量，不要照抄）：" + _clip(current_title.strip(), 40))
    if prompt.strip():
        lines.append("创作者当时的需求（只用来理解这件作品讲了什么，禁止照抄原句）：" + _clip(prompt.strip(), 120))
    lines.extend(
        [
            "要求：" + str(low) + "–" + str(high) + " 个字，只输出标题本身。",
            "不要书名号、不要引号、不要标点、不要序号与版本号；不要「作品」「标题：」这类前缀；不要分行。",
            "标题要具体到这件作品的内容，家长一眼能看出孩子在做什么。",
            "禁止出现：AI、人工智能、大模型。",
            "读者是" + grade_band(grade_min, grade_max) + "学生的家长。",
        ]
    )
    return "\n".join(lines)


def title_violations(text: str, *, kind: str = "") -> list[str]:
    """返回候选标题的违规原因列表；空列表表示合格，可以落库。

    校验器与 :func:`title_prompt` 的要求一一对应，并且额外复用标题提纯那边的两条
    判定：模型偶尔会把需求原句原样还回来（``looks_like_creation_prompt``），或者给
    一个文件名（``looks_like_filename``），这两种都必须拦住。

    Args:
        text: 模型给出的候选标题。
        kind: 作品类型，仅用于日志与调用方对称（标题规则与品类无关）。

    Returns:
        违规原因列表。
    """
    value = (text or "").strip()
    problems: list[str] = []
    if not value:
        return ["标题为空"]
    if "\n" in value or "\r" in value:
        problems.append("标题含换行")
    length = summary_length(value)
    if length < TITLE_MIN_CHARS:
        problems.append(f"标题过短（{length} 字）")
    if length > TITLE_MAX_CHARS:
        problems.append(f"标题过长（{length} 字）")
    hits = [character for character in value if character in FORBIDDEN_TITLE_CHARS]
    if hits:
        problems.append(f"标题含标点「{hits[0]}」")
    if TITLE_VERSION_PATTERN.search(value) is not None:
        problems.append("标题含版本词")
    if _EMOJI_PATTERN.search(value) is not None:
        problems.append("标题含 emoji")
    if looks_like_filename(value):
        problems.append("标题像文件名")
    if looks_like_creation_prompt(value):
        problems.append("标题像创作指令")
    return problems
