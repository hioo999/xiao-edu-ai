#!/usr/bin/env python3
"""造「条件渲染态」的数据：满班课堂 / 有消息的对话 / 分享落地页。

为什么需要脚本：这三处状态冷启动是空态，空态再漂亮也证明不了满班列表、有消息的对话、
分享页没问题。第一次是临时敲的命令，这里固化成可复跑的版本。

安全边界（重要）：
  · 只写 /tmp/review-platform.db（库副本），拒绝写 var/platform.db
  · 只调本地 127.0.0.1:8000 的 API，走产品自己的链路（批量开通、在线上报、建智能体、建分享链接）
  · 幂等：班级已开、学生已存在、分享链接已存在时不会重复造

前置：
  1) API 用库副本起来：
     PYTHONPATH=<repo> PLATFORM_DB_PATH=/tmp/review-platform.db \\
       uv run --project apps/api python -m uvicorn apps.api.app.main:app --host 127.0.0.1 --port 8000
  2) 副本库里已有三档会话令牌（见各审计脚本开头的 SESSIONS）：
     review-admin-token-0001 / review-teacher-token-0001 / review-student-token-0001
     （写 access_sessions 时 expires_at 必须带时区，否则后端比较报 500）

用法：python3 tools/seed-review-states.py [--students 30]
输出：控制台打印每步结果；最后给出分享链接 token（喂给 SHARE_TOKEN 环境变量跑 state-audit）
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

API = "http://127.0.0.1:8000"
DB_PATH = "/tmp/review-platform.db"
ORG = "org-001"
CLASS_ID = "class-demo"
TEACHER_TOKEN = "review-teacher-token-0001"
ADMIN_TOKEN = "review-admin-token-0001"
STUDENT_TOKEN = "review-student-token-0001"
STUDENT_PASSWORD = "Xingya2026!"
SHARE_ASSET = "asset-a3508c9c1a01"  # 已审通过、有 content 的网页作品

# 上报在线状态时轮换，覆盖「需要帮助 / 正在做某功能」几种形态
PRESENCE = [
    ("chat", "正在和阅读小导师讨论故事结局", 0, False),
    ("html", "在做《我的家乡》网页", 1, False),
    ("image", "画了一张海底世界", 2, False),
    ("music", "给古诗配乐", 1, True),
    ("video", "做科普小视频", 3, False),
    ("agents", "在调智能体", 0, True),
    ("home", "刚进入创作大厅", 0, False),
]

CONVERSATION = [
    {"role": "student", "text": "小导师，为什么《秋天的雨》里说秋天的雨有一盒五彩缤纷的颜料？"},
    {"role": "assistant", "text": "因为作者把秋雨当成会画画的小画家：它把黄色给了银杏，把红色给了枫树，把金黄色给了田野。颜色一变，秋天就像被涂过一样热闹起来。", "capability": "text", "assetId": None, "jobId": None, "html": ""},
    {"role": "student", "text": "那为什么又说他有一把钥匙呢？"},
    {"role": "assistant", "text": "钥匙是用来「开门」的。秋雨一下，秋天就正式开始了，所以作者说它带着一把钥匙，轻轻把秋天的大门打开了。你觉得这扇门后面第一个出现的是什么？", "capability": "text", "assetId": None, "jobId": None, "html": ""},
    {"role": "student", "text": "我觉得是桂花，因为很香。"},
    {"role": "assistant", "text": "这个联想很棒，香气确实是秋天最先被闻到的信号。想不想把「桂花开门」写成一句自己的比喻？", "capability": "text", "assetId": None, "jobId": None, "html": ""},
]


def call(path: str, method: str = "GET", body: dict | None = None, token: str | None = None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(f"{API}{path}", data=data, method=method)
    if body is not None:
        request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()[:300]


def require_db() -> sqlite3.Connection:
    if db_path_is_production():
        sys.exit("拒绝执行：这是生产库，造数只允许对库副本操作")
    return sqlite3.connect(DB_PATH)


def db_path_is_production() -> bool:
    import os

    return os.path.abspath(DB_PATH) == os.path.abspath("var/platform.db")


def open_classroom() -> None:
    status, body = call(f"/classrooms/{CLASS_ID}/open", "POST", None, TEACHER_TOKEN)
    print(f"  课堂 {CLASS_ID} 开放：{status} {body}")


def seed_students(count: int) -> list[str]:
    """用平台自己的批量开通接口建号，再逐个登录 + 上报在线状态。"""
    connection = sqlite3.connect(DB_PATH)
    existing = [row[0] for row in connection.execute("select username from platform_users where username like 'demo-%' order by username")]
    connection.close()
    # 幂等：只补差额，重复跑不会把班级堆到 60 人
    missing = max(0, count - len(existing))
    if missing == 0:
        print(f"  已有 {len(existing)} 个 demo-* 账号，无需新建")
        created = []
    else:
        status, body = call(
            f"/organizations/{ORG}/students/batch",
            "POST",
            {"prefix": "demo", "count": missing, "classId": CLASS_ID, "initialPassword": STUDENT_PASSWORD, "initialCredits": 100},
            ADMIN_TOKEN,
        )
        if status not in (200, 422):
            print(f"  批量开通失败：{status} {body}")
            return []
        created = [item["username"] for item in body.get("students", [])] if status == 200 else []
        print(f"  新建学生 {len(created)} 个" + (f"（{created[0]} … {created[-1]}）" if created else "（接口返回 422，改为复用已有账号）"))
        connection = sqlite3.connect(DB_PATH)
        existing = [row[0] for row in connection.execute("select username from platform_users where username like 'demo-%' order by username")]
        connection.close()

    online = 0
    for index, username in enumerate(existing):
        status, login = call("/auth/login", "POST", {"username": username, "password": STUDENT_PASSWORD})
        if status != 200:
            continue
        token = login.get("accessToken") or login.get("token")
        feature, task, step, help_needed = PRESENCE[index % len(PRESENCE)]
        status, _ = call(
            f"/classrooms/{CLASS_ID}/presence",
            "POST",
            {"activeFeature": feature, "taskState": task, "lessonStep": step, "helpNeeded": help_needed},
            token,
        )
        if status == 200:
            online += 1
    print(f"  上报在线状态 {online}/{len(existing)}")
    return existing


def seed_conversation() -> None:
    """建智能体（走 API）+ 直接写一段对话（避免真调模型烧 token）。"""
    agent_id = ""
    # 幂等：已有同名智能体就复用
    status, mine = call("/agents/mine", "GET", None, STUDENT_TOKEN)
    if status == 200:
        reused = next((item for item in mine.get("agents", []) if item.get("name") == "阅读小导师"), None)
        if reused:
            agent_id = reused["agentId"]
            print(f"  复用智能体 {agent_id}")
    if not agent_id:
        status, agent = call(
            "/agents/mine",
            "POST",
            {
                "name": "阅读小导师",
                "description": "陪你把课文读透，会提问也会讲故事。",
                "category": "语文",
                "instructions": "你是小学语文阅读导师，用三年级能懂的话回答，每次最多三句，最后提一个问题。",
                "providerId": "platform-deepseek-text",
            },
            STUDENT_TOKEN,
        )
        if status != 200:
            print(f"  建智能体失败：{status} {agent}")
            return
        agent_id = agent["agentId"]

    connection = sqlite3.connect(DB_PATH)
    existing = connection.execute(
        "select session_id from student_agent_sessions where agent_id=? and owner_id='student-002' limit 1", (agent_id,)
    ).fetchone()
    connection.close()
    if existing:
        print(f"  复用对话 {existing[0]}（已有历史消息）")
        return

    status, session = call(f"/student-agents/{agent_id}/sessions", "POST", None, STUDENT_TOKEN)
    if status != 200:
        print(f"  建对话失败：{status} {session}")
        return
    session_id = session["sessionId"]

    connection = sqlite3.connect(DB_PATH)
    connection.execute(
        "update student_agent_sessions set messages=?, title=?, updated_at=? where session_id=?",
        (json.dumps(CONVERSATION, ensure_ascii=False), "秋天的雨为什么有五颜六色", datetime.now(timezone.utc).isoformat(), session_id),
    )
    connection.commit()
    connection.close()
    print(f"  智能体 {agent_id}，对话 {session_id}（{len(CONVERSATION)} 条消息）")


def seed_share() -> str:
    """给已审作品建公开链接；已存在则复用。"""
    connection = sqlite3.connect(DB_PATH)
    row = connection.execute(
        "select token from share_links where project_id=? and revoked=0 order by created_at desc limit 1",
        (SHARE_ASSET,),
    ).fetchone()
    connection.close()
    if row:
        print(f"  复用分享链接 {row[0]}")
        return row[0]

    status, body = call("/shares", "POST", {"assetId": SHARE_ASSET, "expiresInHours": 720, "allowDownload": False}, ADMIN_TOKEN)
    if status != 200:
        print(f"  建分享链接失败：{status} {body}")
        return ""
    print(f"  分享链接 {body['token']}（{body['expiresAt']} 过期）")
    return body["token"]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--students", type=int, default=30, help="要补多少学生（默认 30，凑满班）")
    args = parser.parse_args()

    print(f"库：{DB_PATH}")
    print("1) 开放课堂")
    open_classroom()
    print("2) 学生与在线状态")
    seed_students(args.students)
    print("3) 带消息的对话")
    seed_conversation()
    print("4) 分享链接")
    token = seed_share()

    status, roster = call(f"/classrooms/{CLASS_ID}/students", token=TEACHER_TOKEN)
    print(f"\n核对：课堂在线 {len(roster.get('students', [])) if isinstance(roster, dict) else '?'} 人（HTTP {status}）")
    if token:
        print(f"分享页：http://127.0.0.1:3000/share/{token}")
        print(f"复跑条件态审计：SHARE_TOKEN={token} node .audit-run/state-audit.mjs")
    # 令牌哈希规则记一下，方便以后造别的会话
    print(f"（令牌规则：access_sessions.token_hash = sha256(token)，如 {hashlib.sha256(STUDENT_TOKEN.encode()).hexdigest()[:12]}… = student-002）")


if __name__ == "__main__":
    main()
