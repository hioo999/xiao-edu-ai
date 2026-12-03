"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";

import { StaffLifecyclePanel } from "./staff-lifecycle-panel";
import { AdminPageLayout, AdminSection } from "../components/admin-page-layout";
import { ConfirmDialog, Drawer, Tabs, useAdminToast } from "../components/admin-ui-kit";
import { DataTable, type DataTableColumn } from "../components/data-table";
import { useTabFromQuery } from "../components/use-query-tab";
import { AccountBatchPanel } from "../components/panels/organizations-panel";
import {
  createStaff,
  createStaffBatch,
  createStudentAccount,
  currentSession,
  listStaff,
  listExpiringStaff,
  listStudents,
  ManagedStaff,
  ManagedStudent,
  ExpiringStaff,
  resetStudentPassword,
  setAccountsExpiry,
  setAccountsState,
} from "../../../src/api-client";

type AccountRow = { username: string; userId: string; role: string; roleKey: "student" | "teacher" | "admin"; classId: string | null; enabled: boolean; expiresAt: string | null };

/** 学生账号单批取多少条。接口上限 500，取 200 兼顾首屏速度与滚动。 */
const STUDENT_PAGE = 200;

export default function UsersAdminPage() {
  const [tab, setTab] = useState<"directory" | "batch">("directory");
  useTabFromQuery<"directory" | "batch">(["directory", "batch"] as const, setTab, "directory");
  const [students, setStudents] = useState<ManagedStudent[]>([]);
  const [staff, setStaff] = useState<ManagedStaff[]>([]);
  const [expiringStaff, setExpiringStaff] = useState<ExpiringStaff[]>([]);
  const [search, setSearch] = useState("");
  const [roleFilter, setRoleFilter] = useState<"all" | "student" | "staff">("all");
  const [status, setStatus] = useState("");
  const [loading, setLoading] = useState(true);
  /** 上一批取满说明还有更多账号；只加载到 100 条却显示「全部账号」会漏人。 */
  const [hasMoreStudents, setHasMoreStudents] = useState(false);
  const [studentsLoading, setStudentsLoading] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const [studentUsername, setStudentUsername] = useState("");
  const [studentPassword, setStudentPassword] = useState("");
  const [studentClassId, setStudentClassId] = useState("");
  const [studentCredits, setStudentCredits] = useState(100);
  const [staffUsername, setStaffUsername] = useState("");
  const [staffPassword, setStaffPassword] = useState("");
  const [staffRole, setStaffRole] = useState<"teacher" | "organization_admin">("teacher");
  const [staffExpiry, setStaffExpiry] = useState("");
  const [managedUsername, setManagedUsername] = useState("");
  const [resetTarget, setResetTarget] = useState<string | null>(null);
  const [newPassword, setNewPassword] = useState("");
  const [expiryDraft, setExpiryDraft] = useState<string | null>(null);
  const [confirmDisable, setConfirmDisable] = useState(false);
  /** 批量建老师：开学前一个年级十来位老师，逐个填表太低效。 */
  const [staffBatchPrefix, setStaffBatchPrefix] = useState("teacher");
  const [staffBatchCount, setStaffBatchCount] = useState(5);
  const [staffBatchPassword, setStaffBatchPassword] = useState("");
  const [staffBatchBusy, setStaffBatchBusy] = useState(false);
  const [staffBatchResult, setStaffBatchResult] = useState<{ staff: Array<{ username: string; initialPassword: string }>; failed: Array<{ username: string; reason: string }> } | null>(null);
  const managedStaff = staff.find(item => item.username === managedUsername);
  const toast = useAdminToast();

  const session = useMemo(() => currentSession(), []);
  const rows = useMemo<AccountRow[]>(() => [
    ...students.map((student) => ({ username: student.username, userId: student.userId, role: "学生", roleKey: "student" as const, classId: student.classId, enabled: student.enabled, expiresAt: student.expiresAt })),
    ...staff.map((item) => ({ username: item.username, userId: item.userId, role: item.role === "organization_admin" ? "机构管理员" : "教师", roleKey: (item.role === "organization_admin" ? "admin" : "teacher") as "admin" | "teacher", classId: null, enabled: item.enabled, expiresAt: item.expiresAt })),
  ], [students, staff]);

  const filtered = useMemo(() => {
    const keyword = search.trim();
    return rows.filter((row) => {
      if (roleFilter === "student" && row.roleKey !== "student") return false;
      if (roleFilter === "staff" && row.roleKey === "student") return false;
      if (!keyword) return true;
      return row.username.includes(keyword) || row.userId.includes(keyword) || (row.classId ?? "").includes(keyword);
    });
  }, [rows, search, roleFilter]);

  async function refresh() {
    if (!session) return;
    try {
      const [nextStudents, nextStaff, nextExpiringStaff] = await Promise.all([
        listStudents(session.accessToken, session.organizationId, { offset: 0, limit: STUDENT_PAGE }),
        listStaff(session.accessToken, session.organizationId),
        listExpiringStaff(session.accessToken, session.organizationId),
      ]);
      setStudents(nextStudents);
      setHasMoreStudents(nextStudents.length >= STUDENT_PAGE);
      setStaff(nextStaff);
      setExpiringStaff(nextExpiringStaff);
      setStatus("");
    } catch {
      setStatus("无法读取账号列表，请确认管理员已登录。");
    } finally { setLoading(false); }
  }

  /** 接着往后取学生账号，不清空已加载的部分。 */
  async function loadMoreStudents() {
    if (!session || studentsLoading) return;
    setStudentsLoading(true);
    try {
      const batch = await listStudents(session.accessToken, session.organizationId, { offset: students.length, limit: STUDENT_PAGE });
      setStudents((current) => {
        const seen = new Set(current.map((item) => item.userId));
        return [...current, ...batch.filter((item) => !seen.has(item.userId))];
      });
      setHasMoreStudents(batch.length >= STUDENT_PAGE);
    } catch {
      setStatus("读取更多账号失败，请稍后重试。");
    } finally { setStudentsLoading(false); }
  }

  useEffect(() => { void refresh(); }, [session]);

  async function createStudent(event: FormEvent) {
    event.preventDefault();
    if (!session) return;
    try {
      const created = await createStudentAccount(session.accessToken, session.organizationId, {
        username: studentUsername.trim(),
        password: studentPassword,
        classId: studentClassId.trim(),
        initialCredits: studentCredits,
      });
      await refresh();
      setStatus(`已创建学生账号 ${created.username}${created.classId ? `（${created.classId}）` : ""}。`);
      setStudentUsername("");
      setStudentPassword("");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "学生账号创建失败。");
    }
  }

  async function createTeacher(event: FormEvent) {
    event.preventDefault();
    if (!session || !staffUsername.trim() || !staffPassword.trim()) return setStatus("请填写教师/管理员账号与密码。");
    try {
      await createStaff(session.accessToken, session.organizationId, { username: staffUsername.trim(), password: staffPassword, role: staffRole, expiresAt: staffExpiry ? new Date(staffExpiry).toISOString() : null });
      setStaffUsername(""); setStaffPassword(""); setStaffExpiry("");
      toast.show("教师/管理员账号已创建");
      await refresh();
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "创建教师账号失败。");
    }
  }

  async function createTeacherBatch(event: FormEvent) {
    event.preventDefault();
    if (!session) return;
    if (staffBatchPassword.length < 8) return setStatus("批量创建老师的初始密码不少于 8 位。");
    setStaffBatchBusy(true);
    setStatus("");
    try {
      const result = await createStaffBatch(session.accessToken, session.organizationId, {
        prefix: staffBatchPrefix.trim(),
        count: staffBatchCount,
        password: staffBatchPassword,
        role: staffRole,
        expiresAt: staffExpiry ? new Date(staffExpiry).toISOString() : null,
      });
      setStaffBatchResult({ staff: result.staff, failed: result.failed });
      toast.show(`已创建 ${result.staff.length} 位${staffRole === "teacher" ? "教师" : "机构管理员"}账号`);
      await refresh();
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "批量创建老师失败。");
    } finally {
      setStaffBatchBusy(false);
    }
  }

  function downloadStaffCredentials() {
    if (!staffBatchResult?.staff.length) return;
    const csv = ["账号,角色,初始密码", ...staffBatchResult.staff.map((item) => [item.username, staffRole === "teacher" ? "教师" : "机构管理员", item.initialPassword].map((value) => `"${value.replaceAll('"', '""')}"`).join(","))].join("\n");
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob(["\ufeff" + csv], { type: "text/csv;charset=utf-8" }));
    link.download = `教师初始凭据-${new Date().toISOString().slice(0, 10)}.csv`;
    link.click();
    URL.revokeObjectURL(link.href);
  }

  async function bulkSetEnabled(enabled: boolean) {
    if (!session || !selected.length) return setStatus("请先勾选账号。");
    try {
      const changed = await setAccountsState(session.accessToken, session.organizationId, selected, enabled);
      toast.show(`已${enabled ? "启用" : "停用"} ${changed} 个账号`);
      setSelected([]);
      setConfirmDisable(false);
      await refresh();
    } catch {
      setStatus("批量更新失败；任教教师需先完成交接，且不能停用自己的管理账号。");
    }
  }

  async function bulkSetExpiry() {
    if (!session || !selected.length || expiryDraft === null) return;
    if (expiryDraft.trim() && Number.isNaN(new Date(expiryDraft).getTime())) return setStatus("到期时间格式不正确。");
    const expiresAt = expiryDraft.trim() ? new Date(expiryDraft).toISOString() : null;
    try {
      const changed = await setAccountsExpiry(session.accessToken, session.organizationId, selected, expiresAt);
      toast.show(`已更新 ${changed} 个账号的有效期`);
      setSelected([]);
      setExpiryDraft(null);
      await refresh();
    } catch {
      setStatus("批量更新有效期失败。");
    }
  }

  async function resetPassword() {
    if (!session || !resetTarget || !newPassword) return;
    try {
      await resetStudentPassword(session.accessToken, session.organizationId, resetTarget, newPassword);
      toast.show(`已重置 ${resetTarget} 的密码`);
      setResetTarget(null);
      setNewPassword("");
    } catch {
      toast.show("密码重置失败，请确认该账号为学生账号", "error");
    }
  }

  const columns: Array<DataTableColumn<AccountRow>> = [
    {
      key: "username",
      header: "账号",
      size: "minmax(0,1.6fr)",
      render: (row) => (
        <span>
          <strong style={{ fontWeight: 500 }}>{row.username}</strong>
          {row.userId && row.userId !== row.username && (
            <small style={{ display: "block", color: "var(--adm-label-2)", fontSize: 12 }}>{row.userId}</small>
          )}
        </span>
      ),
    },
    { key: "role", header: "角色 / 班级", size: "minmax(0,1fr)", render: (row) => <>{row.role}{row.classId ? ` · ${row.classId}` : ""}</> },
    {
      key: "state",
      header: "状态",
      size: "minmax(0,1.3fr)",
      render: (row) => (
        <span style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <span className={`status-chip ${row.enabled ? "status-chip--good" : "status-chip--muted"}`}>{row.enabled ? "已启用" : "已停用"}</span>
          <small style={{ color: "var(--adm-label-2)", fontSize: 12 }}>
            {row.expiresAt ? `至 ${new Date(row.expiresAt).toLocaleDateString("zh-CN")}` : "永久"}
          </small>
        </span>
      ),
    },
    {
      key: "actions",
      header: "操作",
      size: "80px",
      render: (row) => (
        <>
          {row.roleKey === "student"
            ? <button type="button" onClick={() => { setResetTarget(row.username); setNewPassword(""); }}>重置密码</button>
            : <button type="button" disabled={row.userId === session?.userId} onClick={() => setManagedUsername(row.username)}>管理账号</button>}
        </>
      ),
    },
  ];

  return (
    <>
      <AdminPageLayout eyebrow="ACCOUNT DIRECTORY" title="账号管理" description="统一查看学生与老师账号，批量启停、设置有效期和重置密码。">
        <Tabs<"directory" | "batch"> variant="nav"
          tabs={[
            { value: "directory", label: "账号目录", count: filtered.length },
            { value: "batch", label: "批量创建" },
          ]}
          value={tab}
          onChange={setTab}
        />

        {status && <div className="admin-feedback" role="status">{status}</div>}

        {tab === "batch" && <div className="admin-embedded">
          <AdminSection title="添加老师账号" description="老师和机构管理员账号用于登录后台与教学端，不与学生账号混用。">
            <form className="settings-form" onSubmit={createTeacher}>
              <label>教师/管理员账号<input value={staffUsername} onChange={(event) => setStaffUsername(event.target.value)} placeholder="teacher-01" required /></label>
              <label>初始密码<input type="password" minLength={8} value={staffPassword} onChange={(event) => setStaffPassword(event.target.value)} required /></label>
              <label>角色<select value={staffRole} onChange={(event) => setStaffRole(event.target.value as "teacher" | "organization_admin")}><option value="teacher">教师</option><option value="organization_admin">机构管理员</option></select></label>
              <label>截止时间（可选）<input type="datetime-local" value={staffExpiry} onChange={(event) => setStaffExpiry(event.target.value)} /></label>
              <div className="admin-wide-field"><button className="admin-primary-button" type="submit">创建账号</button></div>
            </form>
            <form className="settings-form" onSubmit={createTeacherBatch} style={{ marginTop: 18, paddingTop: 18, borderTop: "1px solid var(--adm-separator)" }}>
              <label>批量前缀<input value={staffBatchPrefix} onChange={(event) => setStaffBatchPrefix(event.target.value)} placeholder="teacher" required /></label>
              <label>数量<input type="number" min={1} max={50} value={staffBatchCount} onChange={(event) => setStaffBatchCount(Number(event.target.value) || 1)} required /></label>
              <label>统一初始密码<input type="password" minLength={8} value={staffBatchPassword} onChange={(event) => setStaffBatchPassword(event.target.value)} placeholder="不少于 8 位" required /></label>
              <label>沿用上面选择的角色与截止时间<small style={{ color: "var(--adm-label-2)" }}>角色、截止时间与单个创建共用同一组输入。</small></label>
              <div className="admin-wide-field"><button className="admin-primary-button" type="submit" disabled={staffBatchBusy}>{staffBatchBusy ? "正在创建…" : "批量创建老师"}</button></div>
            </form>
            {staffBatchResult && (
              <div className="admin-feedback">
                <strong>本批已创建 {staffBatchResult.staff.length} 个账号</strong>
                {staffBatchResult.failed.length > 0 && `，${staffBatchResult.failed.length} 个失败：${staffBatchResult.failed.map((item) => `${item.username}（${item.reason}）`).join("、")}`}
                。初始密码只在这里显示一次。
                <button type="button" onClick={downloadStaffCredentials}>下载本批凭据 CSV</button>
              </div>
            )}
          </AdminSection>
          <AdminSection title="添加学生账号（插班生）" description="单个补建账号，用户名自己定；班级留空则先建账号，之后再进班级加入。">
            <form className="settings-form" onSubmit={createStudent}>
              <label>学生账号<input value={studentUsername} onChange={(event) => setStudentUsername(event.target.value)} placeholder="transfer-001" required /></label>
              <label>初始密码<input type="password" minLength={8} value={studentPassword} onChange={(event) => setStudentPassword(event.target.value)} required /></label>
              <label>班级 ID（可选）<input value={studentClassId} onChange={(event) => setStudentClassId(event.target.value)} placeholder="class-001" /></label>
              <label>初始积分<input type="number" min={0} max={1000000} value={studentCredits} onChange={(event) => setStudentCredits(Number(event.target.value))} /></label>
              <div className="admin-wide-field"><button className="admin-primary-button" type="submit">创建学生账号</button></div>
            </form>
          </AdminSection>
          <AccountBatchPanel />
        </div>}

        {tab === "directory" && <>
          {expiringStaff.length > 0 && (
            <AdminSection title="即将到期提醒" description="以下工作人员将在 7 天内失去登录和教学写入权限；教师请先完成交接。">
              <p className="admin-scroll-hint" aria-hidden="true">左右滑动表格，查看状态与操作 →</p>
              <div className="admin-log-table" data-cols="5">
                <div className="admin-log-head"><span>账号</span><span>角色</span><span>剩余时间</span><span>未完成任务</span><span>操作</span></div>
                {expiringStaff.map((item) => (
                  <div key={item.userId}>
                    <span>{item.username}</span>
                    <span>{item.role === "teacher" ? "教师" : "机构管理员"}</span>
                    <span>{item.daysRemaining === 0 ? "今天到期" : `${item.daysRemaining} 天后`}<small style={{ color: "var(--adm-label-2)", fontSize: 12, display: "block" }}>{new Date(item.expiresAt).toLocaleDateString("zh-CN")}</small></span>
                    <span>{item.pendingTaskCount ? `${item.pendingTaskCount} 个生成任务` : "无"}</span>
                    <span><button type="button" onClick={() => setManagedUsername(item.username)}>打开管理</button></span>
                  </div>
                ))}
              </div>
            </AdminSection>
          )}

          <AdminSection
            title="账号目录"
            description={`已加载 ${students.length} 个学生账号 + ${staff.length} 个教师/管理员，当前条件下 ${filtered.length} 个${hasMoreStudents ? "（学生账号还没加载完）" : ""}`}
            toolbar={<>
              <div className="admin-toolbar-group">
                <select className="admin-toolbar__select" value={roleFilter} onChange={(event) => setRoleFilter(event.target.value as "all" | "student" | "staff")} aria-label="按角色筛选">
                  <option value="all">全部角色</option>
                  <option value="student">学生</option>
                  <option value="staff">老师</option>
                </select>
                <input className="admin-toolbar__select" style={{ minWidth: 180 }} value={search} onChange={(event) => setSearch(event.target.value)} placeholder="搜索账号、ID 或班级" aria-label="搜索账号" />
              </div>
              <div className="admin-inline-actions">
                {selected.length > 0 && <span style={{ color: "var(--adm-label-2)", fontSize: 12 }}>已选 {selected.length} 项</span>}
                <button className="admin-secondary-button" type="button" disabled={selected.length === 0} onClick={() => void bulkSetEnabled(true)}>批量启用</button>
                <button className="admin-secondary-button" type="button" disabled={selected.length === 0} onClick={() => setConfirmDisable(true)}>批量停用</button>
                <button className="admin-secondary-button" type="button" disabled={selected.length === 0} onClick={() => setExpiryDraft("")}>批量设置有效期</button>
              </div>
            </>}
          >
            <DataTable
              rows={filtered}
              columns={columns}
              rowKey={(row) => row.username}
              loading={loading}
              loadingText="正在读取账号目录…"
              selectable
              selected={selected}
              onSelectedChange={setSelected}
              empty={<><strong>暂无匹配账号</strong><span>换个关键词，或先在「批量创建」生成学生账号。</span></>}
              rowActionsLabel="账号目录"
            />
            {hasMoreStudents && (
              <div className="admin-inline-actions" style={{ marginTop: 10 }}>
                <button className="admin-secondary-button" type="button" disabled={studentsLoading} onClick={() => void loadMoreStudents()}>
                  {studentsLoading ? "读取中…" : "加载更多学生账号"}
                </button>
                <small style={{ color: "var(--adm-label-2)" }}>学生账号按批复读取；搜索只在已加载的账号里找，目标不在这里时先加载更多。</small>
              </div>
            )}
          </AdminSection>
        </>}
      </AdminPageLayout>

      {managedStaff && session && <StaffLifecyclePanel key={managedStaff.userId} staff={managedStaff} colleagues={staff} session={session} onChanged={refresh} onClose={() => setManagedUsername("")} />}

      <Drawer
        open={resetTarget !== null}
        title={`重置 ${resetTarget ?? ""} 的密码`}
        description="不少于 8 位。重置后该账号需用新密码重新登录。"
        onClose={() => setResetTarget(null)}
        footer={<>
          <button className="admin-secondary-button" type="button" onClick={() => setResetTarget(null)}>取消</button>
          <button className="admin-primary-button" type="button" disabled={newPassword.length < 8} onClick={() => void resetPassword()}>确认重置</button>
        </>}
      >
        <label>新密码<input type="password" minLength={8} value={newPassword} onChange={(event) => setNewPassword(event.target.value)} autoFocus /></label>
      </Drawer>

      <Drawer
        open={expiryDraft !== null}
        title="批量设置有效期"
        description={`将对已选的 ${selected.length} 个账号生效，留空表示永久有效。`}
        onClose={() => setExpiryDraft(null)}
        footer={<>
          <button className="admin-secondary-button" type="button" onClick={() => setExpiryDraft(null)}>取消</button>
          <button className="admin-primary-button" type="button" onClick={() => void bulkSetExpiry()}>保存有效期</button>
        </>}
      >
        <label>到期时间<input type="datetime-local" value={expiryDraft ?? ""} onChange={(event) => setExpiryDraft(event.target.value)} /></label>
      </Drawer>

      <ConfirmDialog
        open={confirmDisable}
        title={`停用 ${selected.length} 个账号？`}
        description="停用后这些账号无法登录。任教教师需先完成交接，管理账号不能停用自己。"
        confirmText="停用账号"
        destructive
        onConfirm={() => void bulkSetEnabled(false)}
        onCancel={() => setConfirmDisable(false)}
      />
      {toast.node}
    </>
  );
}
