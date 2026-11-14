"""提示词与简介文案校验。

校验器是「不许出现什么」的唯一执行点，所以每个禁用项都要有一条真断言。
"""

from __future__ import annotations

from pathlib import Path
import re
import time

import pytest

from apps.api.app.projects.enrichment import prompts


def test_cover_prompt_carries_style_subject_grade_and_negative_constraint() -> None:
    text = prompts.cover_prompt(title="太阳系小网站", summary="可以拖动行星，点一下能看到行星的名字。", kind="webpage", grade_min=3, grade_max=4)

    assert prompts.COVER_STYLE_PREFIX in text
    assert "太阳系小网站" in text
    # 简介**故意**不进提示词：它常带版式描述（可翻阅的网页 / 每则故事配卡片），
    # 模型会当成排版指令把整页画满假汉字。线上 44 张封面大面积复现过。
    assert "可以拖动行星" not in text
    assert "小学 3 到 4 年级" in text
    assert "网页作品" in text
    # 负面约束排在最后（权重最高）：先是通用的「不要文字」，再接去字硬约束
    assert prompts.COVER_NEGATIVE in text
    assert text.endswith(prompts.COVER_NO_TEXT_RULES)
    assert "不要出现任何文字" in text


def test_cover_prompt_bans_every_kind_of_lettering() -> None:
    """线上实测：只写「不要文字」不够，模型会往屏幕/书页/招牌上添乱码。

    这两段必须逐字在提示词里：``doubao-seedream-4-0`` 只有被点名「载体」才会改成
    空白页 / 纯色块 / 插图示意；漏掉任何一句，封面就会出现 ``PLONER · PLIGS`` 这种
    假英文，或者整段假汉字 + 假表头 + 对话气泡。
    """
    text = prompts.cover_prompt(title="世说新语", kind="webpage")

    assert "整幅画面上不出现任何文字、字母、数字、汉字或书写符号" in text
    assert "不要招牌、标签、水印、logo、签名" in text
    # 载体也要点名，否则它会把字画在书本内页上
    assert "屏幕、书本内页、黑板、墙面一律用空白页、纯色块或插图示意" in text
    # 原有的构图 / 风格 / 年级语气一条都没丢
    assert prompts.COVER_STYLE_PREFIX in text
    assert "小学 3 到 6 年级" in text
    assert "作品类型：网页作品" in text


def test_cover_prompt_ignores_summary_even_when_it_would_be_useful() -> None:
    """简介一律不进封面提示词——宁可少一点个性化，也不要整页假汉字。"""
    long_summary = "关键词" * 40
    text = prompts.cover_prompt(title="标题", summary=long_summary, kind="document", grade_min=5, grade_max=6)

    assert "关键词" not in text
    assert "课件" in text


def test_cover_prompt_treats_title_as_composition_hint_only() -> None:
    """标题只能当「题材提示」，不能裸写 ``主题：xxx``。

    实测教训：裸写时模型把标题当画面上的大标题，把 ``web-世说新语-xiao`` 这种原始
    文件名整串画进了图里；首页封面因此出现过带机器前缀的巨大标题字。
    """
    text = prompts.cover_prompt(title="世说新语", kind="webpage")

    assert "主题：" not in text
    assert "禁止把主题词写成画面上的文字、标题或横幅" in text
    assert "不要画书本内页、卡片墙、九宫格排版、对话气泡" in text


def test_cover_prompt_bans_ui_frames_for_interface_kinds() -> None:
    """网页 / 课件类必须显式禁止界面元素，否则模型会补一个带假菜单文字的浏览器窗口。"""
    for kind in ("webpage", "document"):
        assert prompts.COVER_NO_UI_RULES in prompts.cover_prompt(title="世说新语", kind=kind)

    # 图片 / 视频 / 故事不需要这条，避免挤压构图空间
    for kind in ("image", "video", "text"):
        assert prompts.COVER_NO_UI_RULES not in prompts.cover_prompt(title="小狐狸", kind=kind)


def test_summary_prompt_states_structure_and_bans() -> None:
    text = prompts.summary_prompt(title="火山", kind="document", prompt="讲讲火山", grade_min=3, grade_max=6, outline={"slides": [{"title": "为什么会喷发"}]})

    assert "80–120 字" in text
    # 课件改用「分成哪几个部分 / 什么场景用 / 一个特点」的结构，
    # 因为静态课件没有「能玩什么」这回事（详见下面两条防回归测试）。
    assert "这份课件分成哪几个部分" in text and "一个特点" in text
    assert "AI" in text and "禁止" in text
    assert "为什么会喷发" in text


def test_webpage_summary_prompt_keeps_the_original_structure() -> None:
    """网页类的结构一个字都不能变——它本体就有可玩可看的东西，改了反而写不具体。"""
    text = prompts.summary_prompt(title="太阳系小网站", kind="webpage", grade_min=3, grade_max=6)

    assert "结构：做了什么 / 能玩什么或看到什么 / 一个亮点。" in text
    assert "这份课件分成哪几个部分" not in text


@pytest.mark.parametrize("kind", ["image", "video", "music", "text"])
def test_other_kinds_keep_the_original_structure(kind: str) -> None:
    """image / video / music / text 一律沿用原文，不跟着课件一起改。"""
    text = prompts.summary_prompt(title="小狐狸", kind=kind)

    assert "结构：做了什么 / 能玩什么或看到什么 / 一个亮点。" in text


def test_static_document_outline_stops_the_model_from_inventing_interactions() -> None:
    """线上真实 Bug 的守卫：四页静态 PPT 被写成「可以拖拽叶片、配对结构」。

    修法有三条，缺一条就会复发：

    1. 每页要点必须进提示词——只给标题时模型没有任何真内容可写，只能编；
    2. 课件换成不需要「玩法」的结构，否则模型为了凑结构硬造交互；
    3. 一条点名的硬约束，把按钮 / 闯关 / 章节名 / 具体例子四类逐一说死。
    """
    outline = {
        "kind": "pptx",
        "slides": [
            {"title": "神奇的植物世界", "bullets": []},
            {"title": "第一课时 · 认识植物的根", "bullets": ["根能固定植物", "根能吸收水分和无机盐"]},
            {"title": "第二课时 · 叶子为什么是绿的", "bullets": ["叶绿体里含有叶绿素", "叶绿素能吸收光能"]},
            {"title": "课堂小结", "bullets": ["植物各部分的形态和功能相适应"]},
        ],
    }
    text = prompts.summary_prompt(title="神奇的植物世界", kind="document", grade_min=3, grade_max=4, outline=outline)

    # 1. 结构里不许再出现「能玩」——静态课件没有能玩的东西，问它就要编
    assert "能玩" not in text
    # 2. 要点真的喂进去了（旧实现只喂标题，模型因此编出拖拽叶片）
    assert "根能吸收水分和无机盐" in text
    assert "叶绿素能吸收光能" in text
    # 3. 硬约束四类必须点名
    assert "不要描述课件里没有的" in text
    assert "按钮" in text and "动画" in text and "互动" in text
    assert "闯关" in text and "答题反馈" in text
    assert "小标题" in text and "章节名" in text
    assert "具体例子" in text


def test_docx_single_page_outline_gets_its_paragraphs_into_the_prompt() -> None:
    """docx 只有 1 页、正文段落就是 bullets，同样只取前 2 条。"""
    outline = {
        "kind": "docx",
        "slides": [{"index": 1, "title": "植物也会动", "bullets": ["含羞草被碰到会合拢叶片", "向日葵的花盘会朝向太阳", "第三段不该进提示词"]}],
    }
    text = prompts.summary_prompt(title="植物观察讲义", kind="document", outline=outline)

    assert "植物也会动：含羞草被碰到会合拢叶片；向日葵的花盘会朝向太阳" in text
    assert "第三段不该进提示词" not in text


def test_outline_text_keeps_titles_only_slides_for_compatibility() -> None:
    """只有标题没有要点的页（现有 pptx 的形态）照旧只输出标题。"""
    text = prompts._outline_text({"slides": [{"title": "封面"}, {"title": "课堂小结", "bullets": []}]})

    assert text == "封面 / 课堂小结"


def test_outline_text_joins_title_and_bullets_and_caps_at_two_per_slide() -> None:
    """每页最多取 2 条要点：再多会把提示词挤爆，且后面的要点往往是细枝末节。"""
    text = prompts._outline_text({"slides": [{"title": "为什么会喷发", "bullets": ["岩浆压力变大", "喷出口是火山口", "第三条要点", "第四条要点"]}]})

    assert text == "为什么会喷发：岩浆压力变大；喷出口是火山口"
    assert "第三条要点" not in text


def test_outline_text_truncates_each_bullet_to_thirty_chars() -> None:
    long_bullet = "植物" * 40
    text = prompts._outline_text({"slides": [{"title": "标题", "bullets": [long_bullet]}]})

    assert text == "标题：" + "植物" * 15
    # 单条要点截断到 30 字（另有「标题：」前缀）
    assert len(text) == len("标题：") + prompts.OUTLINE_BULLET_CHARS


def test_outline_text_truncates_the_whole_string_to_four_hundred_chars() -> None:
    """整串上限 400 字：满配 6 页 ×（标题 + 2 条要点）会超，必须兜底截断。"""
    slides = [
        {"title": "第" + str(index) + "页标题" + "长" * 16, "bullets": ["要点" + "长" * 28, "又一条" + "长" * 26]}
        for index in range(6)
    ]
    text = prompts._outline_text({"slides": slides})

    assert len(text) <= prompts.OUTLINE_MAX_CHARS
    assert text.endswith("…")
    # 截断点不能留下悬挂的分隔符
    assert not text[:-1].endswith(" /") and not text[:-1].endswith("；")
    # 相对靠前的页必须还在，说明不是整串被砍光
    assert text.startswith("第0页标题")


def test_outline_text_is_empty_for_missing_or_malformed_outlines() -> None:
    assert prompts._outline_text(None) == ""
    assert prompts._outline_text({}) == ""
    assert prompts._outline_text({"slides": "not-a-list"}) == ""
    assert prompts._outline_text({"slides": [{"bullets": ["没有标题的一页"]}]}) == "没有标题的一页"


# ---------------------------------------------------------------------------
# 出处约束：简介里的每个具体元素都必须能在材料里找到
# ---------------------------------------------------------------------------


def test_webpage_summary_prompt_requires_a_source_for_every_detail() -> None:
    """线上 40 件网页作品的简介在编，材料只有一行原话。

    修法不能是一刀切「不许写细节」——「按下按钮弹出一张带光晕的咒语卡片」里，
    按钮、卡片、光晕原话都有，写出来是对的；错的是「渐变效果」，原话里没有。
    所以约束的语义是「有出处才写」，并把可编造项逐类点名。
    """
    text = prompts.summary_prompt(title="海底世界网页", kind="webpage", prompt="做一个海底世界网页")

    # 出处约束本身（对所有 kind 生效，网页没有提纲也必须带上）
    assert "有出处" in text
    assert "找不到出处的一律不写" in text
    assert "作品标题 / 创作者需求 / 内容提纲" in text
    # 逐类点名：漏掉任何一类，模型就会往那一类里编
    for word in (
        "按钮", "输入框", "菜单",  # 控件
        "动画", "渐变", "光晕", "粒子",  # 视觉效果
        "拖动", "滑动",  # 操作与反应
        "音效", "配乐",  # 声音
        "关卡", "闯关", "答对", "答错", "积分",  # 玩法
        "章节名", "页码", "小标题",  # 结构
        "具体颜色", "数量", "时长",  # 参数
    ):
        assert word in text, word


@pytest.mark.parametrize("kind", ["image", "video", "music", "text", "webpage"])
def test_every_kind_carries_the_provenance_rule(kind: str) -> None:
    """出处约束不是课件专属：它的整条意义就在于覆盖「从来不传提纲」的那几个 kind。"""
    text = prompts.summary_prompt(title="小狐狸", kind=kind, prompt="画一只在雪地里的小狐狸")

    assert prompts.SUMMARY_PROVENANCE_RULE in text


@pytest.mark.parametrize(
    ("title", "prompt"),
    [("会移动的积木城堡", "继续完成。"), ("作品 87", ""), ("未命名网页作品", ""), ("第一版", "第一版")],
)
def test_thin_material_drops_the_target_length(title: str, prompt: str) -> None:
    """材料极薄时不能还要求 80–120 字——篇幅本身就是「必须编」的邀请。

    线上原话是「继续完成。」「第一版」甚至空串，凑满 100 字只能补交互与视觉效果。
    """
    text = prompts.summary_prompt(title=title, kind="webpage", prompt=prompt)

    low, high = prompts.SUMMARY_THIN_TARGET_RANGE
    assert (low, high) == (60, 90)
    assert f"{low}–{high} 字" in text
    assert "80–120 字" not in text
    # 明确写出「宁可写短，不要补细节」
    assert "不要补细节" in text
    assert "只写这件作品是什么题材" in text


def test_rich_material_keeps_the_original_length_target() -> None:
    """材料充足时一个字都不降级——降级只针对「继续完成。」这种空壳原话。"""
    text = prompts.summary_prompt(
        title="海底世界网页",
        kind="webpage",
        prompt="做一个海底世界网页，要有鱼群、珊瑚和海草，往下滚动时画面越来越暗",
    )

    assert "80–120 字" in text
    assert "60–90 字" not in text
    assert "不要补细节" not in text
    # 结构行照旧
    assert "结构：做了什么 / 能玩什么或看到什么 / 一个亮点。" in text


def test_document_prompt_keeps_the_courseware_structure_and_gains_the_provenance_rule() -> None:
    """课件那条刚在线上验过是对的：结构不动，只多一条对全体生效的出处约束。"""
    outline = {
        "kind": "pptx",
        "slides": [
            {"title": "第一课时 · 认识植物的根", "bullets": ["根能固定植物", "根能吸收水分和无机盐"]},
            {"title": "第二课时 · 叶子为什么是绿的", "bullets": ["叶绿体里含有叶绿素", "叶绿素能吸收光能"]},
        ],
    }
    text = prompts.summary_prompt(title="神奇的植物世界", kind="document", prompt="给三年级学生讲讲植物的根和叶", outline=outline)

    assert "这份课件分成哪几个部分" in text and "一个特点" in text
    assert prompts.SUMMARY_PROVENANCE_RULE in text
    assert "找不到出处的一律不写" in text
    # 课件结构里不许出现「能玩」——它没有能玩的东西，问了就要编
    assert "能玩" not in text
    # 课件材料充足，字数区间不动
    assert "80–120 字" in text


def test_image_structure_is_untouched_by_the_provenance_rule() -> None:
    """其它 kind 的结构原文保留，出处约束只是额外的一行。"""
    text = prompts.summary_prompt(title="小狐狸", kind="image", prompt="画一只在雪地里的小狐狸")

    assert "结构：做了什么 / 能玩什么或看到什么 / 一个亮点。" in text
    assert "这份课件分成哪几个部分" not in text


def test_material_thinness_threshold_is_shared_with_the_helper() -> None:
    """门槛是「标题 + 原话不足 20 字，且没有提纲」。"""
    assert prompts.SUMMARY_THIN_MATERIAL_CHARS == 20
    assert prompts._material_is_thin(title="继续完成。", prompt="", outline_text="") is True
    assert prompts._material_is_thin(title="海底世界网页", prompt="做一个海底世界网页，有鱼群和珊瑚", outline_text="") is False
    # 有提纲就算材料充足：提纲是「页标题 + 要点」，信息密度远高于字数
    assert prompts._material_is_thin(title="课件", prompt="", outline_text="课堂小结") is False


# ---------------------------------------------------------------------------
# 网页正文摘要：把 HTML 压成材料
# ---------------------------------------------------------------------------

#: 线上网页作品的真实形态：一大段 CSS + 一大段 JS，正文只有两三行。
REAL_WEBPAGE_HTML = """<!DOCTYPE html>
<html lang="zh-CN"><head>
<meta charset="utf-8">
<style>
body { margin: 0; font-family: "PingFang SC", sans-serif; }
.story-card::after { content: ""; display: block; clear: both; }
</style>
<script>
var counter = 0;
function tick() { counter += 1; requestAnimationFrame(tick); }
document.addEventListener("click", function () { counter = 0; });
</script>
</head>
<body>
<h1>世说新语</h1>
<p>收录三十则魏晋人物故事，按主题分组，每则配白话解说。</p>
<p>页面分成德行、言语、政事三个板块，每一则都能翻到下一页。</p>
</body></html>
"""


def test_page_digest_drops_scripts_and_styles_but_keeps_the_visible_text() -> None:
    """网页正文的 CSS / JS 绝不能进材料：它们是纯噪音，还会教模型写代码腔。"""
    text = prompts.page_digest(REAL_WEBPAGE_HTML)

    # 可见中文必须留下
    assert "世说新语" in text
    assert "收录三十则魏晋人物故事" in text
    assert text.startswith("可见文字：")
    # CSS 规则、JS 变量与事件绑定一个都不许漏出来
    assert "margin" not in text
    assert "font-family" not in text
    assert "display: block" not in text
    assert "var counter" not in text
    assert "requestAnimationFrame" not in text
    assert "addEventListener" not in text
    # 标签本身也不能当文字留下
    assert "<p>" not in text and "<h1>" not in text
    # 整段摘要不许超 400 字
    assert len(text) <= prompts.PAGE_DIGEST_MAX_CHARS


def test_page_digest_truncates_long_text_with_an_ellipsis() -> None:
    """正文很长时只取前 300 字，截断处补「…」，省略号算在 300 之内。"""
    html = "<html><body><p>" + "魏晋人物故事" * 200 + "</p></body></html>"

    text = prompts.page_digest(html)
    body = text[len(prompts.PAGE_DIGEST_TEXT_PREFIX):]

    assert body.endswith("…")
    assert len(body) == prompts.PAGE_DIGEST_TEXT_CHARS
    assert len(text) <= prompts.PAGE_DIGEST_MAX_CHARS


@pytest.mark.parametrize(
    "html",
    ["", "   ", "\n\t  \n", "<div></div>", "<div><span>  </span></div>", "<html><body></body></html>"],
)
def test_page_digest_returns_empty_for_pages_without_visible_text(html: str) -> None:
    """空壳页面必须返回空串，让上层走薄材料分支；返回「可见文字：」是个假信号。"""
    assert prompts.page_digest(html) == ""


def test_page_digest_returns_empty_when_visible_text_is_too_short() -> None:
    """剥完不足 20 字按「没有正文」处理：一行「首页」撑不起一段简介。"""
    assert prompts.PAGE_DIGEST_MIN_VISIBLE_CHARS == 20
    assert prompts.page_digest("<div>首页</div>") == ""
    assert prompts.page_digest("<div>" + "字" * prompts.PAGE_DIGEST_MIN_VISIBLE_CHARS + "</div>") != ""


def test_page_digest_describes_only_the_interactions_the_page_really_has() -> None:
    """「页面组成」是检测到才写的；没有就说没有，绝不能默认给一句。"""
    rich = "<html><body><p>海底探险，可以点按钮下潜，背景里有海浪的声音。</p><canvas id=\"c\"></canvas><button>下潜</button><audio src=\"a.mp3\"></audio></body></html>"
    rich_text = prompts.page_digest(rich)

    assert "画布" in rich_text
    assert "按钮" in rich_text
    assert "音频" in rich_text
    assert prompts.PAGE_DIGEST_FEATURE_PREFIX in rich_text
    assert rich_text.startswith("可见文字：")

    plain = "<html><body><h1>世说新语</h1><p>收录三十则魏晋人物故事，按主题分组，每则配白话解说。</p></body></html>"
    plain_text = prompts.page_digest(plain)

    assert "画布" not in plain_text
    assert "按钮" not in plain_text
    assert "音频" not in plain_text
    # 一项都没命中时不留空的「页面组成：」
    assert prompts.PAGE_DIGEST_FEATURE_PREFIX not in plain_text


@pytest.mark.parametrize(
    ("snippet", "label"),
    [
        ("<canvas id=\"c\"></canvas>", "画面用画布绘制"),
        ("<script>requestAnimationFrame(loop)</script>", "画面用画布绘制"),
        ("<button>下一则</button>", "有可点击的按钮"),
        ("<div onclick=\"next()\">下一则</div>", "有可点击的按钮"),
        ("<audio src=\"a.mp3\"></audio>", "带音频"),
        ("<p>答对一题得十分，右上角显示积分。</p>", "有计分"),
        ("<p>一共三个关卡，过关后才能继续。</p>", "分关卡"),
    ],
)
def test_page_digest_feature_probes_match_the_real_markup(snippet: str, label: str) -> None:
    """每条探测串都要有对应断言：改掉任何一个特征串都要有测试挂掉。"""
    html = "<html><body><p>海底探险的小页面，能看到鱼群和珊瑚，还有水面上的光。</p>" + snippet + "</body></html>"

    assert label in prompts.page_digest(html)


def test_page_digest_only_reads_the_first_two_megabytes_of_a_huge_page() -> None:
    """线上最大 58MB：对全文连跑四遍正则会卡住 worker，所以先截断。"""
    assert prompts.PAGE_DIGEST_INPUT_MAX_CHARS == 2 * 1024 * 1024
    head = "<html><body><p>开头是真实的正文内容，可以点按钮往下看。</p><p>" + "甲" * prompts.PAGE_DIGEST_INPUT_MAX_CHARS
    html = head + "</p><p>尾部标记文字不该进材料</p></body></html>"
    assert len(html) > prompts.PAGE_DIGEST_INPUT_MAX_CHARS

    text = prompts.page_digest(html)

    assert text.startswith("可见文字：开头是真实的正文内容")
    assert "尾部标记文字" not in text
    assert len(text) <= prompts.PAGE_DIGEST_MAX_CHARS


def test_page_digest_survives_an_unclosed_script_tag() -> None:
    """被截断的 HTML 只剩一个「<script>」时，后面的 JS 按浏览器语义都算脚本正文。"""
    html = "<html><body><h1>世说新语</h1><p>收录三十则魏晋人物故事，按主题分组，每则配白话解说。</p><script>var leaked = 1;"

    text = prompts.page_digest(html)

    assert "世说新语" in text
    assert "leaked" not in text


# ---------------------------------------------------------------------------
# 兜底：可见文字不够时读尾部窗口里的中文串
# ---------------------------------------------------------------------------


def test_page_digest_falls_back_to_a_tail_window_for_spa_bundles() -> None:
    """《水浒外传》的真实形态：正文在 6.3MB 文件的最后，只取前 2MB 永远取不到。

    构造等价样本：2MB+ 的 ``<script>`` 填充（头部窗口里这个 script 还没闭合，
    可见文字因此为空）+ 尾部 30 个中文串。
    """
    filler = "<script>" + "var a=1;" * 300_000 + "</script>"
    tail = "".join(f"<p>第{index}回讲的是好汉们的旧事，细细说来。</p>" for index in range(30))
    html = "<html><body>" + filler + tail + "</body></html>"
    # 关键前提：正文整段落在头部 2MB 窗口之外，主路径永远看不到它
    assert len(filler) > prompts.PAGE_DIGEST_INPUT_MAX_CHARS
    assert html.index("<p>第0回") > prompts.PAGE_DIGEST_INPUT_MAX_CHARS

    text = prompts.page_digest(html)

    assert text.startswith(prompts.PAGE_DIGEST_FALLBACK_PREFIX)
    assert "好汉们的旧事" in text
    assert len(text) <= prompts.PAGE_DIGEST_MAX_CHARS
    # 兜底只读中文串，不许把脚本源码带出来
    assert "var a=1" not in text and "<p>" not in text


def test_page_digest_keeps_only_one_of_two_adjacent_duplicate_runs() -> None:
    """相邻重复只留一个：实测样本里「水浒外传」连着出现两次，全留等于白占预算。"""
    html = (
        "<html><body><div id=\"root\"></div><script>"
        'var t=["世说新语","世说新语","名士故事集锦","魏晋人物三十则","每则配白话解说"];'
        "</script></body></html>"
    )

    text = prompts.page_digest(html)

    assert text.startswith(prompts.PAGE_DIGEST_FALLBACK_PREFIX)
    assert text.count("世说新语") == 1, text
    assert "名士故事集锦" in text
    # 不是全局去重：后面的串顺序照旧
    assert text.index("名士故事集锦") < text.index("魏晋人物三十则")


def test_page_digest_fallback_yields_nothing_for_a_page_without_chinese() -> None:
    """纯英文 / 纯符号页没有中文串可抽，兜底也必须返回空串走薄材料分支。"""
    html = "<html><body><div id=\"root\"></div><script>var a=\"hello world\";load();</script></body></html>"

    assert prompts.page_digest(html) == ""
    assert prompts.page_digest("<html><body><div id=\"root\"></div><script>var a=\"!!!\";</script></body></html>") == ""


# ---------------------------------------------------------------------------
# 兜底的代码词黑名单
# ---------------------------------------------------------------------------


def test_fallback_drops_build_script_comments_that_are_not_page_content() -> None:
    """木兰诗实测：尾部窗口混着构建脚本注释，模型会把它们当正文讲一通代码。

    原始摘要（未过滤）：「离线引导：base64 · 必须跑在业务脚本之前，业务脚本一上来
    就要 · 解完就丢，别留着占两份内存 · 章节数据 · 停机叹息 · 木兰当户织 …」。
    """
    script = (
        "<script>var s=["
        '"离线引导：base64",'
        '"必须跑在业务脚本之前，业务脚本一上来就要先用它",'
        '"解完就丢，别留着占两份内存",'
        '"章节数据",'
        '"停机叹息",'
        '"木兰当户织",'
        '"唧唧复唧唧，木兰当户织。",'
        '"夜深机杼声止，唯余叹息。军帖如雪，卷卷皆是父名。"'
        "];</script>"
    )
    html = "<html><body><div id=\"root\"></div>" + script + "</body></html>"

    text = prompts.page_digest(html)

    assert text.startswith(prompts.PAGE_DIGEST_FALLBACK_PREFIX)
    for banned in ("脚本", "内存", "base64", "数据"):
        assert banned not in text, (banned, text)
    # 真·作品内容一个字都不能丢
    assert "停机叹息" in text
    assert "木兰当户织" in text


def test_the_denylist_only_applies_to_the_fallback_path() -> None:
    """黑名单只在兜底生效：可见文字里有「数据」「文件」是正常内容，不许剥。"""
    html = (
        "<html><body><h1>教材数据观察</h1>"
        "<p>这份页面把教材数据和文件整理在一起，每一章都能看到统计表格和历史记录。</p>"
        "</body></html>"
    )

    text = prompts.page_digest(html)

    assert text.startswith(prompts.PAGE_DIGEST_TEXT_PREFIX)
    assert "教材数据" in text and "文件" in text


def test_denylist_filter_runs_before_the_adjacent_dedupe() -> None:
    """先丢代码词、再去相邻重复：被丢掉的串不能「隔着」一个被丢的串凑成相邻。"""
    script = (
        "<script>var s=["
        '"世说新语",'
        '"构建配置",'  # 命中黑名单，丢掉
        '"世说新语",'  # 过滤后与上一条相邻 → 只留一个
        '"名士故事集锦",'
        '"魏晋人物三十则",'
        '"每则配白话解说"'
        "];</script>"
    )
    html = "<html><body><div id=\"root\"></div>" + script + "</body></html>"

    text = prompts.page_digest(html)

    assert text.count("世说新语") == 1, text
    assert "构建配置" not in text
    assert "名士故事集锦" in text


def test_fallback_returns_empty_when_every_run_is_filtered_out() -> None:
    """整页只有代码词 → 过滤后不足 20 字，仍走薄材料分支。"""
    script = '<script>var s=["构建配置","编译参数","缓存接口","回调函数"];</script>'
    html = "<html><body><div id=\"root\"></div>" + script + "</body></html>"

    assert prompts.page_digest(html) == ""


def test_the_denylist_is_plain_substring_matching() -> None:
    """朴素子串匹配，没有白名单豁免：串里出现任一代码词就整串丢掉。"""
    assert "脚本" in prompts.PAGE_CJK_RUN_DENYLIST
    assert "数据" in prompts.PAGE_CJK_RUN_DENYLIST
    runs = prompts._page_cjk_runs('var s=["这是一段普通的正文内容","业务脚本一上来就要先用它"];')

    assert runs == ["这是一段普通的正文内容"]


@pytest.mark.parametrize(
    "name",
    [
        "web---xiao/web-世说新语-xiao/index.html",
        "3d/3D 太阳系/3d-solar-system.html",
        "asset-0cd8dace0305/玉兔登月记/index.html",
        "web---xiao/web-古诗文旅行-xiao/index.html",
    ],
)
def test_pages_with_visible_text_never_take_the_fallback_path(name: str) -> None:
    """回归锁：有肉眼可见文字的页面必须走主路径，输出前缀是「可见文字：」。

    兜底一旦误触发，这四件作品的摘要会从「世说新语 · 名士故事长卷 …」变成脚本里的
    变量名与提示语——线上已经验过的主路径成果会整体回退。
    """
    path = Path("apps/web/public/imported") / name
    if not path.is_file():
        pytest.skip(f"示例页面不在仓库里：{name}")

    text = prompts.page_digest(path.read_text(encoding="utf-8", errors="replace"))

    assert text.startswith(prompts.PAGE_DIGEST_TEXT_PREFIX), text[:40]
    assert prompts.PAGE_DIGEST_FALLBACK_PREFIX not in text
    assert len(text) <= prompts.PAGE_DIGEST_MAX_CHARS


def test_the_solar_system_page_digest_is_byte_for_byte_what_it_was() -> None:
    """主路径逐字节锁死：加兜底之前与之后，同一份 HTML 的产出必须一字不差。"""
    path = Path("apps/web/public/imported/3d/3D 太阳系/3d-solar-system.html")
    if not path.is_file():
        pytest.skip("示例页面不在仓库里")

    text = prompts.page_digest(path.read_text(encoding="utf-8", errors="replace"))

    assert text == (
        "可见文字：3D 太阳系模型 - 小学科学课演示 操作说明 左键拖动 旋转视角 滚轮 拉近 / 拉远 "
        "右键拖动 平移画面 | 页面组成：画面用画布绘制、有可点击的按钮"
    )


def test_page_digest_unescapes_entities_after_stripping_tags() -> None:
    """``&amp;`` 要还原成 ``&``；``&lt;div&gt;`` 是可见的字面文字，不能被当成标签删掉。"""
    html = "<html><body><p>甲&amp;乙&amp;丙，丁&lt;div&gt;戊，一共四组以上的可见文字。</p></body></html>"

    text = prompts.page_digest(html)

    assert "甲&乙&丙" in text
    assert "&lt;" not in text and "&amp;" not in text
    assert "<div>" in text


def test_page_digest_keeps_plain_visible_text() -> None:
    """最普通的一页：标题 + 一段正文，原样留下来，前面加 ``可见文字：``。"""
    text = prompts.page_digest("<html><body><h1>世说新语</h1><p>三十则名士故事，按主题分组，每则配白话解说。</p></body></html>")

    assert text.startswith(prompts.PAGE_DIGEST_TEXT_PREFIX)
    assert "世说新语" in text
    assert "三十则名士故事" in text


def test_page_digest_strips_emoji_and_decorative_glyphs() -> None:
    """线上真实导入页的标题里全是 emoji，照抄进摘要会把自己打进模板句。

    复现的两件作品：``3D 太阳系模型 🪐``、``玉兔登月记 🌕 📝 🔢 📕 🚀 ❤️❤️❤️ 🔊``，
    以及图标字体掉出来的 ``‹ › ▣ ▲ ■ ＋ －``。这些字符一旦进摘要，模型就会照抄进
    简介，``summary_violations`` 命中「含 emoji」，两次重写都不过就落成模板句——
    加了正文反而更差。
    """
    html = (
        "<html><body>"
        "<h1>3D 太阳系模型 - 小学科学课演示 \U0001fa90</h1>"
        "<p>\U0001f315 \U0001f4dd \U0001f522 \U0001f4d5 \U0001f680 \u2764\ufe0f\u2764\ufe0f\u2764\ufe0f \U0001f50a</p>"
        "<p>\u2039上一步 \u25a3 \u25b2 \u25a0 \uff0b\uff0d 下一步\u203a 左键拖动 旋转视角 滚轮 拉近 / 拉远</p>"
        "</body></html>"
    )

    text = prompts.page_digest(html)

    # 1. 一个 emoji 都不许剩（🪐 在 U+1F000 之后，❤️ 是 U+2764 + U+FE0F）
    assert not any(ord(character) > 0x1F000 for character in text), text
    assert "\u2764" not in text and "\ufe0f" not in text, text
    # 2. 摘要必须过得了简介那道 emoji 校验，否则等于自己给自己埋雷
    assert prompts._EMOJI_PATTERN.search(text) is None, text
    # 3. 装饰字形也剥干净
    for glyph in prompts._PAGE_NOISE_CHARS:
        assert glyph not in text, (glyph, text)
    # 4. 真内容一个字都不能丢
    assert "3D 太阳系模型" in text
    assert "左键拖动 旋转视角" in text
    # 5. 剥完不留双空格
    assert "  " not in text


def test_page_digest_keeps_arrows_that_carry_meaning() -> None:
    """``← → ↑ ↓`` 在操作说明里有语义，不能跟 emoji 一起剥掉。

    配合校验器那边「箭头不算 emoji」的改动：摘要留下箭头，就不再有任何一环把它打回
    模板句。
    """
    text = prompts.page_digest("<html><body><p>用方向键 ← → ↑ ↓ 控制小车，空格键加速。</p></body></html>")

    assert "←" in text and "→" in text and "↑" in text and "↓" in text


def test_the_emoji_checker_still_catches_real_emoji() -> None:
    """箭头被移出 emoji 区间后，真 emoji 一个都不能漏。

    背景：``_EMOJI_PATTERN`` 原先含 ``\\U00002190-\\U000021ff``，把「点这里 → 出现结果」
    判成「含 emoji」，一路把合格简介打回模板句。箭头不是 emoji，孩子这么写很正常。
    """
    template = "页面把海底世界做成可以点的场景，点一下海里的动物会发出声音{}，操作很顺手。"

    # 箭头不再算 emoji：这条简介必须零违规
    assert prompts.summary_violations(template.format(" → 出现一群小鱼")) == []

    # 真 emoji 仍然要拦住，一个都不能少
    for emoji in ("\U0001f600", "\U0001f389", "\u2764\ufe0f", "\U0001fa90"):
        problems = prompts.summary_violations(template.format(emoji))
        assert any("emoji" in problem for problem in problems), (emoji, problems)


def test_the_emoji_checker_does_not_flag_arrows_in_titles() -> None:
    """标题校验同用这个区间：标题里出现「A→B」也不能被判 emoji。"""
    assert not any("emoji" in problem for problem in prompts.title_violations("石头→剪刀→布"))


@pytest.mark.parametrize("glyph", ["\u2665", "\u2660", "\u2663", "\u2605", "\u2606", "\u2713", "\u2728", "\u25a0", "\u25cf"])
def test_page_digest_strips_bmp_symbols_too(glyph: str) -> None:
    """BMP 里的符号（♥ ♠ ♣ ★ ☆ ✓ ✨ ■ ●）同样要剥，它们不在 emoji 平面里。"""
    text = prompts.page_digest(f"<html><body><p>海底探险的小页面，能看到鱼群和珊瑚，还有水面上的光{glyph}。</p></body></html>")

    assert glyph not in text, text
    assert "鱼群和珊瑚" in text


@pytest.mark.parametrize("punctuation", ["，", "。", "、", "：", "；", "！", "？", "（", "）", "《", "》", "「", "」", "·", "—", "·"])
def test_page_digest_never_strips_chinese_punctuation(punctuation: str) -> None:
    """CJK 标点与全角括号一个都不能剥——剥掉整句话就读不通了。

    ``_PAGE_NOISE_CHARS`` 刻意按实测字符列、不按区间剥，就是为了不碰
    ``\\u3000-\\u303F`` / ``\\uFF00-\\uFFEF``。
    """
    text = prompts.page_digest(f"<html><body><p>世说新语{punctuation}收录三十则名士故事{punctuation}每则配白话解说。</p></body></html>")

    assert punctuation in text, text


def test_page_digest_has_no_symbols_left_but_keeps_chinese() -> None:
    """区间断言：剥完只剩汉字 / 箭头 / 常见标点 / 拉丁字母数字，没有任何符号块字符。

    注意不能写成 ``not any(ord(c) > 0x2500 ...)``：汉字本身就在 U+4E00 以上
    （「世」= U+4E16），那个写法对任何中文摘要都恒假。这里按**区间**判。
    """
    text = prompts.page_digest(REAL_WEBPAGE_HTML + "\U0001fa90\u2764\ufe0f\u25a3\u2039\u203a")

    def is_symbol(character: str) -> bool:
        code = ord(character)
        return (
            0x1F000 <= code <= 0x1FAFF  # emoji 平面
            or 0x1F1E6 <= code <= 0x1F1FF  # 区域指示符
            or 0x2600 <= code <= 0x27BF  # 杂项符号 + Dingbats（♥ ★ ✓ ✨）
            or 0x2B00 <= code <= 0x2BFF
            or 0x2500 <= code <= 0x25FF  # 几何图形（▣ ■ ● ○）
            or 0x2039 <= code <= 0x203A  # ‹ ›
            or code in {0xFE0F, 0x200D}
        )

    leftovers = [character for character in text if is_symbol(character)]
    assert leftovers == [], leftovers
    # 汉字一个都没被误伤
    assert "世说新语" in text


@pytest.mark.parametrize(
    "html",
    ["<div>\U0001f389\U0001f389\U0001f389</div>", "<div> \u2764\ufe0f \u2764\ufe0f </div>", "<p>\U0001f680</p>"],
)
def test_page_digest_returns_empty_for_emoji_only_pages(html: str) -> None:
    """只有 emoji 的页面剥完是空串：必须返回 ``""`` 走薄材料分支，不能返回「可见文字：」。"""
    assert prompts.page_digest(html) == ""


def test_page_digest_caps_a_ten_thousand_character_page() -> None:
    """一万字的正文也只取前 300 字，整体不超 400。"""
    text = prompts.page_digest("<html><body><p>" + "文" * 10000 + "</p></body></html>")

    assert len(text) <= prompts.PAGE_DIGEST_MAX_CHARS
    assert text.endswith("…")


def test_page_digest_handles_a_three_megabyte_page_quickly() -> None:
    """长度守卫的性能断言：守卫一旦被删掉，这条会因耗时超标而挂。"""
    html = "<html><body><p>" + "文" * (3 * 1024 * 1024) + "</p></body></html>"

    started = time.perf_counter()
    text = prompts.page_digest(html)
    elapsed = time.perf_counter() - started

    assert len(text) <= prompts.PAGE_DIGEST_MAX_CHARS
    assert elapsed < 1.0, f"3MB 正文耗时 {elapsed:.2f}s，长度守卫可能被删了"


# ---------------------------------------------------------------------------
# 正文摘要进提示词
# ---------------------------------------------------------------------------


def test_summary_prompt_carries_the_page_digest_and_keeps_the_full_length_target() -> None:
    """有正文就是材料充足：不许再降到 60–90 字。"""
    digest = prompts.page_digest(REAL_WEBPAGE_HTML)
    text = prompts.summary_prompt(title="世说新语", kind="webpage", prompt="继续完成。", page_digest=digest)

    assert "页面实际内容（仅供理解，不要照抄）：" in text
    assert "收录三十则魏晋人物故事" in text
    # 材料充足 → 走 80–120，且不带薄材料的写法要求
    assert "80–120 字" in text
    assert "60–90 字" not in text
    assert "不要补细节" not in text


def test_page_digest_line_sits_between_the_prompt_and_the_outline() -> None:
    """材料顺序：标题 → 需求原话 → 页面实际内容 → 内容提纲。"""
    text = prompts.summary_prompt(
        title="火山",
        kind="document",
        prompt="讲讲火山",
        outline={"slides": [{"title": "为什么会喷发"}]},
        page_digest="可见文字：收录三十则魏晋人物故事",
    )
    lines = text.splitlines()
    index_prompt = next(i for i, line in enumerate(lines) if line.startswith("创作者当时的需求"))
    index_digest = next(i for i, line in enumerate(lines) if line.startswith("页面实际内容"))
    index_outline = next(i for i, line in enumerate(lines) if line.startswith("作品内容提纲"))

    assert index_prompt < index_digest < index_outline


def test_summary_prompt_without_a_digest_is_byte_identical_to_before() -> None:
    """空串必须与改动前完全一致——包括「继续完成。」仍走 60–90 字。"""
    text = prompts.summary_prompt(title="会移动的积木城堡", kind="webpage", prompt="继续完成。")

    assert "页面实际内容" not in text
    assert "60–90 字" in text
    assert "80–120 字" not in text
    assert "不要补细节" in text


def test_the_provenance_rule_is_told_that_the_page_digest_is_also_a_source() -> None:
    """出处约束只列了「标题 / 需求 / 提纲」三处，正文摘要是第四处。

    不补这一句，模型会照着「只有在三处里找得到的才写」把刚喂进去的正文当成不能用，
    于是继续写「页面围绕某主题展开」——这一轮的改动就白做了。
    常量本身一个字不改（上一轮刚在线上验过），只在有正文时追加一句。
    """
    digest = prompts.page_digest(REAL_WEBPAGE_HTML)
    with_digest = prompts.summary_prompt(title="世说新语", kind="webpage", prompt="继续完成。", page_digest=digest)
    without_digest = prompts.summary_prompt(title="世说新语", kind="webpage", prompt="继续完成。")

    assert prompts.SUMMARY_PAGE_DIGEST_PROVENANCE_HINT in with_digest
    assert "「页面实际内容」同样是出处" in with_digest
    assert prompts.SUMMARY_PAGE_DIGEST_PROVENANCE_HINT not in without_digest
    # 原先那条约束在这两种情况下都必须在
    assert prompts.SUMMARY_PROVENANCE_RULE in with_digest
    assert prompts.SUMMARY_PROVENANCE_RULE in without_digest
    # 读者定位仍然是最后一行
    assert with_digest.splitlines()[-1] == "读者是小学 3 到 6 年级学生的家长。"


def test_the_digest_label_is_not_duplicated_inside_the_instruction() -> None:
    """摘要自带「可见文字：」，提示词那行自带「页面实际内容（…）：」，不能叠在一起。

    产出格式（``page_digest`` 的返回值）一个字不改——校验器那边还在按原样吃——
    只在拼接处剥掉标签。
    """
    digest = prompts.page_digest(REAL_WEBPAGE_HTML)
    assert digest.startswith(prompts.PAGE_DIGEST_TEXT_PREFIX)  # 对外格式不变

    text = prompts.summary_prompt(title="世说新语", kind="webpage", prompt="继续完成。", page_digest=digest)

    assert "不要照抄）：可见文字：" not in text
    assert "页面实际内容（仅供理解，不要照抄）：世说新语" in text
    # 「页面组成」那一段还在（只剥开头的标签，不截断后半段）
    assert "页面组成：" in text


def test_the_fallback_label_is_not_duplicated_inside_the_instruction() -> None:
    """兜底摘要的壳是「页面文字：」，拼进提示词时同样要剥掉。

    只认「可见文字：」的话，走兜底的 SPA 作品会在提示词里叠成
    「…不要照抄）：页面文字：水浒外传…」——主路径修好了、兜底路径又漏一个。
    """
    digest = "页面文字：水浒外传 · 吴用巧计请卢俊义 · 上图下文连环画 | 页面组成：有可点击的按钮"
    text = prompts.summary_prompt(title="水浒外传", kind="webpage", prompt="继续完成。", page_digest=digest)

    assert "不要照抄）：页面文字：" not in text
    assert "页面实际内容（仅供理解，不要照抄）：水浒外传 · 吴用巧计请卢俊义" in text
    assert "页面组成：" in text
    # 兜底摘要也算材料充足
    assert "80–120 字" in text


def test_a_digest_that_is_only_a_label_counts_as_no_material() -> None:
    """只有壳没有正文时不许拼出空材料行，也不许因此把材料判成充足。"""
    for label in (prompts.PAGE_DIGEST_TEXT_PREFIX, prompts.PAGE_DIGEST_FALLBACK_PREFIX):
        text = prompts.summary_prompt(title="继续完成。", kind="webpage", prompt="", page_digest=label)

        assert "页面实际内容" not in text, label
        # 剥完是空串 → 仍旧走薄材料分支
        assert "60–90 字" in text, label


def test_the_digest_body_helper_handles_every_input_shape() -> None:
    """``_digest_body`` 的输入形态：空、纯空白、两种壳、不带壳。"""
    assert prompts._digest_body("") == ""
    assert prompts._digest_body("   ") == ""
    assert prompts._digest_body("可见文字：") == ""
    assert prompts._digest_body("页面文字：") == ""
    assert prompts._digest_body("可见文字：世说新语 · 名士故事") == "世说新语 · 名士故事"
    assert prompts._digest_body("页面文字：水浒外传 · 吴用巧计请卢俊义") == "水浒外传 · 吴用巧计请卢俊义"
    assert prompts._digest_body("世说新语 · 名士故事") == "世说新语 · 名士故事"
    assert prompts._digest_body("可见文字：甲 | 页面组成：带音频") == "甲 | 页面组成：带音频"
    # 只剥开头的壳，正文中间出现同样的字不动
    assert prompts._digest_body("甲：可见文字：乙") == "甲：可见文字：乙"


def test_markdown_markers_in_a_summary_are_flagged() -> None:
    """前端按纯文本渲染 summary：写成 ``**水浒外传**`` 家长手机上就看见两个星号。

    线上实测出过一次（水浒外传那件以 ``**水浒外传**把《水浒传》里…`` 开头）。
    """
    bold = "**水浒外传**把《水浒传》里吴用请卢俊义的故事做成了上图下文的连环画，孩子可以一页页翻着看。"
    underscore = "__水浒外传__把《水浒传》里吴用请卢俊义的故事做成了上图下文的连环画，孩子可以翻着看。"

    for text in (bold, underscore):
        problems = prompts.summary_violations(text)
        assert any("Markdown" in problem for problem in problems), (text, problems)


@pytest.mark.parametrize(
    "text",
    [
        "# 水浒外传\n把《水浒传》里吴用请卢俊义的故事做成了上图下文的连环画，孩子可以一页页翻着看。",
        "- 水浒外传把故事做成了连环画，配着文字讲卢员外和府里大象的趣事，孩子可以一页页翻。",
        "* 水浒外传把故事做成了连环画，配着文字讲卢员外和府里大象的趣事，孩子可以一页页翻。",
        "> 水浒外传把故事做成了连环画，配着文字讲卢员外和府里大象的趣事，孩子可以一页页翻。",
    ],
)
def test_markdown_line_prefixes_are_flagged(text: str) -> None:
    problems = prompts.summary_violations(text)

    assert any("Markdown" in problem for problem in problems), problems


def test_a_single_asterisk_is_not_markdown() -> None:
    """单个 ``*`` 是正常字符，判成 Markdown 就是误伤。"""
    for text in (
        "页面里有一个小画板，点这里 * 一下就会换一张图，孩子可以自己挑喜欢的动物涂颜色。",
        "这件网页作品把故事分成七个小节，每节之间用 - 号隔开，读起来一段接一段很清楚。",
    ):
        assert not any("Markdown" in problem for problem in prompts.summary_violations(text)), text


def test_the_prompt_bans_markdown_so_the_model_does_not_need_a_rewrite() -> None:
    """校验器能拦，但每次都要多花一轮模型调用；提示词里先点名禁止。"""
    text = prompts.summary_prompt(title="水浒外传", kind="webpage", prompt="继续完成。")

    assert "禁止使用 Markdown" in text
    assert "**加粗**" in text


def test_material_thinness_treats_a_digest_as_enough_material() -> None:
    """薄材料判定放宽：有正文摘要就不算薄。"""
    assert prompts._material_is_thin(title="继续完成。", prompt="", outline_text="", page_digest="") is True
    assert prompts._material_is_thin(title="继续完成。", prompt="", outline_text="", page_digest="可见文字：收录三十则魏晋人物故事") is False


def test_the_digest_counts_as_a_source_for_details_it_really_mentions() -> None:
    """摘要本身是出处：页面里写着「声音」，简介写「音效」就不该被判编造。

    没有这条，新加的正文材料会被自己的校验器打死：模型照着正文写了真话，却被判
    「疑似编造」，一路降级成模板句——比不加正文还糟。
    """
    digest = "可见文字：点一下海里的动物会发出不同的声音，画面上有鱼群和珊瑚。"
    summary = "页面把海底世界做成了可以点的场景，点一下海里的动物会发出不同的声音，画面里还有鱼群和珊瑚，操作时带着轻柔的音效。"
    prompt = "继续完成。"

    assert any("音效" in problem for problem in prompts.summary_violations(summary, prompt=prompt, title="海底世界网页"))
    # 有了正文摘要，同一个词就有出处了
    assert prompts.summary_violations(summary, prompt=prompt, title="海底世界网页", material=digest) == []


def test_the_digest_counts_as_a_source_for_level_progress_it_mentions() -> None:
    """同一个道理再验一遍「关卡 / 过关」这一档：它们在有正文的页面上是常态。"""
    digest = "可见文字：一共三个关卡，过关之后才能进入下一部分。"
    summary = "网页分成三部分，每一部分都要逐关往下走，答对才能继续。"
    prompt = "继续完成。"

    assert any("逐关" in problem for problem in prompts.summary_violations(summary, prompt=prompt, title="海底世界网页"))
    assert prompts.summary_violations(summary, prompt=prompt, title="海底世界网页", material=digest) == []


def test_score_words_are_not_in_the_invention_list_at_all() -> None:
    """记录一条边界：``计分`` / ``积分`` / ``得分`` 从来不在词表里。

    词表只有 渐变 / 光晕 / 粒子 / 音效 / 配乐 / 逐关 六档（见 ``SUMMARY_INVENTION_SOURCES``），
    所以「简介写「有计分」会被判编造」这个前提不成立——真正会踩雷的是「音效」「逐关」
    这类。这条测试把边界钉死，免得以后有人照着错误的假设去改词表。
    """
    assert "计分" not in prompts.SUMMARY_INVENTION_SOURCES
    assert "积分" not in prompts.SUMMARY_INVENTION_SOURCES
    assert "得分" not in prompts.SUMMARY_INVENTION_SOURCES
    # 没有出处也不会被这条闸门拦：简介里出现「有计分」本身不算编造
    assert prompts.summary_violations("页面右上角有计分，答对一题就加十分，很适合课堂练习用。") == []


# ---------------------------------------------------------------------------
# 疑似编造的程序化兜底
# ---------------------------------------------------------------------------


def test_summaries_claiming_an_unsourced_visual_effect_are_flagged() -> None:
    """提示词是软的：编出来的视觉效果词可枚举，就用词表兜一层。"""
    invented = "打开页面能看到鱼群缓缓移动，画面里飘着细小的粒子，光线会随着下潜深度逐渐变暗，操作时还有轻柔的音效。"

    problems = prompts.summary_violations(invented, prompt="做一个海底世界网页", title="海底世界网页")

    assert any("粒子" in problem for problem in problems), problems
    assert any("音效" in problem for problem in problems), problems
    assert any("疑似编造" in problem for problem in problems), problems


def test_a_transition_word_the_material_never_mentions_is_flagged() -> None:
    """「渐 变效果」正是抽样里那条纯加的细节：原话只说会发光，没说怎么出现。"""
    prompt = "做一个魔法书首页，点击按钮后出现会发光的咒语卡片。"
    invented = "页面打开后是一本魔法书，按下书上的按钮会弹出一张咒语卡片，卡片出现的过程还有渐变效果，很有仪式感。"

    problems = prompts.summary_violations(invented, prompt=prompt, title="魔法书首页")

    assert any("渐变" in problem for problem in problems), problems


def test_a_word_that_the_material_mentions_is_not_flagged() -> None:
    """出自原话的细节必须放过——否则就成了「一刀切不许写细节」。

    「光晕」要能由原话里的「发光」推出：这条正是上一轮抽样里被判为合法的写法。
    """
    prompt = "做一个带渐变效果的魔法书卡片，按下按钮出现会发光的咒语卡片。"
    summary = "页面打开后是一本魔法书，按下按钮会出现一张咒语卡片，卡片出现时用了柔和的渐变，还带一层光晕。"

    assert prompts.summary_violations(summary, prompt=prompt, title="魔法书首页") == []


def test_a_word_that_appears_in_the_title_is_not_flagged() -> None:
    """标题也是出处。"""
    summary = "这是一件3年级同学创作的网页作品，主题是「渐变实验台」，页面里能看到颜色一层层过渡的样子。"

    assert prompts.summary_violations(summary, title="渐变实验台") == []


def test_a_transition_word_sourced_by_dimming_is_not_flagged() -> None:
    """「逐渐变暗」里天然含「渐变」两个字——原话提到变暗就必须放过，否则误杀合法句。"""
    summary = "打开页面能看到鱼群缓缓移动，光线随着下潜深度逐渐变暗，画面层次很清楚，像真的海底一样。"

    assert prompts.summary_violations(summary, prompt="做一个海底世界网页，光线随深度变暗", title="海底世界网页") == []


@pytest.mark.parametrize(
    "summary",
    [
        # 拖动 / 光环 刻意不在词表里：它们是既有语料里的「合法细节」样板句
        "孩子们做了一个可以拖动星球的小网页，点一下星球能看到它的名字和一圈光环。最亮眼的是右上角那颗会自己慢慢转的太阳。",
        "这是一份5年级课堂使用的学习资料，可以逐页浏览要点，每页后面都留了思考题。",
        "这是一件3年级同学创作的网页作品，主题是「太阳系」，点开就能玩，页面上还留了几处能点的小机关。",
    ],
)
def test_the_invention_gate_does_not_kill_legitimate_summaries(summary: str) -> None:
    """误杀测试：现有合格文案（含兜底模板句）必须一条都不能被这道闸门打死。"""
    assert prompts.summary_violations(summary) == []


def test_a_canvas_claim_without_a_canvas_probe_is_flagged() -> None:
    """画布是能程序化判定的：摘要里没有「画面用画布绘制」就说明页面根本没画布。

    2026-11 重排前抽检 6 件，有 2 件（班级宠物养成积分系统、极地救援）在摘要完全没提
    画布的情况下自己写了「用画布绘制」——这是没出处的具体描述，靠词表兜住。
    """
    summary = "这是一份用画布绘制的班级宠物养成积分系统，孩子领养宠物后，靠课堂表现攒积分让它进化。"

    problems = prompts.summary_violations(summary, prompt="继续完成。", title="班级宠物养成积分系统")

    assert any("画布" in problem for problem in problems), problems


def test_a_canvas_claim_backed_by_the_digest_is_not_flagged() -> None:
    """页面真有画布时摘要里会带「画面用画布绘制」，这条必须放过，否则会误杀合法句。"""
    digest = "可见文字：班级宠物养成 · 成长排行榜 | 页面组成：画面用画布绘制、有可点击的按钮"
    summary = "这是一份用画布绘制的班级宠物养成积分系统，孩子领养宠物后，靠课堂表现攒积分让它进化。"

    assert prompts.summary_violations(
        summary, prompt="继续完成。", title="班级宠物", material=digest
    ) == []


@pytest.mark.parametrize("kind", ["webpage", "document", "image", "video", "music", "text"])
@pytest.mark.parametrize("keyword", ["太阳系", ""])
def test_the_invention_gate_does_not_kill_any_template_sentence(kind: str, keyword: str) -> None:
    """兜底句本身必须过得了新闸门，否则会陷入「越兜底越不合格」的死循环。"""
    text = prompts.template_summary(kind=kind, grade=3, keyword=keyword)

    assert prompts.summary_violations(text) == [], text



@pytest.mark.parametrize(
    "bad",
    [
        "这个作品由大模型生成，可以拖动星球，还能看到行星名字，非常适合三年级同学观看学习哦。",
        "本作品充分体现了孩子们的想象力，通过三维方式展现了太阳系的运行规律与行星分布情况。",
        "快来玩这个太阳系网页吧，点击星球就能看到它的名字和一圈漂亮的光环，特别有意思哦哦。",
        "我做了一个太阳系的网页，可以拖动行星，点一下行星还能看到它的名字和一圈光环，很好玩。",
        "孩子们做了一个可以拖动星球的网页 😀，点一下星球能看到名字，最亮眼的是右上角那颗太阳。",
    ],
)
def test_bad_summaries_are_flagged(bad: str) -> None:
    assert prompts.summary_violations(bad) != []


def test_a_good_summary_passes_every_rule() -> None:
    good = "孩子们做了一个可以拖动星球的小网页，点一下星球能看到它的名字和一圈光环。最亮眼的是右上角那颗会自己慢慢转的太阳。"

    assert prompts.summary_violations(good) == []


def test_copied_prompt_is_flagged() -> None:
    prompt = "做一个可以拖动行星的太阳系网页，每颗行星要有自己的名字和一圈光环"
    copied = "做一个可以拖动行星的太阳系网页，每颗行星要有自己的名字和一圈光环，孩子们做得很认真。"

    assert any("照抄" in problem for problem in prompts.summary_violations(copied, prompt=prompt))


def test_length_is_counted_in_chinese_characters_and_latin_words() -> None:
    assert prompts.summary_length("太阳系") == 3
    assert prompts.summary_length("solar system") == 2
    assert prompts.summary_length("太阳系 solar") == 4


def test_too_short_and_too_long_are_flagged() -> None:
    assert prompts.summary_violations("太短了") != []
    assert prompts.summary_violations("字" * (prompts.SUMMARY_MAX_CHARS + 1)) != []


def test_template_summary_follows_the_agreed_sentence() -> None:
    text = prompts.template_summary(kind="webpage", grade=3, keyword="拖动星球")

    assert text == "这是一件3年级同学创作的网页作品，主题是「拖动星球」，点开就能玩，页面上还留了几处能点的小机关。"
    # 兜底句本身必须通过校验，否则会陷入「模板也不合格」的死循环
    assert prompts.summary_violations(text) == []


def test_template_summary_survives_an_empty_keyword() -> None:
    text = prompts.template_summary(kind="document", grade=5, keyword="")

    assert text == "这是一份5年级课堂使用的学习资料，可以逐页浏览要点，每页后面都留了思考题。"
    # 关键词为空时不能留下空引号
    assert "「" not in text and "」" not in text
    assert prompts.summary_violations(text) == []


#: 六个品类各一条；回填脚本会往 50+ 件存量作品里写这些句子，文案要一眼像人写的。
TEMPLATE_KINDS = ("webpage", "document", "image", "video", "music", "text")


@pytest.mark.parametrize("kind", TEMPLATE_KINDS)
@pytest.mark.parametrize("keyword", ["太阳系", ""], ids=["有主题", "无主题"])
def test_every_template_passes_the_validator(kind: str, keyword: str) -> None:
    """防回归：模板句绝不能被子校验器判死（上次的死循环坑）。"""
    text = prompts.template_summary(kind=kind, grade=3, keyword=keyword)

    assert prompts.summary_violations(text) == [], text
    assert 24 <= prompts.summary_length(text) <= 60, (prompts.summary_length(text), text)
    assert text.endswith("。")
    assert text.startswith("这是一")


def test_template_sentences_differ_across_kinds() -> None:
    sentences = {prompts.template_summary(kind=kind, grade=3, keyword="太阳系") for kind in TEMPLATE_KINDS}

    assert len(sentences) == len(TEMPLATE_KINDS), sentences


def test_theme_is_wrapped_in_quotes_so_numbers_never_touch_chinese() -> None:
    text = prompts.template_summary(kind="webpage", grade=3, keyword="太阳系 2.0")

    assert "主题是「太阳系 2.0」" in text
    # 数字后面紧跟的是中文引号而不是汉字
    assert "2.0」" in text
    assert prompts.summary_violations(text) == []


@pytest.mark.parametrize(
    "keyword",
    ["AI 绘画 72", "网页作品 05", "故事作品 12", "作品 · 第二版", "作品 87", "未命名网页作品 3"],
)
@pytest.mark.parametrize("kind", TEMPLATE_KINDS)
def test_fallback_titles_are_never_repeated_as_the_theme(kind: str, keyword: str) -> None:
    """兜底标题本身就是「品类名词 + 序号」，再当主题词会出现「AI 绘画…「AI 绘画 72」」。"""
    text = prompts.template_summary(kind=kind, grade=3, keyword=keyword)

    assert "「" not in text and "」" not in text, text
    assert prompts.summary_violations(text) == []


@pytest.mark.parametrize(
    "keyword",
    ["AI 绘画 72", "网页作品 05", "作品 · 第二版", "作品 87", "故事作品 12", "image 创作作品",
     "太阳系", "我的妈妈", "snake game", "3D 太阳系", "火山为什么会喷发以及岩浆冷却之后形成的岩石类型观察记录表", ""],
)
@pytest.mark.parametrize("kind", TEMPLATE_KINDS)
def test_no_template_sentence_ever_repeats_the_theme_word(kind: str, keyword: str) -> None:
    """全局不变式：引号里的内容不许在引号外再出现一次（同一个词不许出现两次）。"""
    text = prompts.template_summary(kind=kind, grade=4, keyword=keyword)
    quoted = re.search(r"「([^」]*)」", text)

    assert prompts.summary_violations(text) == [], text
    if quoted is not None:
        outside = text.replace(quoted.group(0), "")
        assert quoted.group(1) not in outside, text


@pytest.mark.parametrize("keyword", ["网页作品", "AI 绘画", "image 创作作品"])
def test_generic_keywords_fall_back_to_a_sentence_without_theme(keyword: str) -> None:
    """与品类重复、或只剩通用词的关键词（库里 8 件绘画作品的标题就是「image 创作作品」）不带主题。"""
    text = prompts.template_summary(kind="image", grade=3, keyword=keyword)

    assert "「" not in text and "」" not in text, text
    assert prompts.summary_violations(text) == []


def test_long_keyword_is_truncated_with_an_ellipsis() -> None:
    keyword = "火山为什么会喷发以及岩浆冷却之后形成的岩石类型观察记录表"
    text = prompts.template_summary(kind="document", grade=4, keyword=keyword)

    assert "…」" in text, text
    assert len(keyword) > 20
    assert ("主题是「" + keyword + "」") not in text
    assert prompts.summary_length(text) <= 60
    assert prompts.summary_violations(text) == []


@pytest.mark.parametrize(
    "keyword",
    ["我的妈妈", "AI 对话：帮我写一个保护海洋的故事", "web AI识别展台 xiao"],
)
def test_quoted_titles_keep_their_theme_even_with_first_person_or_ai_wording(keyword: str) -> None:
    """引号里的标题是「被引用的作品名」，不是作者自述，不该被「我 / AI」禁词判死。"""
    text = prompts.template_summary(kind="text", grade=4, keyword=keyword)

    assert f"主题是「{keyword}」" in text
    assert prompts.summary_violations(text) == [], prompts.summary_violations(text)


def test_first_person_narration_outside_quotes_is_still_flagged() -> None:
    """引号豁免只针对引用内容：叙述里的第一人称照样拦。"""
    narrated = "我创作这件作品的时候用积木搭了一个太阳系网页，点一下行星能看到它的名字和距离。"

    assert prompts.summary_violations(narrated) != []
    assert any("我" in problem for problem in prompts.summary_violations(narrated))


def test_ai_narration_outside_quotes_is_still_flagged() -> None:
    bragging = "这个网页由 AI 生成，孩子们做了一个可以拖动星球的太阳系页面，点一下能看到行星名字。"

    assert prompts.summary_violations(bragging) != []
    # 但引号里提到 AI 作品名不算
    assert prompts.summary_violations("这件作品讲的是「AI 识别展台」，孩子用摄像头做了个能认出水果的互动网页。") == []


def test_a_keyword_that_still_breaks_the_validator_degrades_instead_of_leaking() -> None:
    """关键词清洗后为空（纯 emoji）时退化成不带主题的句子，不能留下空引号。"""
    text = prompts.template_summary(kind="text", grade=4, keyword="😀😀")

    assert "「" not in text and "」" not in text, text
    assert prompts.summary_violations(text) == []


@pytest.mark.parametrize(
    "phrase",
    ["邀请朋友一起玩", "我们自己想的点子"],
)
def test_innocent_words_are_not_flagged(phrase: str) -> None:
    """「请」「我」不能按单字全文匹配：会把「邀请」「我们自己想的」正常表达误杀。"""
    text = f"这个网页点开就能玩，页面里那些小机关是{phrase}，每个人都能找到不一样的玩法。"

    assert prompts.summary_violations(text) == [], prompts.summary_violations(text)


@pytest.mark.parametrize(
    "bad",
    [
        "这个太阳系网页做得不错，点开就能拖动行星，请点击右上角的按钮切换行星的名字与距离。",
        "这个太阳系网页做得不错，点开就能拖动行星，请使用鼠标操作，每颗行星都标了名字。",
        "这个太阳系网页做得不错，快请同学上来试一下，每颗行星都标了名字和它到太阳的距离。",
        "我做了一个太阳系的网页，可以拖动行星，点一下能看到每颗行星的名字和它到太阳的距离。",
        "我们自己想的点子都在这个网页里，拖动星球就能看到名字，还有一圈会慢慢转的光环。",
    ],
)
def test_imperatives_and_first_person_are_still_flagged(bad: str) -> None:
    assert prompts.summary_violations(bad) != []


def test_ai_painting_is_the_only_allowed_ai_phrase() -> None:
    # 品类名放行：绘画类兜底句里必然出现「AI 绘画」
    assert prompts.summary_violations("这是一幅3年级同学创作的 AI 绘画，画的是「太阳系」，画面完整，配色明亮又耐看。") == []
    # 但技术炫耀仍然要拦住
    assert prompts.summary_violations("这是一段由 AI 生成的介绍，孩子们做了一个可以拖动星球的网页，点一下就能看到行星名字。") != []


def test_kind_and_grade_helpers() -> None:
    assert prompts.kind_noun("document") == "课件"
    assert prompts.base_noun("document") == "课件"
    assert prompts.grade_band(3, 3) == "小学 3 年级"
    assert prompts.grade_band(3, 6) == "小学 3 到 6 年级"


# ---------------------------------------------------------------------------
# AI 标题：指令与校验
# ---------------------------------------------------------------------------


def test_title_prompt_carries_kind_word_length_and_copy_ban() -> None:
    text = prompts.title_prompt(
        kind="webpage",
        prompt="做一个魔法书首页，点击按钮后出现会发光的咒语卡片。",
        grade_min=3,
        grade_max=6,
        current_title="未命名网页作品",
    )

    assert "网页作品" in text
    # 长度要求是 4–14 个字
    assert "4–14 个字" in text
    # 需求原句只用于理解，必须显式禁止照抄
    assert "禁止照抄原句" in text
    assert "魔法书首页" in text
    # 读者定位与禁用词
    assert "小学 3 到 6 年级" in text
    assert "禁止出现：AI、人工智能、大模型" in text
    # 当前标题只作为「不要照抄」的参照
    assert "未命名网页作品" in text


def test_title_prompt_works_without_a_prompt_or_a_current_title() -> None:
    text = prompts.title_prompt(kind="image")

    assert "AI 绘画" in text
    assert "禁止照抄原句" not in text
    assert "现在的标题" not in text
    # 任何情况下都必须带这两条硬要求
    assert "只输出标题本身" in text and "不要分行" in text


@pytest.mark.parametrize(
    "good",
    [
        "会发光的魔法书首页",
        "我的太阳系探索网页",
        "海底世界闯关",
        "snake game",
        "飞天梦·时间轴宣讲卡",
        "水的三态变化课件",
    ],
)
def test_real_titles_pass_the_title_validator(good: str) -> None:
    assert prompts.title_violations(good) == [], prompts.title_violations(good)


@pytest.mark.parametrize(
    ("bad", "reason"),
    [
        ("", "标题为空"),
        ("《会发光的魔法书》", "标点"),
        ("会发光的魔法书。", "标点"),
        ('"魔法书首页"', "标点"),
        ("第一版", "版本词"),
        ("魔法书首页_v2", "版本词"),
        ("魔法书 final", "版本词"),
        ("会发光的魔法书首页😀", "emoji"),
        ("这是一个特别特别特别特别特别特别长的标题超过十六个字了", "过长"),
        ("未命名网页作品", "文件名"),
        ("继续完成", "创作指令"),
        ("做一个魔法书首页，点击按钮后出现会发光的咒语卡片。", "创作指令"),
        ("第一行\n第二行", "换行"),
    ],
)
def test_bad_titles_are_flagged_with_a_reason(bad: str, reason: str) -> None:
    problems = prompts.title_violations(bad)

    assert problems != [], bad
    assert any(reason in problem for problem in problems), problems


def test_title_validator_never_returns_duplicate_reasons() -> None:
    """同一句里多个坏点各报一条，但不能把同一条重复报两遍。"""
    problems = prompts.title_violations("《第一版》😀")

    assert len(problems) == len(set(problems)), problems
    assert len(problems) >= 2, problems
