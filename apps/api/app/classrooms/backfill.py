"""成员关系回填：把「账号上带着班级、但没有成员关系记录」的存量学生补齐。

背景：`platform_users.class_id` 与 `classroom_memberships` 是两个真相源，`TeachingAccess`
一直靠 `active_class_for_student(...) or user.class_id` 兜底才能判对。存量学生（本地库 30 人、
线上同批）只写了前者，成员历史里一条都没有 —— 一旦有人退班，历史页看不到「他什么时候在哪个班」，
按班级统计也少人。这里在启动时补一条记录，兜底就不再是唯一依据。

三条克制原则：
1. 只补「完全没有活动关系」的学生，已有关系的一条都不碰（以成员关系为准）。
2. `class_id` 指向一个不存在的班级时不补 —— 补一条指向空气的关系只会把问题藏得更深，宁可报出来。
3. 回填失败不阻断启动，与 `sweep_orphan_reservations` 同一处置。
"""

from __future__ import annotations

from typing import Iterable

from .assistance import AssistanceManager

BACKFILL_REASON = "存量回填：账号上有班级，缺成员关系记录"


def backfill_memberships(classrooms: AssistanceManager, students: Iterable[object]) -> dict[str, object]:
    """返回 {"created", "skippedNoClass", "skippedUnknownClass", "conflicts"}，供调用方记日志。"""
    active = {item.student_id: item.class_id for item in classrooms.memberships if item.left_at is None}
    pending: list[tuple[str, str, str]] = []
    skipped_no_class = 0
    skipped_unknown_class: list[str] = []
    conflicts: list[dict[str, str]] = []
    for student in students:
        if getattr(student, "role", "") != "student":
            continue
        student_id = str(getattr(student, "user_id", "") or "")
        class_id = str(getattr(student, "class_id", "") or "").strip()
        if not student_id or not class_id:
            skipped_no_class += 1
            continue
        if class_id not in classrooms.classrooms:
            skipped_unknown_class.append(f"{student_id}->{class_id}")
            continue
        if student_id in active:
            if active[student_id] != class_id:
                conflicts.append({"studentId": student_id, "membershipClassId": active[student_id], "accountClassId": class_id})
            continue
        pending.append((student_id, str(getattr(student, "organization_id", "") or ""), class_id))
    created = classrooms.append_memberships(pending, reason=BACKFILL_REASON)
    return {
        "created": len(created),
        "skippedNoClass": skipped_no_class,
        "skippedUnknownClass": skipped_unknown_class,
        "conflicts": conflicts,
    }
