"use client";

import { FormEvent, useEffect, useState } from "react";

import { AdminSection } from "../components/admin-page-layout";
import {
  ClassroomEnrollmentResult,
  currentSession,
  enrollClassroomStudent,
  listClassroomStaff,
  listStudentMemberships,
  StudentMembership,
  TeacherAssignmentDraft,
  TeacherAssignmentRole,
  updateClassroomStaff,
} from "../../../src/api-client";

const roleLabels: Record<TeacherAssignmentRole, string> = { lead: "主讲", assistant: "助教", substitute: "代课" };
const assignmentRoles: TeacherAssignmentRole[] = ["lead", "assistant", "substitute"];

/** datetime-local 的值形如 2026-01-01T09:00；两者都存在时必须保证失效晚于生效。 */
function invalidAssignmentPeriod(validFrom: string, validUntil: string): boolean {
  return Boolean(validFrom && validUntil && validUntil <= validFrom);
}

function toDateTimeLocal(value: string | null): string {
  return value ? value.slice(0, 16) : "";
}

function toApiDateTime(value: string): string | null {
  return value ? value : null;
}

export function ClassroomMembersPanel({ classId, onClose }: { classId: string; onClose: () => void }) {
  // 入班 / 转班
  const [enrollStudentId, setEnrollStudentId] = useState("");
  const [enrollReason, setEnrollReason] = useState("");
  const [enrollResult, setEnrollResult] = useState<ClassroomEnrollmentResult | null>(null);
  // 任教关系
  const [assignments, setAssignments] = useState<TeacherAssignmentDraft[]>([]);
  const [staffLoading, setStaffLoading] = useState(true);
  const [staffError, setStaffError] = useState("");
  const [assignmentTeacherId, setAssignmentTeacherId] = useState("");
  const [assignmentRole, setAssignmentRole] = useState<TeacherAssignmentRole>("lead");
  const [validFrom, setValidFrom] = useState("");
  const [validUntil, setValidUntil] = useState("");
  const [editingIndex, setEditingIndex] = useState<number | null>(null);
  // 学生成员历史
  const [membershipStudentId, setMembershipStudentId] = useState("");
  const [memberships, setMemberships] = useState<StudentMembership[] | null>(null);
  const [membershipLoading, setMembershipLoading] = useState(false);
  // 成功 / 失败反馈
  const [feedback, setFeedback] = useState("");
  const [feedbackKind, setFeedbackKind] = useState<"status" | "alert">("status");

  function notify(message: string, kind: "status" | "alert" = "status") {
    setFeedback(message);
    setFeedbackKind(kind);
  }

  async function loadStaff() {
    const session = currentSession();
    if (!session) { setStaffLoading(false); return setStaffError("请先登录管理员账号。"); }
    setStaffLoading(true);
    setStaffError("");
    try {
      const list = await listClassroomStaff(session.accessToken, classId);
      setAssignments(list.map((item) => ({ teacherId: item.teacherId, role: item.role, validFrom: item.validFrom, validUntil: item.validUntil })));
      setStaffLoading(false);
    } catch (error) {
      setStaffLoading(false);
      setStaffError(error instanceof Error ? error.message : "无法读取任教关系。");
    }
  }

  useEffect(() => {
    setEnrollResult(null);
    setMemberships(null);
    resetAssignmentForm();
    void loadStaff();
  }, [classId]);

  async function submitEnroll(event: FormEvent) {
    event.preventDefault();
    const session = currentSession();
    if (!session || !enrollStudentId.trim()) return notify("请填写学生标识并登录管理员账号。", "alert");
    if (session.role !== "platform_admin" && session.role !== "organization_admin") return notify("入班 / 转班仅机构管理员或平台管理员可以操作。", "alert");
    try {
      const result = await enrollClassroomStudent(session.accessToken, classId, enrollStudentId.trim(), enrollReason.trim());
      setEnrollResult(result);
      notify(result.previousClassId
        ? `已转班：学生 ${result.studentId} 从 ${result.previousClassId} 转入 ${result.classId}。`
        : `已入班：学生 ${result.studentId} 已加入 ${result.classId}。`);
      setEnrollStudentId("");
      setEnrollReason("");
    } catch (error) {
      setEnrollResult(null);
      notify(`入班失败：${error instanceof Error ? error.message : "请稍后重试。"}`, "alert");
    }
  }

  function resetAssignmentForm() {
    setAssignmentTeacherId("");
    setAssignmentRole("lead");
    setValidFrom("");
    setValidUntil("");
    setEditingIndex(null);
  }

  function addAssignment(event: FormEvent) {
    event.preventDefault();
    if (!assignmentTeacherId.trim()) return notify("请填写教师标识。", "alert");
    if (invalidAssignmentPeriod(validFrom, validUntil)) return notify("失效时间必须晚于生效时间。", "alert");
    const draft: TeacherAssignmentDraft = { teacherId: assignmentTeacherId.trim(), role: assignmentRole, validFrom: toApiDateTime(validFrom), validUntil: toApiDateTime(validUntil) };
    setAssignments((items) => editingIndex === null ? [...items, draft] : items.map((item, index) => index === editingIndex ? draft : item));
    notify(editingIndex === null ? "已加入待保存的任教关系，请点击「保存任教关系」提交。" : "已修改待保存的任教关系，请点击「保存任教关系」提交。");
    resetAssignmentForm();
  }

  function editAssignment(index: number) {
    const item = assignments[index];
    setAssignmentTeacherId(item.teacherId);
    setAssignmentRole(item.role);
    setValidFrom(toDateTimeLocal(item.validFrom ?? null));
    setValidUntil(toDateTimeLocal(item.validUntil ?? null));
    setEditingIndex(index);
  }

  function removeAssignment(index: number) {
    setAssignments((items) => items.filter((_, current) => current !== index));
    if (editingIndex === index) resetAssignmentForm();
    notify("已从待保存列表移除，请点击「保存任教关系」提交。");
  }

  async function saveStaff() {
    const session = currentSession();
    if (!session) return notify("请先登录管理员账号。", "alert");
    if (session.role !== "platform_admin" && session.role !== "organization_admin") return notify("任教关系仅机构管理员或平台管理员可以保存。", "alert");
    if (!assignments.length) return notify("至少需要保留一条任教关系。", "alert");
    if (assignments.some((item) => invalidAssignmentPeriod(item.validFrom ?? "", item.validUntil ?? ""))) return notify("失效时间必须晚于生效时间，请检查列表。", "alert");
    try {
      const saved = await updateClassroomStaff(session.accessToken, classId, assignments);
      setAssignments(saved.map((item) => ({ teacherId: item.teacherId, role: item.role, validFrom: item.validFrom, validUntil: item.validUntil })));
      resetAssignmentForm();
      notify(`已保存 ${classId} 的 ${saved.length} 条任教关系。`);
    } catch (error) {
      notify(`保存任教关系失败：${error instanceof Error ? error.message : "请稍后重试。"}`, "alert");
    }
  }

  async function submitMemberships(event: FormEvent) {
    event.preventDefault();
    const session = currentSession();
    if (!session || !membershipStudentId.trim()) return notify("请填写要查询的学生标识。", "alert");
    setMembershipLoading(true);
    setMemberships(null);
    try {
      const list = await listStudentMemberships(session.accessToken, membershipStudentId.trim());
      setMemberships(list);
      notify(list.length ? `已读取学生 ${membershipStudentId.trim()} 的 ${list.length} 条班级成员历史。` : "该学生暂无班级成员历史。");
    } catch (error) {
      notify(`读取班级成员历史失败：${error instanceof Error ? error.message : "请稍后重试。"}`, "alert");
    } finally {
      setMembershipLoading(false);
    }
  }

  return (
    <AdminSection title={`${classId} · 成员与任教`} description="入班 / 转班、主讲 / 助教 / 代课及有效期，以及学生班级成员历史。" toolbar={<button className="admin-button--quiet" type="button" onClick={onClose}>收起</button>}>
      {feedback && <div className="admin-feedback" role={feedbackKind}>{feedback}</div>}

      <div className="settings-form">
        <strong>入班 / 转班</strong>
        <form className="settings-form" onSubmit={(event) => void submitEnroll(event)}>
          <label>学生标识（用户 ID 或账号）<input value={enrollStudentId} onChange={(event) => setEnrollStudentId(event.target.value)} placeholder="例如 student-001" required /></label>
          <label>入班原因（可选）<input value={enrollReason} onChange={(event) => setEnrollReason(event.target.value)} placeholder="例如：新学期分班" /></label>
          <button className="admin-primary-button" type="submit">入班 / 转班到 {classId}</button>
        </form>
        {enrollResult && <div className="admin-feedback" role="status">
          学生 {enrollResult.studentId} 现属班级 {enrollResult.classId}（加入时间 {new Date(enrollResult.joinedAt).toLocaleString("zh-CN")}）。
          {enrollResult.previousClassId
            ? `这是转班：原班级 ${enrollResult.previousClassId} 的成员关系已结束。`
            : "这是该学生的首次入班。"}
        </div>}
      </div>

      <div className="settings-form">
        <strong>任教关系（主讲 / 助教 / 代课）</strong>
        {staffLoading ? <div className="admin-feedback" role="status">正在读取任教关系…</div>
          : staffError ? <div className="admin-feedback" role="alert">{staffError} <button type="button" onClick={() => void loadStaff()}>重试</button></div>
          : <div className="admin-log-table">
              <div className="admin-log-head"><span>教师</span><span>角色</span><span>生效时间</span><span>失效时间</span><span>操作</span></div>
              {assignments.map((item, index) => <div key={`${item.teacherId}-${item.role}-${index}`}>
                <span>{item.teacherId}</span>
                <span>{roleLabels[item.role] ?? item.role}</span>
                <span>{item.validFrom ? item.validFrom.slice(0, 16).replace("T", " ") : "长期"}</span>
                <span>{item.validUntil ? item.validUntil.slice(0, 16).replace("T", " ") : "长期"}</span>
                <span><button type="button" onClick={() => editAssignment(index)}>编辑</button><button type="button" onClick={() => removeAssignment(index)}>移除</button></span>
              </div>)}
              {assignments.length === 0 && <div className="admin-empty-action"><span>暂无任教关系</span><span>在下方新增后保存</span></div>}
            </div>}
        <form className="settings-form" onSubmit={addAssignment}>
          <label>教师标识<input value={assignmentTeacherId} onChange={(event) => setAssignmentTeacherId(event.target.value)} placeholder="例如 teacher-001" /></label>
          <label>任教角色<select value={assignmentRole} onChange={(event) => setAssignmentRole(event.target.value as TeacherAssignmentRole)}>{assignmentRoles.map((role) => <option key={role} value={role}>{roleLabels[role]}</option>)}</select></label>
          <label>生效时间（可选）<input type="datetime-local" value={validFrom} onChange={(event) => setValidFrom(event.target.value)} /></label>
          <label>失效时间（可选，须晚于生效时间）<input type="datetime-local" value={validUntil} onChange={(event) => setValidUntil(event.target.value)} /></label>
          <div><button className="admin-primary-button" type="submit">{editingIndex === null ? "加入待保存列表" : "更新待保存列表"}</button>{editingIndex !== null && <button className="admin-button--quiet" type="button" onClick={resetAssignmentForm}>取消编辑</button>}</div>
        </form>
        <button className="admin-primary-button" type="button" onClick={() => void saveStaff()}>保存任教关系（提交全部 {assignments.length} 条）</button>
      </div>

      <div className="settings-form">
        <strong>学生班级成员历史</strong>
        <form className="settings-form" onSubmit={(event) => void submitMemberships(event)}>
          <label>学生标识<input value={membershipStudentId} onChange={(event) => setMembershipStudentId(event.target.value)} placeholder="例如 student-001" required /></label>
          <button className="admin-primary-button" type="submit">查询成员历史</button>
        </form>
        {membershipLoading && <div className="admin-feedback" role="status">正在读取班级成员历史…</div>}
        {memberships && <div className="admin-log-table">
          <div className="admin-log-head"><span>班级</span><span>状态</span><span>加入时间</span><span>离开时间</span><span>原因</span></div>
          {memberships.map((item, index) => <div key={`${item.classId}-${item.joinedAt}-${index}`}>
            <span>{item.classId}</span>
            <span>{item.active ? "在读" : "已离开"}</span>
            <span>{new Date(item.joinedAt).toLocaleString("zh-CN")}</span>
            <span>{item.leftAt ? new Date(item.leftAt).toLocaleString("zh-CN") : "—"}</span>
            <span>{item.reason || "—"}</span>
          </div>)}
          {memberships.length === 0 && <div className="admin-empty-action"><span>暂无班级成员历史</span><span>转班后会产生历史记录</span></div>}
        </div>}
      </div>
    </AdminSection>
  );
}
