"""提示词与简介文案校验。

校验器是「不许出现什么」的唯一执行点，所以每个禁用项都要有一条真断言。
"""

from __future__ import annotations

import re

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
