import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

/**
 * 配置类页面最容易出的错不是样式，是「没读到就把默认值写回去」。
 *
 * 弱网或者接口一时 502 时，表单如果拿硬编码默认值起手，管理员看到的是
 * 平台名「星芽 AI 创作岛」、额度 10000、审核开着黑名单空——看着像正常，
 * 一点保存就把线上真实配置覆盖掉，而且没有任何报错。
 *
 * 这一组断言锁住同一种写法：加载完成前状态是 null，表单不渲染，保存路径拿不到数据。
 */
const SETTINGS_PAGE = "../app/admin/settings/page.tsx";
const MODERATION_PAGE = "../app/admin/moderation/page.tsx";
const SHOWCASE_PAGE = "../app/admin/showcase/page.tsx";
const QUOTAS_PANEL = "../app/admin/components/panels/quotas-panel.tsx";
const ASSETS_PANEL = "../app/admin/components/panels/assets-panel.tsx";
const TRASH_PANEL = "../app/admin/components/panels/work-trash-panel.tsx";
const API_CLIENT = "../src/api-client.ts";
const AUDIT_PANEL = "../app/admin/components/panels/audit-panel.tsx";
const USERS_PAGE = "../app/admin/users/page.tsx";

test("settings form cannot be saved before the real config is loaded", async () => {
  const source = await readFile(new URL(SETTINGS_PAGE, import.meta.url), "utf8");
  assert.match(source, /useState<OrganizationSettings \| null>\(null\)/);
  assert.doesNotMatch(source, /useState<OrganizationSettings>\(defaults\)/);
  assert.match(source, /if \(!settings\) return setStatus\("配置还没读出来/);
  // 没读到数据时只给「重新读取」，不给可编辑表单。
  assert.match(source, /重新读取/);
});

test("moderation policy is not writable until it is loaded, and an empty blacklist is refused", async () => {
  const source = await readFile(new URL(MODERATION_PAGE, import.meta.url), "utf8");
  assert.match(source, /useState<\{ enabled: boolean; terms: string \} \| null>\(null\)/);
  assert.doesNotMatch(source, /useState\(true\)/);
  assert.match(source, /if \(!policy\) return setStatus\("策略还没读出来/);
  // 「审核开着 + 黑名单空」等于不拦任何内容，必须拦下来。
  assert.match(source, /blocking/);
  assert.match(source, /审核已启用但黑名单是空的/);
  // 检测失败不能显示成「已拦截」。
  assert.match(source, /测试失败|检测失败/);
});

test("quota drafts start empty so a failed load cannot write the demo numbers back", async () => {
  const source = await readFile(new URL(QUOTAS_PANEL, import.meta.url), "utf8");
  assert.match(source, /useState<Record<string, string>>\(\{\}\)/);
  assert.doesNotMatch(source, /text: "10000"/);
  assert.match(source, /还没读到当前额度，先点「刷新额度」再改/);
  assert.match(source, /刷新额度/);
});

test("showcase rules are read-only until loaded", async () => {
  const source = await readFile(new URL(SHOWCASE_PAGE, import.meta.url), "utf8");
  assert.match(source, /useState<OrganizationSettings \| null>\(null\)/);
  assert.match(source, /if \(!session \|\| !settings\) return;/);
  assert.match(source, /还没读到当前规则，暂不可编辑/);
});

test("content check does not turn transport or auth failures into a block decision", async () => {
  const source = await readFile(new URL(API_CLIENT, import.meta.url), "utf8");
  // 401 单独给「登录状态已失效」，其余非 2xx 抛错由页面显示「检测失败」。
  assert.match(source, /登录状态已失效，请重新登录后再检测/);
  assert.match(source, /检测参数不合规/);
  assert.doesNotMatch(source, /if \(!response\.ok\) return \{ decision: "blocked", mode \}/);
});

test("upload sends the work into review so the default path lands in the library", async () => {
  const source = await readFile(new URL(ASSETS_PANEL, import.meta.url), "utf8");
  // 第六个参数是 submitForReview：上传即送审，作品才会出现在 /works/review 列表里。
  assert.match(source, /uploadExternalWork\(session\.accessToken, file, uploadTitle, targetStudentId, publishExample && !targetStudentId, true\)/);
  const client = await readFile(new URL(API_CLIENT, import.meta.url), "utf8");
  assert.match(client, /submitForReview = true/);
  assert.match(client, /body\.append\("submitForReview", String\(submitForReview\)\)/);
});

test("rejected works can be sent back to review instead of being re-uploaded", async () => {
  const source = await readFile(new URL(SHOWCASE_PAGE, import.meta.url), "utf8");
  assert.match(source, /resubmitWork/);
  assert.match(source, /重新送审/);
  // 只有 approved 才显示「下架」，pending 才显示「发布」，rejected 走重新送审。
  assert.match(source, /work\.reviewState === "rejected"/);
});

test("long lists page forward instead of silently stopping at the first batch", async () => {
  const audit = await readFile(new URL(AUDIT_PANEL, import.meta.url), "utf8");
  assert.match(audit, /const AUDIT_PAGE = 100/);
  assert.match(audit, /hasMore/);
  assert.match(audit, /加载更多/);
  assert.match(audit, /导出全部 CSV/);

  const users = await readFile(new URL(USERS_PAGE, import.meta.url), "utf8");
  assert.match(users, /const STUDENT_PAGE = 200/);
  assert.match(users, /loadMoreStudents/);
  assert.match(users, /学生账号按批复读取/);

  const quotas = await readFile(new URL(QUOTAS_PANEL, import.meta.url), "utf8");
  assert.match(quotas, /hasMoreEntries/);
  assert.match(quotas, /加载更多流水/);
  // 偏移量走 ref：塞进 useCallback 依赖会让翻页自我重置。
  assert.match(quotas, /entriesCountRef/);

  const client = await readFile(new URL(API_CLIENT, import.meta.url), "utf8");
  assert.match(client, /filters: \{ offset\?: number; limit\?: number; actorId\?/);
  assert.match(client, /limit: String\(filters\.limit \?\? 100\)/);
});

/**
 * 审计里「小而真」的四条：退出不吊销会话、删除配置无确认、
 * 发布顺手打上精选、排课保存只有一个时段。每条都能让管理员丢掉实际数据。
 */
const CLASSROOMS_PAGE = "../app/admin/classrooms/page.tsx";
const PROVIDERS_PAGE = "../app/admin/providers/page.tsx";
const SHELL = "../app/admin/components/admin-shell.tsx";

test("logging out revokes the server session before clearing local state", async () => {
  const client = await readFile(new URL(API_CLIENT, import.meta.url), "utf8");
  assert.match(client, /export async function signOut/);
  assert.match(client, /apiUrl\("\/auth\/logout"\)/);
  // 吊销失败也必须清本地，否则用户卡在登不出的页面。
  assert.match(client, /catch \{\n      \/\/ 网络失败不拦退出/);

  const shell = await readFile(new URL(SHELL, import.meta.url), "utf8");
  assert.match(shell, /signOut\(currentSession\(\)\?\.accessToken\)/);
  assert.doesNotMatch(shell, /const logout = useCallback\(\(\) => \{\n    clearSession\(\);/);
});

test("deleting a model configuration asks for confirmation first", async () => {
  const source = await readFile(new URL(PROVIDERS_PAGE, import.meta.url), "utf8");
  assert.match(source, /useConfirm/);
  assert.match(source, /confirm\.ask\(\{/);
  assert.match(source, /删除配置/);
  // 确认框节点必须挂到页面上，否则 ask 完什么都不显示。
  assert.match(source, /\{confirm\.node\}/);
});

test("publishing a work no longer forces the featured flag", async () => {
  const source = await readFile(new URL(SHOWCASE_PAGE, import.meta.url), "utf8");
  assert.match(source, /review\(work\.assetId, "approved", work\.featured\)/);
  assert.match(source, /发布并精选/);
});

test("classroom schedule keeps every window and the holiday list", async () => {
  const source = await readFile(new URL(CLASSROOMS_PAGE, import.meta.url), "utf8");
  // 保存时必须写回 windows 全量，不能再写死单元素数组。
  assert.match(source, /dailyWindows: windows/);
  assert.match(source, /holidayExceptions: holidayList/);
  assert.match(source, /添加时段/);
  assert.doesNotMatch(source, /dailyWindows: \[\{ start: startTime, end: endTime \}\]/);
  // 后端 holidayExceptions 是 set[date]，格式先本地拦。
  assert.match(source, /节假日要写成/);
});

test("tab query hook does not depend on a fresh array identity", async () => {
  const source = await readFile(new URL("../app/admin/components/use-query-tab.ts", import.meta.url), "utf8");
  // 依赖里放 `allowed`（调用方传的是数组字面量）会让 effect 每次渲染都跑，
  // 把页面里程序设置的 tab 立刻顶回兜底值——课程页空库自动跳转就是这么被吃掉的。
  assert.match(source, /const allowedKey = allowed\.join\(","\)/);
  assert.match(source, /\[allowedKey, fallback, requested\]/);
  assert.doesNotMatch(source, /\[allowed, apply, fallback, requested\]/);
});

/**
 * 审核入口藏在页面里，侧栏不给数字的话，待审作品和待审课程会一直攒着。
 * 同时锁住「回收站与调用日志不再硬截断」这两处上一轮遗留的同类问题。
 */
test("sidebar badges surface pending reviews and refresh on their own", async () => {
  const shell = await readFile(new URL(SHELL, import.meta.url), "utf8");
  assert.match(shell, /listReviewWorks/);
  assert.match(shell, /listCourseReviewQueue/);
  // 口径必须是「待处理」，不能把已发布的也算进去。
  assert.match(shell, /reviewState === "pending"/);
  assert.match(shell, /admin-nav-badge/);
  // 收起态只剩图标，用小圆点兜住。
  assert.match(shell, /admin-nav-dot/);
  // 审核完停在原页不动时，角标要能自己降下来。
  assert.match(shell, /60_000/);
});

test("trash and model call logs page forward instead of stopping at one batch", async () => {
  const client = await readFile(new URL(API_CLIENT, import.meta.url), "utf8");
  assert.match(client, /listTrashedWorks\(accessToken: string, filters: \{ offset\?: number; limit\?: number \}/);
  assert.match(client, /limit: String\(filters.limit \?\? 200\)/);
  assert.match(client, /filters: \{ offset\?: number; limit\?: number; providerId\?/);

  // 回收站从「批量导入」搬到了独立面板，入口挂在作品库的第三个 tab。
  const trash = await readFile(new URL(TRASH_PANEL, import.meta.url), "utf8");
  assert.match(trash, /const TRASH_PAGE = 200/);
  assert.match(trash, /加载更多已删除作品/);
  // 旧文案把 200 说成「一次最多显示」，现在能翻了。
  assert.doesNotMatch(trash, /回收站一次最多显示 200 件/);

  const showcase = await readFile(new URL(SHOWCASE_PAGE, import.meta.url), "utf8");
  assert.match(showcase, /WorkTrashPanel/);
  assert.match(showcase, /value: "trash", label: "回收站"/);

  const providers = await readFile(new URL(PROVIDERS_PAGE, import.meta.url), "utf8");
  assert.match(providers, /const CALL_PAGE = 100/);
  assert.match(providers, /加载更早的调用/);
  // 追加时按关键字段去重，否则新记录写入会让 offset 漂移出重复行。
  assert.match(providers, /function callKey/);
});
