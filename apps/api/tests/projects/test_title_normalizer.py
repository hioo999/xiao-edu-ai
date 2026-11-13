"""标题提纯：真运行时断言（调函数看返回值），不是字符串匹配。"""

from __future__ import annotations

import pytest

from apps.api.app.projects.title_normalizer import (
    MAX_TITLE_LENGTH,
    clean_filename,
    fallback_title,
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
    assert type_word_for(filename) in title


def test_fallback_uses_keyword_or_untitled() -> None:
    # 有关键词：类型词 · 关键词
    keyword_title = fallback_title("截图_海底世界探秘_20240101.png")
    assert keyword_title == "AI 绘画 · 海底世界探秘"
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
# 2026-11 线上库（58 件作品）暴露的四类不合格标题
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "filename",
    [
        # 1) 中转来的创作指令被当成了标题
        "继续完成。",
        "做一个魔法书首页，点击按钮后出现会发光的咒语卡片。",
        "点击麽法收会弹出不一样的效果。。。",
        "AI 对话：帮我写一篇主题“我的妈妈”作文",
    ],
)
def test_creation_prompts_never_become_titles(filename: str) -> None:
    """需求原句不是标题：展厅里家长不该看到「继续完成。」这种话。"""
    title, source = normalize_title(filename)

    assert source == "fallback", title
    assert title.startswith("未命名"), title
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
        "植物大战僵尸一年级数学大作战 3D增强版",
        "唤醒沉睡千年的声音埙的故事互动闯关",
        "小学语文 · 易错读音字词·抢答大作战教学游戏",
        "木兰诗离线单文件",
        "飞天梦·时间轴宣讲卡",
        "我们的海底世界",
    ],
)
def test_real_titles_are_not_mistaken_for_creation_prompts(title: str) -> None:
    """反例：真有信息量的长标题不能被指令判定误杀。"""
    assert looks_like_creation_prompt(title) is False
    assert normalize_title(title) == (title, "filename_clean")


def test_looks_like_creation_prompt_flags_instructions_only() -> None:
    # 指令：句号 / 中文句读 / 创作动词 / AI 对话前缀 / 指令式开头（即使很短）
    assert looks_like_creation_prompt("帮我做一个会飞的汽车") is True
    assert looks_like_creation_prompt("继续完成") is True
    assert looks_like_creation_prompt("AI 对话：写一篇关于春天的作文") is True
    assert looks_like_creation_prompt("给我画一张海底世界") is True
    assert looks_like_creation_prompt("太阳系小网站，可以点开看每颗行星") is True
    assert looks_like_creation_prompt("把这个想法做成会动的动画网页") is True
    # 非指令：普通的短标题、空串
    assert looks_like_creation_prompt("太阳系小网站") is False
    assert looks_like_creation_prompt("海底世界") is False
    assert looks_like_creation_prompt("") is False
