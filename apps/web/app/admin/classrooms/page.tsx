"use client";

import { useEffect, useMemo, useState } from "react";
import { Plus } from "lucide-react";

import { AdminPageLayout, AdminSection } from "../components/admin-page-layout";
import { DataTable, type DataTableColumn } from "../components/data-table";
import { Drawer, useAdminToast, useConfirm } from "../components/admin-ui-kit";
import {
  createClassroom,
  currentSession,
  getClassroom,
  listClassrooms,
  ManagedClassroom,
  saveClassroomSchedule,
  setClassroomState,
} from "../../../src/api-client";
import { ClassroomMembersPanel } from "./members-panel";

const STATE_LABEL: Record<ManagedClassroom["state"], string> = { open: "开放中", paused: "已暂停", closed: "已结束" };
/** 与后端 Python weekday() 一致：0=周一 … 6=周日，勾选框 index 直接作为值。 */
const WEEKDAY_LABELS = ["一", "二", "三", "四", "五", "六", "日"];

export default function ClassroomsPage() {
  const [classrooms, setClassrooms] = useState<ManagedClassroom[]>([]);
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [classId, setClassId] = useState("");
  const [creating, setCreating] = useState(false);
  const [membersClassId, setMembersClassId] = useState("");
  const [scheduleTarget, setScheduleTarget] = useState<string | null>(null);
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [weekdays, setWeekdays] = useState<number[]>([0, 1, 2, 3, 4]);
  /**
   * 一天可以有多个开放时段（上午 + 下午）。原先只存一个 startTime/endTime，
   * 保存时写死 `dailyWindows: [{start, end}]`：既有课表有几个时段、有没有节假日，
   * 一次保存就全被抹成一个时段。这里按数组编辑，原样写回。
   */
  const [windows, setWindows] = useState<{ start: string; end: string }[]>([{ start: "14:00", end: "18:00" }]);
  const [holidays, setHolidays] = useState("");
  const [savingSchedule, setSavingSchedule] = useState(false);
  const toast = useAdminToast();
  const confirm = useConfirm();

  async function refresh() {
    const session = currentSession();
    if (!session) return;
    try {
      setClassrooms(await listClassrooms(session.accessToken));
      setStatus("");
    } catch {
      setStatus("暂时无法读取课堂列表，请确认管理员账号已登录。");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void refresh(); }, []);

  const filtered = useMemo(() => {
    const keyword = search.trim();
    if (!keyword) return classrooms;
    return classrooms.filter((item) => item.classId.includes(keyword));
  }, [classrooms, search]);

  const openCount = classrooms.filter((item) => item.state === "open").length;
  const totalOnline = classrooms.reduce((sum, item) => sum + item.onlineStudents, 0);

  async function submitCreate() {
    const session = currentSession();
    if (!session) return;
    if (!classId.trim()) return setStatus("请填写课堂编号，例如 class-3-2。");
    setCreating(true);
    try {
      await createClassroom(session.accessToken, classId.trim());
      toast.show(`课堂 ${classId.trim()} 已创建，接下来可开放课堂并添加任教老师`);
      setCreateOpen(false);
      setClassId("");
      await refresh();
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "创建课堂失败。");
    } finally {
      setCreating(false);
    }
  }

  async function changeState(classroom: ManagedClassroom, next: ManagedClassroom["state"]) {
    const session = currentSession();
    if (!session || next === classroom.state) return;
    const apply = async () => {
      try {
        await setClassroomState(session.accessToken, classroom.classId, next);
        await refresh();
        toast.show(`课堂 ${classroom.classId} 已${next === "open" ? "开放" : next === "paused" ? "暂停" : "结束"}`);
      } catch {
        toast.show("课堂状态更新失败", "error");
      }
    };
    if (next === "closed") {
      confirm.ask({
        title: `结束课堂 ${classroom.classId}？`,
        description: "结束后学生将立即退出课堂，无法再进入，也不会自动恢复。如需重新上课请重新开放。",
        confirmText: "结束课堂",
        destructive: true,
        run: apply,
      });
      return;
    }
    await apply();
  }

  async function openSchedule(classroom: ManagedClassroom) {
    const session = currentSession();
    if (!session) return;
    try {
      const detail = await getClassroom(session.accessToken, classroom.classId);
      const schedule = detail.schedule;
      setStartDate(schedule?.startDate ?? "");
      setEndDate(schedule?.endDate ?? "");
      setWeekdays(schedule?.weekdays ?? [0, 1, 2, 3, 4]);
      setWindows(schedule?.dailyWindows?.length ? schedule.dailyWindows.map((window) => ({ start: window.start, end: window.end })) : [{ start: "14:00", end: "18:00" }]);
      setHolidays((schedule?.holidayExceptions ?? []).join("\n"));
      setScheduleTarget(classroom.classId);
    } catch {
      toast.show("无法读取课堂时段设置", "error");
    }
  }

  async function submitSchedule() {
    const session = currentSession();
    if (!session || !scheduleTarget) return;
    if (!startDate || !endDate) return setStatus("请补全课表日期。");
    if (weekdays.length === 0) return setStatus("至少选择一天上课星期。");
    if (windows.length === 0) return setStatus("至少保留一个开放时段。");
    const badWindow = windows.find((window) => !window.start || !window.end || window.end <= window.start);
    if (badWindow) return setStatus("每个时段的结束时间都必须晚于开始时间。");
    // 后端 holidayExceptions 是 set[date]，格式不对会直接 422，先在本地拦一次。
    const holidayList = holidays.split("\n").map((line) => line.trim()).filter(Boolean);
    const badHoliday = holidayList.find((day) => !/^\d{4}-\d{2}-\d{2}$/.test(day));
    if (badHoliday) return setStatus(`节假日要写成 2026-01-01 这种格式：${badHoliday}`);
    setSavingSchedule(true);
    try {
      await saveClassroomSchedule(session.accessToken, scheduleTarget, {
        startDate,
        endDate,
        weekdays,
        dailyWindows: windows,
        holidayExceptions: holidayList,
      });
      toast.show(`已保存 ${scheduleTarget} 的开放时段`);
      setScheduleTarget(null);
    } catch {
      setStatus("课表保存失败，请检查日期和时间。");
    } finally {
      setSavingSchedule(false);
    }
  }

  const columns: Array<DataTableColumn<ManagedClassroom>> = [
    {
      key: "classId",
      header: "课堂 / 班级",
      size: "minmax(0,1.6fr)",
      render: (row) => (
        <span>
          <strong style={{ fontWeight: 500 }}>{row.classId}</strong>
          <small style={{ display: "block", color: "var(--adm-label-2)", fontSize: 11, marginTop: 2 }}>{row.teacherCount} 位教师</small>
        </span>
      ),
    },
    {
      key: "state",
      header: "状态",
      size: "132px",
      render: (row) => (
        <select
          className="admin-toolbar__select"
          style={{ minWidth: 104 }}
          value={row.state}
          aria-label={`${row.classId} 的状态`}
          onChange={(event) => void changeState(row, event.target.value as ManagedClassroom["state"])}
        >
          {(Object.keys(STATE_LABEL) as ManagedClassroom["state"][]).map((value) => (
            <option key={value} value={value}>{STATE_LABEL[value]}</option>
          ))}
        </select>
      ),
    },
    {
      key: "online",
      header: "在线",
      size: "72px",
      end: true,
      render: (row) => <span style={{ fontVariantNumeric: "tabular-nums" }}>{row.onlineStudents}</span>,
    },
    {
      key: "help",
      header: "需要帮助",
      size: "96px",
      end: true,
      render: (row) => row.helpNeeded > 0
        ? <span className="status-chip status-chip--warn">{row.helpNeeded} 人</span>
        : <span style={{ color: "var(--adm-label-3)" }}>—</span>,
    },
    {
      key: "actions",
      header: "操作",
      size: "224px",
      end: true,
      render: (row) => (
        <>
          <button type="button" onClick={() => setMembersClassId(row.classId)}>成员与任教</button>
          <button type="button" onClick={() => void openSchedule(row)}>排课时段</button>
          <a href={`/teacher/classroom?classId=${encodeURIComponent(row.classId)}`}>监看</a>
        </>
      ),
    },
  ];

  return (
    <>
      <AdminPageLayout
        eyebrow="CLASSROOM OPERATIONS"
        title="课堂与排课"
        description="创建课堂、分配任教老师、设置 AI 创作开放时段。学生只有在课堂开放且处于时段内才能调用 AI。"
        actions={
          <button className="admin-primary-button" type="button" onClick={() => { setCreateOpen(true); setStatus(""); }}>
            <Plus size={14} aria-hidden="true" /> 新建课堂
          </button>
        }
      >
        {status && <div className="admin-feedback" role="status">{status}</div>}

        <AdminSection
          title="课堂目录"
          description={`${classrooms.length} 个课堂 · ${openCount} 个开放中 · ${totalOnline} 名学生在线`}
          toolbar={
            <input
              className="admin-toolbar__select"
              style={{ minWidth: 180 }}
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="搜索课堂编号"
              aria-label="搜索课堂编号"
            />
          }
        >
          <DataTable
            rows={filtered}
            columns={columns}
            rowKey={(row) => row.classId}
            loading={loading}
            loadingText="正在读取课堂列表…"
            rowActionsLabel="课堂目录"
            empty={
              <>
                <strong>{classrooms.length === 0 ? "还没有创建课堂" : "没有匹配的课堂"}</strong>
                <span>{classrooms.length === 0 ? "点右上角「新建课堂」，课堂编号一般对应班级，例如 class-3-2。" : "换个关键词试试。"}</span>
              </>
            }
          />
        </AdminSection>

      </AdminPageLayout>

      <Drawer
        open={Boolean(membersClassId)}
        title={membersClassId ? `${membersClassId} · 成员与任教` : "成员与任教"}
        description="入班 / 转班、主讲 / 助教 / 代课及有效期，以及学生班级成员历史。"
        width={640}
        onClose={() => setMembersClassId("")}
        footer={<button className="admin-secondary-button" type="button" onClick={() => setMembersClassId("")}>关闭</button>}
      >
        {membersClassId && <ClassroomMembersPanel classId={membersClassId} onClose={() => setMembersClassId("")} />}
      </Drawer>

      <Drawer
        open={createOpen}
        title="新建课堂"
        description="课堂编号对应班级，创建后可以设置开放时段并添加任教老师。"
        onClose={() => { if (!creating) setCreateOpen(false); }}
        footer={
          <>
            <button className="admin-secondary-button" type="button" disabled={creating} onClick={() => setCreateOpen(false)}>取消</button>
            <button className="admin-primary-button" type="button" disabled={creating || !classId.trim()} onClick={() => void submitCreate()}>
              {creating ? "创建中…" : "创建课堂"}
            </button>
          </>
        }
      >
        <label>
          课堂 / 班级编号
          <input value={classId} onChange={(event) => setClassId(event.target.value)} placeholder="例如 class-3-2" autoFocus />
        </label>
      </Drawer>

      <Drawer
        open={scheduleTarget !== null}
        title={`${scheduleTarget ?? ""} · AI 创作开放时段`}
        description="学生只有在课堂开放且落在下列日期、星期与时间内，才能调用 AI。"
        onClose={() => { if (!savingSchedule) setScheduleTarget(null); }}
        footer={
          <>
            <button className="admin-secondary-button" type="button" disabled={savingSchedule} onClick={() => setScheduleTarget(null)}>取消</button>
            <button className="admin-primary-button" type="button" disabled={savingSchedule} onClick={() => void submitSchedule()}>
              {savingSchedule ? "保存中…" : "保存时段"}
            </button>
          </>
        }
      >
        <label>开始日期<input type="date" value={startDate} onChange={(event) => setStartDate(event.target.value)} /></label>
        <label>结束日期<input type="date" value={endDate} onChange={(event) => setEndDate(event.target.value)} /></label>
        <div className="admin-wide-field">
          <strong style={{ display: "block", fontSize: "var(--adm-fs-caption1)", marginBottom: 6 }}>每天开放时段（可多段）</strong>
          <div style={{ display: "grid", gap: 8 }}>
            {windows.map((window, index) => (
              <div key={index} style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <input aria-label={`第 ${index + 1} 段开始`} type="time" value={window.start} onChange={(event) => setWindows((current) => current.map((item, i) => i === index ? { ...item, start: event.target.value } : item))} />
                <span style={{ color: "var(--adm-label-2)" }}>至</span>
                <input aria-label={`第 ${index + 1} 段结束`} type="time" value={window.end} onChange={(event) => setWindows((current) => current.map((item, i) => i === index ? { ...item, end: event.target.value } : item))} />
                {windows.length > 1 && <button type="button" className="admin-button--quiet" onClick={() => setWindows((current) => current.filter((_, i) => i !== index))}>移除</button>}
              </div>
            ))}
          </div>
          <button type="button" className="admin-secondary-button" style={{ marginTop: 8 }} onClick={() => setWindows((current) => [...current, { start: "14:00", end: "16:00" }])}>添加时段</button>
        </div>
        <label className="admin-wide-field">节假日（每行一个，如 2026-01-01，当天不开放）<textarea rows={3} value={holidays} onChange={(event) => setHolidays(event.target.value)} placeholder={"2026-01-01\n2026-05-01"} /></label>
        <div className="admin-wide-field">
          <strong style={{ display: "block", fontSize: "var(--adm-fs-caption1)", marginBottom: 6 }}>上课星期</strong>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 12 }}>
            {WEEKDAY_LABELS.map((label, index) => (
              <label key={label} className="admin-checkbox-row">
                <input
                  type="checkbox"
                  checked={weekdays.includes(index)}
                  onChange={() => setWeekdays((current) => current.includes(index) ? current.filter((day) => day !== index) : [...current, index])}
                />
                周{label}
              </label>
            ))}
          </div>
        </div>
      </Drawer>

      {confirm.node}
      {toast.node}
    </>
  );
}
