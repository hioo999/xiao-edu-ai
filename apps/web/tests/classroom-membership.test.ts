import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";

import { enrollClassroomStudent, listClassroomStaff, listStudentMemberships, updateClassroomStaff, withdrawClassroomStudent } from "../src/api-client.ts";

function stubFetch(handler: (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>) {
  const original = globalThis.fetch;
  globalThis.fetch = handler as typeof fetch;
  return () => { globalThis.fetch = original; };
}

test("POST /classrooms/{id}/members maps the enrollment result including previousClassId", async () => {
  const calls: { url: string; method: string; body: string }[] = [];
  const restore = stubFetch(async (input, init) => {
    calls.push({ url: String(input), method: init?.method ?? "GET", body: String(init?.body ?? "") });
    return new Response(JSON.stringify({ studentId: "student-001", classId: "class-2", previousClassId: "class-1", joinedAt: "2026-01-01T00:00:00+00:00" }), { status: 200 });
  });
  try {
    const result = await enrollClassroomStudent("token", "class-2", "student-001", "新学期分班");
    assert.equal(result.classId, "class-2");
    assert.equal(result.previousClassId, "class-1");
    assert.equal(result.joinedAt, "2026-01-01T00:00:00+00:00");
    assert.equal(calls[0].method, "POST");
    assert.match(calls[0].url, /\/classrooms\/class-2\/members$/);
    assert.match(calls[0].body, /"studentId":"student-001"/);
    assert.match(calls[0].body, /"reason":"新学期分班"/);
  } finally { restore(); }
});

test("enroll endpoint surfaces backend 404 detail instead of a swallowed generic message", async () => {
  const restore = stubFetch(async () => new Response(JSON.stringify({ detail: "student not found" }), { status: 404 }));
  try {
    await assert.rejects(() => enrollClassroomStudent("token", "class-2", "missing"), /student not found/);
  } finally { restore(); }
});

test("POST /classrooms/{id}/members/{sid}/withdraw ends the membership and reports membershipClosed", async () => {
  const calls: { url: string; method: string; body: string }[] = [];
  const restore = stubFetch(async (input, init) => {
    calls.push({ url: String(input), method: init?.method ?? "GET", body: String(init?.body ?? "") });
    return new Response(JSON.stringify({ studentId: "student-001", classId: "class-2", previousClassId: "class-2", withdrawnAt: "2026-01-01T00:00:00+00:00", reason: "转学", membershipClosed: true }), { status: 200 });
  });
  try {
    const result = await withdrawClassroomStudent("token", "class-2", "student-001", "转学");
    assert.equal(result.classId, "class-2");
    assert.equal(result.membershipClosed, true);
    assert.equal(result.withdrawnAt, "2026-01-01T00:00:00+00:00");
    assert.equal(calls[0].method, "POST");
    assert.match(calls[0].url, /\/classrooms\/class-2\/members\/student-001\/withdraw$/);
    assert.match(calls[0].body, /"reason":"转学"/);
  } finally { restore(); }
});

test("withdraw surfaces the backend 409 detail naming the student's real class", async () => {
  const restore = stubFetch(async () => new Response(JSON.stringify({ detail: "该学生当前不在 class-1（现在 class-9），不需要退班" }), { status: 409 }));
  try {
    await assert.rejects(() => withdrawClassroomStudent("token", "class-1", "student-001"), /现在 class-9/);
  } finally { restore(); }
});

test("GET /classrooms/{id}/staff returns the assignment list with role and validity", async () => {
  const calls: { url: string; method: string }[] = [];
  const restore = stubFetch(async (input, init) => {
    calls.push({ url: String(input), method: init?.method ?? "GET" });
    return new Response(JSON.stringify({ assignments: [{ teacherId: "teacher-001", role: "assistant", validFrom: "2026-01-01T00:00:00", validUntil: null }] }), { status: 200 });
  });
  try {
    const list = await listClassroomStaff("token", "class-2");
    assert.equal(list[0].teacherId, "teacher-001");
    assert.equal(list[0].role, "assistant");
    assert.equal(list[0].validUntil, null);
    assert.equal(calls[0].method, "GET");
    assert.match(calls[0].url, /\/classrooms\/class-2\/staff$/);
  } finally { restore(); }
});

test("PUT /classrooms/{id}/staff sends the full assignment list with role and period fields", async () => {
  const calls: { url: string; method: string }[] = [];
  let captured = "";
  const restore = stubFetch(async (input, init) => {
    calls.push({ url: String(input), method: init?.method ?? "GET" });
    captured = String(init?.body ?? "");
    return new Response(JSON.stringify({ classId: "class-2", assignments: [] }), { status: 200 });
  });
  try {
    await updateClassroomStaff("token", "class-2", [{ teacherId: "teacher-001", role: "substitute", validFrom: "2026-01-01T09:00", validUntil: "2026-07-01T09:00" }]);
    assert.equal(calls[0].method, "PUT");
    assert.match(calls[0].url, /\/classrooms\/class-2\/staff$/);
    assert.match(captured, /"assignments"/);
    assert.match(captured, /"role":"substitute"/);
    assert.match(captured, /"validFrom":"2026-01-01T09:00"/);
    assert.match(captured, /"validUntil":"2026-07-01T09:00"/);
  } finally { restore(); }
});

test("PUT /classrooms/{id}/staff surfaces the backend 422 invalid teacher assignment detail", async () => {
  const restore = stubFetch(async () => new Response(JSON.stringify({ detail: "invalid teacher assignment" }), { status: 422 }));
  try {
    await assert.rejects(() => updateClassroomStaff("token", "class-2", [{ teacherId: "teacher-001", role: "lead", validFrom: "2026-07-01T09:00", validUntil: "2026-01-01T09:00" }]), /invalid teacher assignment/);
  } finally { restore(); }
});

test("GET /classrooms/students/{id}/memberships maps history with joinedAt/leftAt/reason", async () => {
  const calls: { url: string; method: string }[] = [];
  const restore = stubFetch(async (input, init) => {
    calls.push({ url: String(input), method: init?.method ?? "GET" });
    return new Response(JSON.stringify({ memberships: [{ classId: "class-1", active: false, joinedAt: "2025-09-01T00:00:00", leftAt: "2026-01-01T00:00:00", reason: "转班" }] }), { status: 200 });
  });
  try {
    const list = await listStudentMemberships("token", "student-001");
    assert.equal(list[0].classId, "class-1");
    assert.equal(list[0].active, false);
    assert.equal(list[0].leftAt, "2026-01-01T00:00:00");
    assert.equal(list[0].reason, "转班");
    assert.equal(calls[0].method, "GET");
    assert.match(calls[0].url, /\/classrooms\/students\/student-001\/memberships$/);
  } finally { restore(); }
});

test("classrooms page exposes the members & teaching operations entry per classroom", async () => {
  const page = await readFile(new URL("../app/admin/classrooms/page.tsx", import.meta.url), "utf8");
  assert.match(page, /成员与任教/);
  assert.match(page, /setMembersClassId\(row\.classId\)/);
  assert.match(page, /<ClassroomMembersPanel classId=\{membersClassId\}/);
  assert.match(page, /ClassroomMembersPanel/);
});

test("members panel covers enrollment, staff roles/validity and student membership history", async () => {
  const panel = await readFile(new URL("../app/admin/classrooms/members-panel.tsx", import.meta.url), "utf8");
  // 入班 / 转班：明确展示 previousClassId 与转班提示
  assert.match(panel, /enrollClassroomStudent/);
  assert.match(panel, /previousClassId/);
  assert.match(panel, /这是转班/);
  assert.match(panel, /入班 \/ 转班/);
  // 任教关系：三种角色、有效期前端校验、后端 422 展示
  assert.match(panel, /listClassroomStaff/);
  assert.match(panel, /updateClassroomStaff/);
  assert.match(panel, /lead: "主讲"/);
  assert.match(panel, /assistant: "助教"/);
  assert.match(panel, /substitute: "代课"/);
  assert.match(panel, /validUntil/);
  assert.match(panel, /invalidAssignmentPeriod/);
  assert.match(panel, /失效时间必须晚于生效时间/);
  assert.match(panel, /保存任教关系失败/);
  assert.match(panel, /role=\{feedbackKind\}/);
  // 学生成员历史：时间范围与原因
  assert.match(panel, /listStudentMemberships/);
  assert.match(panel, /学生班级成员历史/);
  assert.match(panel, /item\.leftAt/);
  assert.match(panel, /item\.reason/);
  // 退班：独立入口 + 二次确认 + 存量学生的 membershipClosed=false 说法
  assert.match(panel, /withdrawClassroomStudent/);
  assert.match(panel, /退班/);
  assert.match(panel, /membershipClosed/);
  assert.match(panel, /confirm\.node/);
});

test("members panel guards privileged writes and submits the full assignment list", async () => {
  const panel = await readFile(new URL("../app/admin/classrooms/members-panel.tsx", import.meta.url), "utf8");
  // PUT /staff 是全量替换：保存时提交整份 assignments，新增/删除都先在内存里合并
  assert.match(panel, /updateClassroomStaff\(session\.accessToken, classId, assignments\)/);
  assert.match(panel, /setAssignments\(\(items\) => items\.filter/);
  assert.match(panel, /setAssignments\(\(items\) => editingIndex === null/);
  // 后端不允许空数组（422），前端必须先拦截并给明确提示
  assert.match(panel, /if \(!assignments\.length\) return notify/);
  assert.match(panel, /至少需要保留一条任教关系/);
  // 写操作需要 organization_admin / platform_admin：给明确角色提示
  assert.match(panel, /session\.role !== "platform_admin" && session\.role !== "organization_admin"/);
  assert.match(panel, /入班 \/ 转班仅机构管理员或平台管理员可以操作/);
  assert.match(panel, /任教关系仅机构管理员或平台管理员可以保存/);
});
