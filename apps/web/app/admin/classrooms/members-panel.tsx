"use client";

import { FormEvent, useEffect, useState } from "react";

import { useConfirm } from "../components/admin-ui-kit";
import {
  ClassroomEnrollmentResult,
  ClassroomWithdrawalResult,
  currentSession,
  enrollClassroomStudent,
  listClassroomStaff,
  listStudentMemberships,
  StudentMembership,
  TeacherAssignmentDraft,
  TeacherAssignmentRole,
  updateClassroomStaff,
  withdrawClassroomStudent,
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
  const confirm = useConfirm();
  // 入班 / 转班
  const [enrollStudentId, setEnrollStudentId] = useState("");
  const [enrollReason, setEnrollReason] = useState("");
  const [enrollResult, setEnrollResult] = useState<ClassroomEnrollmentResult | null>(null);
  // 退班
  const [withdrawStudentId, setWithdrawStudentId] = useState("");
  const [withdrawReason, setWithdrawReason] = useState("");
  const [withdrawResult, setWithdrawResult] = useState<ClassroomWithdrawalResult | null>(null);
  const [withdrawing, setWithdrawing] = useState(false);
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
    setWithdrawResult(null);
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

  async function runWithdraw(studentId: string) {
    const session = currentSession();
    if (!session) return notify("请先登录管理员账号。", "alert");
    setWithdrawing(true);
    try {
      const result = await withdrawClassroomStudent(session.accessToken, classId, studentId, withdrawReason.trim());
      setWithdrawResult(result);
      notify(`已退班：学生 ${result.studentId} 已离开 ${result.classId}，账号上不再挂着班级。`);
      setWithdrawStudentId("");
      setWithdrawReason("");
      if (membershipStudentId.trim() === studentId) void loadMemberships(studentId, false);
    } catch (error) {
      setWithdrawResult(null);
      notify(`退班失败：${error instanceof Error ? error.message : "请稍后重试。"}`, "alert");
    } finally {
      setWithdrawing(false);
    }
  }

  function submitWithdraw(event: FormEvent) {
    event.preventDefault();
    const session = currentSession();
    if (!session || !withdrawStudentId.trim()) return notify("请填写要退班的学生标识并登录管理员账号。", "alert");
    if (session.role !== "platform_admin" && session.role !== "organization_admin") return notify("退班仅机构管理员或平台管理员可以操作。", "alert");
    const studentId = withdrawStudentId.trim();
    confirm.ask({
      title: `让 ${studentId} 退出 ${classId}？`,
      description: "该生会从班级成员里移除，账号上也不再挂这个班，之后进不去这个课堂。成员历史里会留下一条「已离开」记录，作品与积分不受影响。",
      confirmText: "确认退班",
      destructive: true,
      run: () => runWithdraw(studentId),
    });
  }

  function resetAssignmentForm() {    setAssignmentTeacherId("");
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

  async function loadMemberships(studentId: string, announce = true) {
    const session = currentSession();
    if (!session) return notify("请先登录管理员账号。", "alert");
    setMembershipLoading(true);
    setMemberships(null);
    try {
      const list = await listStudentMemberships(session.accessToken, studentId);
      setMemberships(list);
      if (announce) notify(list.length ? `已读取学生 ${studentId} 的 ${list.length} 条班级成员历史。` : "该学生暂无班级成员历史。");
    } catch (error) {
      notify(`读取班级成员历史失败：${error instanceof Error ? error.message : "请稍后重试。"}`, "alert");
    } finally {
      setMembershipLoading(false);
    }
  }

  function submitMemberships(event: FormEvent) {
    event.preventDefault();
    if (!membershipStudentId.trim()) return notify("请填写要查询的学生标识。", "alert");
    void loadMemberships(membershipStudentId.trim());
  }

  return (
    <>
      {confirm.node}
      {feedback && <div className={feedbackKind === "alert" ? "admin-feedback admin-feedback--danger" : "admin-feedback"} role={feedbackKind}>{feedback}</div>}

      <section className="admin-drawer__section">
        <h3>入班 / 转班</h3>
        <p>输入学生标识；若该生已在其他班级，原班级的成员关系会自动结束。</p>
        <form className="admin-field-grid" onSubmit={(event) => void submitEnroll(event)}>
          <label className="admin-field">学生标识（用户 ID 或账号）
            <input value={enrollStudentId} onChange={(event) => setEnrollStudentId(event.target.value)} placeholder="例如 student-001" required />
          </label>
          <label className="admin-field">入班原因（可选）
            <input value={enrollReason} onChange={(event) => setEnrollReason(event.target.value)} placeholder="例如：新学期分班" />
          </label>
          <div className="admin-field--wide admin-drawer__row">
            <button className="admin-primary-button" type="submit">入班 / 转班到 {classId}</button>
          </div>
        </form>
        {enrollResult && <div className="admin-feedback" role="status">
          学生 {enrollResult.studentId} 现属班级 {enrollResult.classId}（加入时间 {new Date(enrollResult.joinedAt).toLocaleString("zh-CN")}）。
          {enrollResult.previousClassId
            ? `这是转班：原班级 ${enrollResult.previousClassId} 的成员关系已结束。`
            : "这是该学生的首次入班。"}
        </div>}
      </section>

      <section className="admin-drawer__section">
        <h3>退班</h3>
        <p>结束该生在本班的在读关系，账号上不再挂着这个班。作品与积分保留，成员历史里留下一条「已离开」。</p>
        <form className="admin-field-grid" onSubmit={submitWithdraw}>
          <label className="admin-field">学生标识（用户 ID 或账号）
            <input value={withdrawStudentId} onChange={(event) => setWithdrawStudentId(event.target.value)} placeholder="例如 student-001" required />
          </label>
          <label className="admin-field">退班原因（可选）
            <input value={withdrawReason} onChange={(event) => setWithdrawReason(event.target.value)} placeholder="例如：转学 / 结课" />
          </label>
          <div className="admin-field--wide admin-drawer__row">
            <button className="admin-primary-button is-danger" type="submit" disabled={withdrawing}>
              {withdrawing ? "退班中…" : `退班离开 ${classId}`}
            </button>
          </div>
        </form>
        {withdrawResult && <div className="admin-feedback" role="status">
          学生 {withdrawResult.studentId} 已于 {new Date(withdrawResult.withdrawnAt).toLocaleString("zh-CN")} 退出 {withdrawResult.classId}。
          {withdrawResult.membershipClosed
            ? "班级成员关系已结束，成员历史里能看到这条记录。"
            : "该生此前只有账号上的班级、没有成员关系记录（存量数据），本次按退班处理，历史里暂无「在读 → 已离开」这一段。"}
        </div>}
      </section>

      <section className="admin-drawer__section">
        <h3>任教关系（主讲 / 助教 / 代课）</h3>
        <p>列表是待保存的草稿，调整完点击底部保存才会写入。</p>
        {staffLoading ? <div className="admin-feedback" role="status">正在读取任教关系…</div>
          : staffError ? <div className="admin-feedback admin-feedback--danger" role="alert">{staffError} <button className="admin-button--quiet" type="button" onClick={() => void loadStaff()}>重试</button></div>
          : <div className="admin-inline-list">
              {assignments.map((item, index) => <div className="admin-mini-row" key={`${item.teacherId}-${item.role}-${index}`}>
                <span className="admin-mini-row__main">
                  <b>{item.teacherId}</b>
                  <span>{roleLabels[item.role] ?? item.role} · {item.validFrom ? item.validFrom.slice(0, 16).replace("T", " ") : "长期"} 至 {item.validUntil ? item.validUntil.slice(0, 16).replace("T", " ") : "长期"}</span>
                </span>
                <span className="admin-mini-row__actions">
                  <button className="admin-button--quiet" type="button" onClick={() => editAssignment(index)}>编辑</button>
                  <button className="admin-button--quiet is-danger" type="button" onClick={() => removeAssignment(index)}>移除</button>
                </span>
              </div>)}
              {assignments.length === 0 && <div className="admin-empty-action"><strong>暂无任教关系</strong><span>在下方新增后保存</span></div>}
            </div>}

        <form className="admin-field-grid" onSubmit={addAssignment}>
          <label className="admin-field">教师标识
            <input value={assignmentTeacherId} onChange={(event) => setAssignmentTeacherId(event.target.value)} placeholder="例如 teacher-001" />
          </label>
          <label className="admin-field">任教角色
            <select value={assignmentRole} onChange={(event) => setAssignmentRole(event.target.value as TeacherAssignmentRole)}>{assignmentRoles.map((role) => <option key={role} value={role}>{roleLabels[role]}</option>)}</select>
          </label>
          <label className="admin-field">生效时间（可选）
            <input type="datetime-local" value={validFrom} onChange={(event) => setValidFrom(event.target.value)} />
          </label>
          <label className="admin-field">失效时间（可选，须晚于生效时间）
            <input type="datetime-local" value={validUntil} onChange={(event) => setValidUntil(event.target.value)} />
          </label>
          <div className="admin-field--wide admin-drawer__row">
            <button className="admin-primary-button" type="submit">{editingIndex === null ? "加入待保存列表" : "更新待保存列表"}</button>
            {editingIndex !== null && <button className="admin-secondary-button" type="button" onClick={resetAssignmentForm}>取消编辑</button>}
            <button className="admin-secondary-button" type="button" disabled={!assignments.length} onClick={() => void saveStaff()}>保存任教关系（{assignments.length} 条）</button>
          </div>
        </form>
      </section>

      <section className="admin-drawer__section">
        <h3>学生班级成员历史</h3>
        <form className="admin-field-grid" onSubmit={(event) => void submitMemberships(event)}>
          <label className="admin-field">学生标识
            <input value={membershipStudentId} onChange={(event) => setMembershipStudentId(event.target.value)} placeholder="例如 student-001" required />
          </label>
          <div className="admin-field--wide admin-drawer__row">
            <button className="admin-primary-button" type="submit">查询成员历史</button>
          </div>
        </form>
        {membershipLoading && <div className="admin-feedback" role="status">正在读取班级成员历史…</div>}
        {memberships && <div className="admin-inline-list">
          {memberships.map((item, index) => <div className="admin-mini-row" key={`${item.classId}-${item.joinedAt}-${index}`}>
            <span className="admin-mini-row__main">
              <b>{item.classId}</b>
              <span>{new Date(item.joinedAt).toLocaleString("zh-CN")} → {item.leftAt ? new Date(item.leftAt).toLocaleString("zh-CN") : "至今"}{item.reason ? ` · ${item.reason}` : ""}</span>
            </span>
            <span className={`status-chip ${item.active ? "status-chip--good" : ""}`}>{item.active ? "在读" : "已离开"}</span>
          </div>)}
          {memberships.length === 0 && <div className="admin-empty-action"><strong>暂无班级成员历史</strong><span>转班后会产生历史记录</span></div>}
        </div>}
      </section>
    </>
  );
}
