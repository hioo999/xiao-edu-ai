"""标题提纯：真运行时断言（调函数看返回值），不是字符串匹配。"""

from __future__ import annotations

import pytest

from apps.api.app.projects.title_normalizer import (
    MAX_TITLE_LENGTH,
    clean_filename,
    fallback_title,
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
    assert title.startswith("网页作品")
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


def test_fallback_uses_keyword_then_sequence_then_untitled() -> None:
    # 有关键词：类型词 · 关键词
    keyword_title = fallback_title("截图_海底世界探秘_20240101.png")
    assert keyword_title == "AI 绘画 · 海底世界探秘"
    # 无关键词：类型词 + 两位数序号
    sequence_title = fallback_title("demo.html")
    assert sequence_title.startswith("网页作品 ")
    assert sequence_title.split(" ")[-1].isdigit() and len(sequence_title.split(" ")[-1]) == 2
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
