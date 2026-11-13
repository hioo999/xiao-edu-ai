"""标题提纯：真运行时断言（调函数看返回值），不是字符串匹配。"""

from __future__ import annotations

import pytest

from apps.api.app.projects.title_normalizer import (
    MAX_TITLE_LENGTH,
    clean_filename,
    fallback_title,
    fallback_type_word,
    looks_like_creation_prompt,
    looks_like_filename,
    normalize_title,
    type_word_for,
)


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        # 验收例子（设计文档点名要求）
        ("太阳系小网站_v2_final(1).html", "太阳系小网站"),
        ("03_水的循环-最终版.pptx", "水的循环"),
        # 日期戳
        ("2024-05-01_星空观察记录.pptx", "星空观察记录"),
        ("火山喷发20240501.html", None),  # 纯日期粘连，见下面的独立用例
        # 版本号
        ("MagicForest-v3.zip", "MagicForest"),
        ("小恐龙跑酷 最终版.html", "小恐龙跑酷"),
        # 中文 + 副本标记
        ("春天的颜色 副本(2).html", "春天的颜色"),
        # 教学前缀
        ("第3课 月亮的变化.pptx", "月亮的变化"),
    ],
)
def test_clean_filename_removes_noise(filename: str, expected: str | None) -> None:
    if expected is None:
        # ``20240501`` 与中文粘连时不该被当成日期吞掉前后文，至少保留关键词。
        assert "火山喷发" in clean_filename(filename)
        return
    assert clean_filename(filename) == expected


def test_normalize_title_acceptance_examples() -> None:
    assert normalize_title("太阳系小网站_v2_final(1).html") == ("太阳系小网站", "filename_clean")
    assert normalize_title("03_水的循环-最终版.pptx") == ("水的循环", "filename_clean")


def test_demo_html_falls_back_to_generated_title() -> None:
    title, source = normalize_title("demo.html")
    assert source == "fallback"
    # 兜底命名只有两个出口：``类型词 · 关键词`` 与 ``未命名类型词``。
    # ``demo`` 提不出关键词，也不能再拼随机序号（「网页作品 87」对家长零信息量）。
    assert title == "未命名网页作品"
    assert not any(character.isdigit() for character in title)
    # 兜底结果也必须能给人看：不含扩展名、下划线、路径分隔符。
    assert "html" not in title.lower()
    assert "_" not in title and "/" not in title


def test_fallback_is_deterministic_for_the_same_filename() -> None:
    assert normalize_title("demo.html") == normalize_title("demo.html")


def test_six_required_categories() -> None:
    """中文 / 英文 / 日期 / 版本号 / 纯数字 / 带路径。"""
    assert normalize_title("海底世界.html")[0] == "海底世界"
    assert normalize_title("ocean_world.html")[0] == "ocean world"
    assert normalize_title("海洋日记 2024-03-08.html")[0] == "海洋日记"
    assert normalize_title("海洋日记_v12.html")[0] == "海洋日记"
    numeric_title, numeric_source = normalize_title("12345678.html")
    # 纯数字既可能是日期也可能是垃圾，一律判为不可读：兜底命名的类型词必须是网页作品。
    assert numeric_source == "fallback"
    assert "网页作品" in numeric_title
    assert not any(character.isdigit() for character in numeric_title)
    assert normalize_title("D:/works/银河列车.zip")[0] == "银河列车"


def test_results_never_contain_extension_underscore_or_version_suffix() -> None:
    for filename in (
        "太阳系小网站_v2_final(1).html",
        "03_水的循环-最终版.pptx",
        "Sea_Game_v9.zip",
        "D:\\上传\\机器人总动员_v3.docx",
        "12345678.pdf",
    ):
        title, _ = normalize_title(filename)
        assert not title.lower().endswith((".html", ".htm", ".zip", ".pdf", ".pptx", ".docx"))
        assert "_" not in title
        assert "/" not in title and "\\" not in title
        assert "v2" not in title.lower() and "v3" not in title.lower()
        assert len(title) <= MAX_TITLE_LENGTH


def test_looks_like_filename_flags_machine_names() -> None:
    # 太短 / 太长
    assert looks_like_filename("AI") is True
    assert looks_like_filename("字" * 40) is True
    # 记号命中
    assert looks_like_filename("新建文档1") is True
    assert looks_like_filename("微信图片_20240101") is True
    assert looks_like_filename("screenshot") is True
    assert looks_like_filename("doc3") is True
    # 纯 ASCII 无空格 + 数字 / demo
    assert looks_like_filename("game01") is True
    assert looks_like_filename("my-demo") is True
    assert looks_like_filename("final_test") is True
    # 单个英文单词 / 单个汉字
    assert looks_like_filename("forest") is True
    assert looks_like_filename("树") is True
    # 纯数字 / 数字加空格
    assert looks_like_filename("1430") is True
    assert looks_like_filename("2024 1106 1430") is True
    # 相机 / 手机默认前缀：分隔符可能已经被清洗成空格
    assert looks_like_filename("IMG 1430") is True
    assert looks_like_filename("DSC_0123") is True
    assert looks_like_filename("PXL 20241106") is True
    # 正常中文标题不算文件名
    assert looks_like_filename("太阳系小网站") is False
    assert looks_like_filename("我的第一个网页") is False


@pytest.mark.parametrize(
    "filename",
    [
        "IMG_20241106_1430.jpg",
        "IMG_1234.png",
        "DSC_0123.jpg",
        "20241106_1430.jpg",
        "PXL_20241106.jpg",
        "ScreenShot2024.png",
        "12345678.html",
    ],
)
def test_camera_and_numeric_filenames_fall_back_instead_of_leaking_the_machine_name(filename: str) -> None:
    """相机 / 手机 / 截图工具的默认文件名：标题必须是兜底命名，且不留数字片段。

    ``IMG_20241106_1430`` 清洗完是 ``IMG 1430``，如果只判清洗后的串，``img_``
    标记已经没了，就会漏成「IMG 1430」这种半机器标题（P1 回归点）。
    """
    title, source = normalize_title(filename)

    assert source == "fallback", title
    assert "IMG" not in title.upper() and "DSC" not in title.upper() and "PXL" not in title.upper()
    assert "1430" not in title and "1234" not in title and "0123" not in title
    assert "_" not in title
    # 兜底出口把「AI 绘画」缩成「绘画」：标题里不该出现「AI」这个词
    assert "AI" not in title
    assert fallback_type_word(type_word_for(filename)) in title


def test_fallback_uses_keyword_or_untitled() -> None:
    # 有关键词：类型词 · 关键词（兜底出口把「AI 绘画」缩成「绘画」）
    keyword_title = fallback_title("截图_海底世界探秘_20240101.png")
    assert keyword_title == "绘画 · 海底世界探秘"
    # 无关键词：不再拼随机序号，直接「未命名类型词」
    assert fallback_title("demo.html") == "未命名网页作品"
    assert fallback_title("12345678.html") == "未命名网页作品"
    # 极端：什么都没有
    assert fallback_title("") == "未命名作品"


def test_type_word_matches_extension() -> None:
    assert type_word_for("a.pptx") == "课件"
    assert type_word_for("a.html") == "网页作品"
    assert type_word_for("a.mp3") == "音乐作品"
    assert type_word_for("a.mp4") == "视频作品"
    assert type_word_for("a.txt") == "故事作品"
    assert type_word_for("a.unknown") == "作品"


def test_title_never_exceeds_limit_and_keeps_chinese_spacing() -> None:
    long_name = "这是一个非常非常长的项目文件名用来验证截断逻辑是否正常工作并且不会超过四十个字符的限制.html"
    title, _ = normalize_title(long_name)
    assert len(title) <= MAX_TITLE_LENGTH
    # 两侧都是中文时空格被删掉
    assert clean_filename("小 火 车.html") == "小火车"
    # 中英混排保留空格
    assert clean_filename("AI 绘画作品.html") == "AI 绘画作品"


# ---------------------------------------------------------------------------
# v2：分段保留 / 平台占位标题 / 兜底类型词 / 对话前缀 / 旧序号形状
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        # 这 8 条是硬约束：v2 的任何改动都不许让它们变形
        ("web-世说新语-xiao.html", "世说新语"),
        ("web-AI识别展台-xiao.html", "AI识别展台"),
        ("web-广西英语-5年级.html", "广西英语 5年级"),
        ("tower-defense.html", "tower defense"),
        ("pride-and-prejudice.html", "pride and prejudice"),
        ("太阳系小网站_v2_final(1).html", "太阳系小网站"),
        ("飞天梦·时间轴宣讲卡_修改版.html", "飞天梦·时间轴宣讲卡"),
        ("班级宠物养成积分系统_v2.html", "班级宠物养成积分系统"),
    ],
)
def test_v2_regression_samples_are_unchanged(filename: str, expected: str) -> None:
    assert clean_filename(filename) == expected


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        # 中文之间的分隔符本来代表分段，压成空格再删掉等于自己吃掉自己的分段
        ("唤醒沉睡千年的声音-埙的故事-互动闯关.html", "唤醒沉睡千年的声音·埙的故事·互动闯关"),
        ("植物大战僵尸_一年级数学大作战_3D增强版.html", "植物大战僵尸·一年级数学大作战 3D增强版"),
        ("小蝌蚪找妈妈_池塘探险剧场.html", "小蝌蚪找妈妈·池塘探险剧场"),
        # 技术后缀整段删掉：三个字也是合法标题，不许按「太短」判死
        ("木兰诗-离线单文件.html", "木兰诗"),
        # 中文之间的空格仍然合并（这一条刻意保持现状）
        ("小学语文 · 易错读音字词·抢答大作战 教学游戏.pptx", "小学语文 · 易错读音字词·抢答大作战教学游戏"),
    ],
)
def test_cjk_separators_become_middle_dots(filename: str, expected: str) -> None:
    """``_`` / ``-`` 夹在中文之间是分段，不是噪声。"""
    assert clean_filename(filename) == expected
    assert normalize_title(filename) == (expected, "filename_clean")


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        # 平台写死的占位标题：线上 6 件 image 作品就是这个
        ("image 创作作品", "未命名绘画"),
        ("video 创作作品", "未命名视频作品"),
        ("audio 创作作品", "未命名音乐作品"),
        ("text 创作作品", "未命名故事作品"),
        ("webpage 创作作品", "未命名网页作品"),
        ("document 创作作品", "未命名课件"),
        # 大小写 / 无空格写法同样要认
        ("Image创作作品", "未命名绘画"),
    ],
)
def test_platform_placeholder_titles_are_replaced(title: str, expected: str) -> None:
    """``image 创作作品`` 既不是文件名也不是标题，必须被挑出来改掉。

    它清洗前后一模一样，所以「清洗有变化」那条判据抓不到；判据必须与
    ``normalize_title`` 同口径，否则函数判「要改」、脚本判「不用改」。
    """
    assert looks_like_filename(title) is True
    assert normalize_title(title) == (expected, "fallback")


def test_camera_filename_uses_the_short_type_word() -> None:
    """``AI 绘画`` 里的「AI」在标题里扎眼，兜底出口缩成「绘画」。"""
    assert normalize_title("IMG_20241106_1430.jpg") == ("未命名绘画", "fallback")
    # 幂等：拿这个结果再跑一遍不许漂成「未命名作品」
    assert normalize_title("未命名绘画") == ("未命名绘画", "fallback")


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        # 前缀先剥再判：引号里的「我的妈妈」是真主题，不许连前缀一起扔
        ("AI 对话：帮我写一篇主题“我的妈妈”作文.txt", "故事作品 · 我的妈妈"),
        ("AI 对话：写一篇关于“我的妈妈”的作文。可以写.txt", "故事作品 · 我的妈妈"),
        ("AI对话:帮我写一篇主题「我的妈妈」作文.txt", "故事作品 · 我的妈妈"),
        # 剥完仍是截断的指令：只能兜底，交给 AI 标题
        ("AI 对话：帮我想一个保护海洋的故事主.txt", "未命名故事作品"),
    ],
)
def test_dialogue_prefix_is_stripped_before_judging(title: str, expected: str) -> None:
    assert clean_filename(title) != title, "前缀必须被剥掉，否则脚本会判「不用改」"
    assert normalize_title(title) == (expected, "fallback")


@pytest.mark.parametrize(
    "title",
    ["作品 87", "网页作品 05", "AI 绘画 72", "绘画 12", "故事作品 3", "课件 9"],
)
def test_legacy_serial_titles_are_recognised_and_rewritten(title: str) -> None:
    """生成侧不再产出随机序号，判定侧也得认，否则存量里这种名字永远不会被挑出来。"""
    rewritten, source = normalize_title(title)

    assert looks_like_filename(title) is True, "判定侧要认，否则回填脚本会跳过这一行"
    assert source == "fallback"
    assert not any(character.isdigit() for character in rewritten), rewritten
    assert rewritten.startswith("未命名"), rewritten


# ---------------------------------------------------------------------------
# 创作指令 / 版本词 / 机器名
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("继续完成。", "未命名作品"),
        ("做一个魔法书首页，点击按钮后出现会发光的咒语卡片。", "未命名作品"),
        ("点击麽法收会弹出不一样的效果。。。", "未命名作品"),
    ],
)
def test_creation_prompts_never_become_titles(filename: str, expected: str) -> None:
    """需求原句不是标题：展厅里家长不该看到「继续完成。」这种话。"""
    title, source = normalize_title(filename)

    assert source == "fallback", title
    assert title == expected
    assert "点击" not in title and "帮我" not in title and "继续" not in title
    assert "。" not in title


@pytest.mark.parametrize("filename", ["第一版", "第二版", "初稿", "终稿", "定稿"])
def test_version_only_titles_get_an_untitled_fallback(filename: str) -> None:
    """版本词是零信息量关键词，不许拼成「作品 · 第一版」。"""
    title, source = normalize_title(filename)

    assert source == "fallback"
    assert title == "未命名作品", title
    assert "版" not in title


@pytest.mark.parametrize("filename", ["index", "demo", "12345678", "untitled"])
def test_machine_names_get_an_untitled_fallback_without_a_serial_number(filename: str) -> None:
    """兜底命名里不许再有随机序号——序号会被下游模板句当成「主题词」再引用一次。"""
    title, source = normalize_title(filename)

    assert source == "fallback"
    assert not any(character.isdigit() for character in title), title
    assert "index" not in title.lower() and "demo" not in title.lower()


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("web-世说新语-xiao", "世说新语"),
        ("web-一年级数学-xiao", "一年级数学"),
        ("web-古诗文旅行-xiao.html", "古诗文旅行"),
        ("web-AI识别展台-xiao.html", "AI识别展台"),
        ("web-水浒外传-xiao", "水浒外传"),
        # 只有中文之间的噪声被剥：数字 + 年级的组合是内容，留着。
        ("web-广西英语-5年级", "广西英语 5年级"),
    ],
)
def test_latin_noise_is_stripped_from_chinese_titles(filename: str, expected: str) -> None:
    """``web`` / ``xiao`` 这类导出残渣必须剥掉，但 ``AI`` 这种大写词要留。"""
    assert clean_filename(filename) == expected
    # 剥完是可读标题：不该再判成文件名，也不该被判成创作指令。
    assert normalize_title(filename) == (expected, "filename_clean")


@pytest.mark.parametrize(
    "filename",
    ["tower-defense.html", "snake-game.html", "pride-and-prejudice.html"],
)
def test_pure_english_titles_are_never_stripped(filename: str) -> None:
    """纯英文标题是孩子自己起的名字，拉丁噪声规则一个字都不能动。"""
    assert clean_filename(filename) == filename.rsplit(".", 1)[0].replace("-", " ")


@pytest.mark.parametrize(
    "title",
    [
        "植物大战僵尸·一年级数学大作战 3D增强版",
        "唤醒沉睡千年的声音·埙的故事·互动闯关",
        "小学语文 · 易错读音字词·抢答大作战教学游戏",
        "木兰诗",
        "飞天梦·时间轴宣讲卡",
        "我们的海底世界",
    ],
)
def test_real_titles_are_not_mistaken_for_creation_prompts(title: str) -> None:
    """反例：真有信息量的长标题不能被指令判定误杀，也不能被二次规范化改写。"""
    assert looks_like_creation_prompt(title) is False
    assert normalize_title(title) == (title, "filename_clean")


def test_looks_like_creation_prompt_flags_instructions_only() -> None:
    # 指令：句号 / 中文句读 / 创作动词 / AI 对话前缀 / 指令式开头（即使很短）
    assert looks_like_creation_prompt("帮我做一个会飞的汽车") is True
    assert looks_like_creation_prompt("继续完成") is True
    assert looks_like_creation_prompt("AI 对话：写一篇关于春天的作文") is True
    assert looks_like_creation_prompt("AI对话:写一篇关于春天的作文") is True
    assert looks_like_creation_prompt("给我画一张海底世界") is True
    assert looks_like_creation_prompt("太阳系小网站，可以点开看每颗行星") is True
    assert looks_like_creation_prompt("把这个想法做成会动的动画网页") is True
    # 非指令：普通的短标题、空串
    assert looks_like_creation_prompt("太阳系小网站") is False
    assert looks_like_creation_prompt("海底世界") is False
    assert looks_like_creation_prompt("") is False


#: 幂等语料：覆盖 v1+v2 的全部出口形态（含带 ``·`` 与带引号主题的兜底标题）。
IDEMPOTENCY_CORPUS = (
    "继续完成。",
    "做一个魔法书首页，点击按钮后出现会发光的咒语卡片。",
    "点击麽法收会弹出不一样的效果。。。",
    "AI 对话：帮我写一篇主题“我的妈妈”作文.txt",
    "AI 对话：写一篇关于“我的妈妈”的作文。可以写.txt",
    "AI 对话：帮我想一个保护海洋的故事主.txt",
    "第一版",
    "第二版",
    "index",
    "demo.html",
    "作品 87",
    "网页作品 05",
    "image 创作作品",
    "text 创作作品",
    "IMG_20241106_1430.jpg",
    "12345678.html",
    "截图_海底世界探秘_20240101.png",
    "唤醒沉睡千年的声音-埙的故事-互动闯关.html",
    "植物大战僵尸_一年级数学大作战_3D增强版.html",
    "小蝌蚪找妈妈_池塘探险剧场.html",
    "木兰诗-离线单文件.html",
    "web-世说新语-xiao.html",
    "web-AI识别展台-xiao.html",
    "web-广西英语-5年级.html",
    "tower-defense.html",
    "pride-and-prejudice.html",
    "太阳系小网站_v2_final(1).html",
    "飞天梦·时间轴宣讲卡_修改版.html",
    "班级宠物养成积分系统_v2.html",
    "小学语文 · 易错读音字词·抢答大作战 教学游戏.pptx",
    "Sunny Day 1.5倍速.mp3",
)


@pytest.mark.parametrize("filename", IDEMPOTENCY_CORPUS)
def test_normalize_title_is_idempotent(filename: str) -> None:
    """对 ``normalize_title`` 的**输出**再跑一遍，结果必须一字不差。

    这是回填脚本「第二次运行仍是 no-op」的前提：标题被自己的清洗逻辑反复改写，
    比不改更糟。``·`` 进场之后尤其要盯——它不能被下一遍当成噪声吃掉。
    """
    once, _ = normalize_title(filename)
    twice, _ = normalize_title(once)
    assert twice == once, f"{filename!r} → {once!r} → {twice!r}"


def test_separator_and_quote_keywords_survive_the_second_pass() -> None:
    """三个最容易被第二遍吃掉的形状：带中点、带引号主题、映射后的类型词。"""
    for title in ("植物大战僵尸·一年级数学大作战 3D增强版", "故事作品 · 我的妈妈", "未命名绘画"):
        assert "·" not in title or "·" in normalize_title(title)[0]
        assert normalize_title(title)[0] == title
