"""Default inspiration cases shipped with the platform.

These seeds give every student a filled shelf on the ``/inspiration`` page:
they are published at :data:`~apps.api.app.inspiration.models.PLATFORM_SCOPE`,
so all organizations see them without extra publishing work. The ids are stable
so repeated seeding is idempotent.
"""

from __future__ import annotations

from .models import PLATFORM_SCOPE, InspirationCase


# Version tag for the built-in seed batch. Bump it to publish a new batch once
# to existing deployments (the seed marker is stored per batch tag).
SEED_BATCH_ID = "default-v1"


def _case(
    *,
    case_id: str,
    title: str,
    grade_range: tuple[int, int],
    interests: tuple[str, ...],
    difficulty: str,
    duration_minutes: int,
    capability: str,
    prompt: str,
) -> InspirationCase:
    """Builds one platform-scope seed case."""
    return InspirationCase(
        case_id=case_id,
        title=title,
        grade_range=grade_range,
        interests=set(interests),
        difficulty=difficulty,
        duration_minutes=duration_minutes,
        approved_organization_ids={PLATFORM_SCOPE},
        prompt=prompt,
        capability=capability,
        attachment_id="",
        attachment_filename="",
    )


DEFAULT_INSPIRATION_CASES: tuple[InspirationCase, ...] = (
    # ---------------------------- 网页 (html) ----------------------------
    _case(
        case_id="seed-html-001",
        title="做一个星球介绍网页",
        grade_range=(3, 4),
        interests=("太空", "科学"),
        difficulty="入门",
        duration_minutes=20,
        capability="html",
        prompt=(
            "【开始提示词】请帮我做一个介绍太阳系八大行星的网页，标题是《我们的太阳系》，"
            "每个行星一段介绍，配上喜欢的颜色，页面上要有一个返回顶部按钮。\n"
            "【步骤】1. 先说出你最想介绍的三颗行星；2. 让 AI 生成页面骨架；"
            "3. 修改行星介绍里的文字，换成你自己查到的数据；4. 换一种配色再对比一次。\n"
            "【参考素材】科学课本“太阳系”一课的插图、自己画的星球草图。\n"
            "【完成目标】页面上有标题、至少三张行星卡片和一个按钮，能被同学一眼看懂。"
        ),
    ),
    _case(
        case_id="seed-html-002",
        title="校园植物小百科网页",
        grade_range=(4, 6),
        interests=("自然", "植物", "科学"),
        difficulty="进阶",
        duration_minutes=30,
        capability="html",
        prompt=(
            "【开始提示词】帮我做一个《校园植物小百科》网页，包含植物名称、叶子形状、"
            "开花季节三列内容，鼠标移到每一行时能高亮，页面顶部放一句欢迎语。\n"
            "【步骤】1. 先在校园里观察并记录 5 种植物；2. 让 AI 生成表格页面；"
            "3. 把观察记录填进表格；4. 检查手机上打开是否也能看清。\n"
            "【参考素材】自己拍的植物照片、科学课观察记录单。\n"
            "【完成目标】网页里至少有 5 种植物、信息准确、手机上不串行。"
        ),
    ),
    _case(
        case_id="seed-html-003",
        title="班级运动会加油页",
        grade_range=(3, 5),
        interests=("运动", "校园"),
        difficulty="入门",
        duration_minutes=25,
        capability="html",
        prompt=(
            "【开始提示词】做一个班级运动会加油页面，标题《三班加油》，"
            "里面有比赛项目列表、倒计时区域和一句口号，颜色要活泼。\n"
            "【步骤】1. 和同学说出三个比赛项目；2. 让 AI 生成页面；"
            "3. 把口号换成班里同学一起想的那一句；4. 投影到大屏上看效果。\n"
            "【参考素材】运动会报名表、班服颜色。\n"
            "【完成目标】页面能投到教室大屏上，项目列表和口号都正确。"
        ),
    ),
    _case(
        case_id="seed-html-004",
        title="家乡美食地图网页",
        grade_range=(5, 6),
        interests=("美食", "家乡", "文化"),
        difficulty="挑战",
        duration_minutes=45,
        capability="html",
        prompt=(
            "【开始提示词】帮我做一个《家乡美食地图》网页：左边是美食列表，"
            "点一项右边就显示这道菜的介绍、主要食材和一句家乡话说法，风格像旅游宣传页。\n"
            "【步骤】1. 采访家人收集 4 道家乡菜；2. 让 AI 生成左右分栏页面；"
            "3. 逐条填写介绍，检查错别字；4. 请家人试用并记录修改意见。\n"
            "【参考素材】家里的菜谱、家乡照片、采访记录。\n"
            "【完成目标】4 道菜都能点击切换显示，介绍内容全部来自真实采访。"
        ),
    ),
    # ---------------------------- 图片 (image) ----------------------------
    _case(
        case_id="seed-img-001",
        title="给古诗画一幅插图",
        grade_range=(3, 5),
        interests=("古诗", "美术"),
        difficulty="入门",
        duration_minutes=15,
        capability="image",
        prompt=(
            "【开始提示词】请画一幅《静夜思》的插图：月光洒在木窗前，一个人抬头看月亮，"
            "画面安静、颜色偏冷，像儿童绘本风格。\n"
            "【步骤】1. 先朗读古诗，说出你想到的三个画面词；2. 用画面词写提示词；"
            "3. 生成图片；4. 对比图和诗句，找出不一致的地方再改一次。\n"
            "【参考素材】古诗原文、语文课本插图。\n"
            "【完成目标】图里能看到月光、窗、人和一次抬头看月的动作。"
        ),
    ),
    _case(
        case_id="seed-img-002",
        title="未来城市想象画",
        grade_range=(4, 6),
        interests=("科技", "美术", "想象"),
        difficulty="进阶",
        duration_minutes=25,
        capability="image",
        prompt=(
            "【开始提示词】请画一座 100 年后的城市：空中有会飞的公交、楼顶有花园，"
            "路上没有汽车尾气，天空是清亮的蓝色。\n"
            "【步骤】1. 列出三项未来发明；2. 把这些发明写进提示词；3. 生成图片；"
            "4. 给图片配三句说明，讲清每项发明解决什么问题。\n"
            "【参考素材】科学幻想类读物、自己画的草图。\n"
            "【完成目标】图中能清楚看到三项未来发明，并有三句说明文字。"
        ),
    ),
    _case(
        case_id="seed-img-003",
        title="濒危动物保护海报",
        grade_range=(5, 6),
        interests=("动物", "环保"),
        difficulty="进阶",
        duration_minutes=30,
        capability="image",
        prompt=(
            "【开始提示词】请画一张保护候鸟的海报：画面中间是一群正在迁徙的候鸟，"
            "下方留出写标语的位置，整体温暖有希望，不要恐怖。\n"
            "【步骤】1. 查一种候鸟的名字和迁徙路线；2. 生成海报底图；"
            "3. 自己写一句 12 字以内的标语；4. 互相评价哪张海报最想让人行动。\n"
            "【参考素材】鸟类图鉴、环保宣传单。\n"
            "【完成目标】海报有主体动物、一句标语和一个能看清的小知识。"
        ),
    ),
    # ---------------------------- 音乐 (music) ----------------------------
    _case(
        case_id="seed-mus-001",
        title="给四句小诗配旋律",
        grade_range=(3, 5),
        interests=("音乐", "古诗"),
        difficulty="入门",
        duration_minutes=20,
        capability="music",
        prompt=(
            "【开始提示词】请把这首四句小诗做成一段 30 秒的儿歌旋律：节奏轻快、"
            "每句结尾稍微停顿，用一个简单乐器伴奏。\n"
            "【步骤】1. 先按节奏朗读四句诗；2. 标出哪句要拖长音；3. 生成旋律；"
            "4. 跟着唱一遍，觉得不顺的地方说出原因再改。\n"
            "【参考素材】自己写的小诗、音乐课本上的节奏练习。\n"
            "【完成目标】四句诗都能唱出来，节奏和朗读时的停顿一致。"
        ),
    ),
    _case(
        case_id="seed-mus-002",
        title="雨天教室的声音",
        grade_range=(4, 6),
        interests=("音乐", "自然"),
        difficulty="进阶",
        duration_minutes=30,
        capability="music",
        prompt=(
            "【开始提示词】请创作一段 40 秒的音乐，描写下雨天的教室：开头是雨点打在窗户上的声音，"
            "中间加入轻轻翻书的声音，结尾雨停、出现一声鸟叫。\n"
            "【步骤】1. 闭上眼睛听 1 分钟教室里的声音并记录；2. 把这些声音排顺序；"
            "3. 生成音乐；4. 让同学盲听，猜猜音乐描写的是什么场景。\n"
            "【参考素材】录下的雨声片段、声音记录表。\n"
            "【完成目标】音乐有三段明显变化，同学能听出“下雨—翻书—雨停”。"
        ),
    ),
    _case(
        case_id="seed-mus-003",
        title="校园广播站片头曲",
        grade_range=(5, 6),
        interests=("音乐", "校园"),
        difficulty="挑战",
        duration_minutes=40,
        capability="music",
        prompt=(
            "【开始提示词】请为校园广播站做一段 15 秒片头曲：开始有力、结尾留住余音，"
            "中间留一个可以插入“各位同学早上好”的空档。\n"
            "【步骤】1. 写下广播站的三句开场白；2. 按开场白长度规划 15 秒结构；"
            "3. 生成片头曲；4. 配上开场白试播，检查语速和时间是否合适。\n"
            "【参考素材】广播站现有开场白、录下的试播音频。\n"
            "【完成目标】15 秒内能完整说出开场白，音乐结束时不突兀。"
        ),
    ),
    # ---------------------------- 视频 (video) ----------------------------
    _case(
        case_id="seed-vid-001",
        title="我的植物生长日记短片",
        grade_range=(3, 5),
        interests=("自然", "植物"),
        difficulty="入门",
        duration_minutes=25,
        capability="video",
        prompt=(
            "【开始提示词】请做一段 20 秒的植物生长短片：从一颗种子发芽到长出两片叶子，"
            "画面温柔、镜头缓慢推进，最后出现一句“第 7 天”。\n"
            "【步骤】1. 连续一周给植物拍照；2. 挑出 5 张照片作为关键画面；"
            "3. 生成短片；4. 配上自己念的一句解说。\n"
            "【参考素材】植物照片、生长记录表。\n"
            "【完成目标】短片能看出生长顺序，有天数标注和自己的一句解说。"
        ),
    ),
    _case(
        case_id="seed-vid-002",
        title="一分钟科学小实验",
        grade_range=(4, 6),
        interests=("科学", "实验"),
        difficulty="进阶",
        duration_minutes=35,
        capability="video",
        prompt=(
            "【开始提示词】请做一段 60 秒实验演示视频：讲清“为什么热水比冷水结冰快”这个现象，"
            "分三步展示，每步有一行字幕。\n"
            "【步骤】1. 先在老师指导下做一次实验并记录现象；2. 写出三步解说词；"
            "3. 生成视频；4. 互评：同学看完能不能说出结论。\n"
            "【参考素材】实验照片、实验记录单。\n"
            "【完成目标】视频分段清楚、字幕准确，结尾说出实验结论。"
        ),
    ),
    _case(
        case_id="seed-vid-003",
        title="二十四节气宣传片",
        grade_range=(5, 6),
        interests=("传统文化", "自然"),
        difficulty="挑战",
        duration_minutes=45,
        capability="video",
        prompt=(
            "【开始提示词】请做一段 45 秒的节气宣传片，以“立秋”为主题："
            "画面从夏末的稻田转到落叶，配一句节气谚语和一段平静的旁白。\n"
            "【步骤】1. 查两个和立秋有关的习俗；2. 写旁白 3 句话；"
            "3. 生成视频并配音；4. 在班会上放映，收集同学的改进建议。\n"
            "【参考素材】节气绘本、家乡秋天照片、谚语记录。\n"
            "【完成目标】片中能看到节气习俗、谚语和一段完整旁白。"
        ),
    ),
    # ---------------------------- 文字 (text) ----------------------------
    _case(
        case_id="seed-txt-001",
        title="我家的小动物观察记",
        grade_range=(3, 4),
        interests=("动物", "写作"),
        difficulty="入门",
        duration_minutes=15,
        capability="text",
        prompt=(
            "【开始提示词】请帮我把观察记录整理成一篇 300 字的《我家的小猫》："
            "先写它的样子，再写它做的一件有趣的事，最后写我的感受。\n"
            "【步骤】1. 观察 10 分钟，写下 5 个细节；2. 按“样子—事情—感受”排顺序；"
            "3. 生成初稿；4. 把文中不像自己的句子换成自己的说法。\n"
            "【参考素材】观察记录、给小猫拍的照片。\n"
            "【完成目标】文章 300 字左右，至少有两个自己观察到的细节。"
        ),
    ),
    _case(
        case_id="seed-txt-002",
        title="如果我能穿越回古代",
        grade_range=(4, 5),
        interests=("历史", "想象", "写作"),
        difficulty="进阶",
        duration_minutes=25,
        capability="text",
        prompt=(
            "【开始提示词】请和我一起写一篇《如果我能穿越回宋朝》的故事："
            "主角是一名五年级学生，带去了一样现代物品，发生了三件有趣的事。\n"
            "【步骤】1. 选一个朝代和一样现代物品；2. 想三件事的情节顺序；"
            "3. 分段生成，每段自己修改对话；4. 给故事起一个更吸引人的题目。\n"
            "【参考素材】历史课本、博物馆参观笔记。\n"
            "【完成目标】故事有开头、三件事和结尾，历史细节至少一处正确。"
        ),
    ),
    _case(
        case_id="seed-txt-003",
        title="给校长的一封建议信",
        grade_range=(5, 6),
        interests=("校园", "写作"),
        difficulty="挑战",
        duration_minutes=30,
        capability="text",
        prompt=(
            "【开始提示词】请帮我写一封给校长的建议信，主题是“让课间活动更丰富”："
            "先说明我看到的问题，再提两条具体可行的建议，最后礼貌结尾。\n"
            "【步骤】1. 统计班里同学对课间活动的意见；2. 挑出最有共识的一条问题；"
            "3. 生成信件初稿并改成自己的语气；4. 检查格式：称呼、正文、署名、日期。\n"
            "【参考素材】同学意见统计表、学校作息时间表。\n"
            "【完成目标】信件格式完整、建议具体可执行，能直接交给校长。"
        ),
    ),
)
