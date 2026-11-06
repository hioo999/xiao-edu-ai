from packages.agent_runtime.src.capabilities import Capability
from packages.agent_runtime.src.intent import infer_capability


def test_infers_creative_capabilities_from_student_language() -> None:
    assert infer_capability("做一个月球闯关小游戏") == Capability.HTML
    assert infer_capability("画一张春天的海报") == Capability.IMAGE
    assert infer_capability("生成一个介绍植物的动画视频") == Capability.VIDEO
    assert infer_capability("写一首关于星星的歌曲") == Capability.MUSIC


def test_uses_text_as_safe_default() -> None:
    assert infer_capability("帮我想一个主题") == Capability.TEXT
