export type PlatformRole = "platform_admin" | "organization_admin" | "teacher" | "student";

/** 作品分类词表（与后端 catalog.py 的 WORK_SUBJECTS / WORK_PURPOSES 一一对应）。 */
export const WORK_SUBJECTS = ["语文", "数学", "英语", "科学", "综合"] as const;
export const WORK_PURPOSES = ["游戏互动", "知识学习", "绘本漫画", "科普探究", "故事剧场", "自由创作"] as const;
export type WorkSubject = typeof WORK_SUBJECTS[number];
export type WorkPurpose = typeof WORK_PURPOSES[number];

export interface PlatformSession {
  userId: string;
  organizationId: string;
  role: PlatformRole;
  accessToken: string;
  expiresAt: string;
}

export interface LoginResponse extends PlatformSession {}
export interface TextGeneration { content: string; providerId: string; modelId: string; capability?: string; }
export interface StudentAgentProfile { agentId: string; name: string; description: string; category: string; instructions: string; providerId: string; }
export type StudentAgentDraft = Omit<StudentAgentProfile, "agentId">;
export interface MediaJob { jobId: string; state: string; statusUrl: string; }
export interface MediaJobStatus { jobId: string; kind: string; state: string; providerId: string | null; assetId: string | null; error: string | null; attempts: number; progress: number; lyrics?: string; durationSeconds?: number | null; }
export interface MediaOperation { jobId: string; kind: string; ownerUserId: string; state: string; providerId: string | null; progress: number; assetId: string | null; error: string | null; attempts: number; }
export interface HtmlGeneration { projectId: string; assetId?: string | null; currentVersion: { versionId: string; title: string; html: string; teachingSteps: string[]; }; }
export interface InspirationCase { caseId: string; title: string; gradeRange: number[]; interests: string[]; difficulty: string; durationMinutes: number; prompt: string; capability: "text" | "html" | "image" | "music" | "video"; favorite: boolean; attachmentId: string; attachmentFilename: string; organizationIds?: string[]; }
export interface ProviderSummary { provider_id: string; capability: string; region: string; priority: number; enabled: boolean; api_key: string; provider_kind: string; model_id: string; base_url: string; model_catalog: string[]; }
export interface CourseMaterial { materialId: string; courseId?: string; lessonId?: string | null; filename: string; contentType: string; size: number; }
export interface ManagedCourse { courseId: string; title: string; summary: string; blocks: { kind: string; content: string; authoredBy: string }[]; teacherScript: string; promptExamples: string[]; studentFlow: string[]; lessons?: CourseLesson[]; published: boolean; reviewStatus?: string; reviewNote?: string; archived?: boolean; archivedAt?: string; }

const sessionStorageKey = "ai-workbench-session";

export function apiUrl(path: string, baseUrl = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000"): string {
  return `${baseUrl.replace(/\/$/, "")}/${path.replace(/^\//, "")}`;
}

export async function checkPlatformHealth(): Promise<boolean> {
  try {
    const response = await fetch(apiUrl("/health/ready"), { cache: "no-store" });
    return response.ok;
  } catch {
    return false;
  }
}

export function resolveWorkMediaUrl(url: string): string {
  return url.startsWith("/works/") ? apiUrl(url) : url;
}

export function protectedMediaPath(url: string, baseUrl = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000"): string | null {
  try {
    // NEXT_PUBLIC_API_BASE_URL is commonly a same-origin prefix such as "/api".
    // A bare new URL("/api/") throws, which used to make every generated asset
    // look like a public URL and silently skip the Authorization header.
    const origin = typeof window === "undefined" ? "http://localhost" : window.location.origin;
    const base = new URL(apiUrl("/", baseUrl), origin);
    if (url.startsWith("//")) return null;
    const prefix = base.pathname.replace(/\/$/, "");
    const relative = url.startsWith("/");
    const candidate = new URL(
      relative ? (prefix && url.startsWith(prefix + "/") ? url : apiUrl(url, baseUrl)) : url,
      origin,
    );
    if (candidate.username || candidate.password) return null;
    if (!relative) {
      const loopback = new Set(["localhost", "127.0.0.1", "[::1]"]);
      const localAlias = loopback.has(base.hostname) && loopback.has(candidate.hostname) && base.protocol === candidate.protocol && base.port === candidate.port;
      if (candidate.origin !== base.origin && !localAlias) return null;
    }
    if (!candidate.pathname.startsWith(prefix + "/")) return null;
    const path = candidate.pathname.slice(prefix.length);
    return /^\/works\/[^/]+\/media\/(cover|preview)$/.test(path) || /^\/generated-assets\/.+/.test(path) ? path : null;
  } catch { return null; }
}

export async function fetchWorkMedia(url: string, accessToken: string): Promise<Response> {
  const path = protectedMediaPath(url);
  return fetch(path ? apiUrl(path) : url, path ? { headers: { Authorization: `Bearer ${accessToken}` }, cache: "no-store", redirect: "error" } : {});
}

export function sessionFromLoginResponse(response: LoginResponse): PlatformSession {
  return { userId: response.userId, organizationId: response.organizationId, role: response.role, accessToken: response.accessToken, expiresAt: response.expiresAt };
}

export function textGenerationFromResponse(response: TextGeneration): TextGeneration {
  return { content: response.content, providerId: response.providerId, modelId: response.modelId };
}

export async function login(username: string, password: string): Promise<PlatformSession> {
  const response = await fetch(apiUrl("/auth/login"), { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username, password }) });
  if (!response.ok) throw new Error(response.status === 401 ? "账号或密码不正确，请向老师确认。" : "暂时无法登录，请稍后再试。");
  return sessionFromLoginResponse(await response.json() as LoginResponse);
}

export async function adminLogin(username: string, password: string): Promise<PlatformSession> {
  const response = await fetch(apiUrl("/auth/admin/login"), { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username, password }) });
  if (!response.ok) throw new Error(response.status === 401 ? "管理员账号或密码不正确。" : "暂时无法登录后台，请稍后再试。");
  return sessionFromLoginResponse(await response.json() as LoginResponse);
}

/** 本人改密。成功后服务端会吊销该账号全部会话，调用方必须清掉本地登录态。 */
export async function changePassword(accessToken: string, currentPassword: string, newPassword: string): Promise<void> {
  const response = await fetch(apiUrl("/auth/password"), {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${accessToken}` },
    body: JSON.stringify({ currentPassword, newPassword }),
  });
  if (!response.ok) {
    // 400 是我们自己写的中文原因（当前密码不对 / 新旧相同）；422 来自字段长度校验，detail 是 pydantic 数组，
    // 拿不出人话，直接给长度范围。其它一律给人话，别把 "Not Found" 抛给用户。
    if (response.status === 401) throw new Error("登录状态已失效，请重新登录后再改密码。");
    if (response.status === 422) throw new Error("新密码不符合要求：至少 8 位，最多 256 位。");
    const payload = response.status === 400 ? await response.json().catch(() => null) as { detail?: string } | null : null;
    throw new Error(payload?.detail ?? "修改密码失败，请稍后再试。");
  }
}

export interface CurrentUser { userId: string; username: string | null; organizationId: string; role: PlatformRole; classId: string | null; displayName?: string; avatar?: string; }

/** 内置头像图案。后端只认这几个 key，前端按 key 画 SVG，不上传图片。 */
export const AVATAR_KEYS = ["sprout", "star", "cloud", "wave", "flame", "leaf", "moon", "mountain"] as const;
export type AvatarKey = (typeof AVATAR_KEYS)[number];

/** 本人改昵称与头像。不吊销会话：改个名字不该把人踢下线。 */
export async function updateProfile(accessToken: string, displayName: string, avatar: string): Promise<{ username: string | null; displayName: string; avatar: string }> {
  const response = await fetch(apiUrl("/auth/profile"), {
    method: "PATCH",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${accessToken}` },
    body: JSON.stringify({ displayName, avatar }),
  });
  if (!response.ok) {
    if (response.status === 401) throw new Error("登录状态已失效，请重新登录后再改资料。");
    if (response.status === 422) throw new Error("头像只能从内置图案里选，昵称最多 24 个字。");
    throw new Error("保存资料失败，请稍后再试。");
  }
  return await response.json() as { username: string | null; displayName: string; avatar: string };
}

export async function currentUser(accessToken: string): Promise<CurrentUser> {
  const response = await fetch(apiUrl("/auth/me"), { headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error("登录状态已失效");
  return await response.json() as CurrentUser;
}

export async function bootstrapAdmin(username: string, password: string, organizationId: string): Promise<PlatformSession> {
  const response = await fetch(apiUrl("/auth/bootstrap-admin"), { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username, password, organizationId }) });
  if (!response.ok) throw new Error(response.status === 409 ? "管理员账号已经初始化，请直接登录。" : "初始化失败，请检查账号、密码和机构编号。");
  return sessionFromLoginResponse(await response.json() as LoginResponse);
}

export class ApiStatusError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiStatusError";
    this.status = status;
  }
}

// 401 代表"登录状态已失效"，与"大厅被管理员关闭""服务连不上"是两回事，
// 调用方必须分开处理，否则旧令牌会把用户永久锁在维护页里。
// 只认 401：403 是"这个角色没权限做这件事"，把人踢下线反而是错的。
export function isSessionExpiredError(error: unknown): boolean {
  return error instanceof ApiStatusError && error.status === 401;
}

export function saveSession(session: PlatformSession): void {
  window.localStorage.setItem(sessionStorageKey, JSON.stringify(session));
  window.sessionStorage.removeItem(sessionStorageKey);
}

export function currentSession(): PlatformSession | null {
  if (typeof window === "undefined") return null;
  const stored = window.localStorage.getItem(sessionStorageKey) ?? window.sessionStorage.getItem(sessionStorageKey);
  if (!stored) return null;
  try {
    const session = JSON.parse(stored) as PlatformSession;
    if (!session.accessToken || !session.expiresAt || new Date(session.expiresAt).getTime() <= Date.now()) {
      clearSession();
      return null;
    }
    window.localStorage.setItem(sessionStorageKey, JSON.stringify(session));
    window.sessionStorage.removeItem(sessionStorageKey);
    return session;
  } catch {
    clearSession();
    return null;
  }
}

export function clearSession(): void {
  if (typeof window !== "undefined") {
    window.localStorage.removeItem(sessionStorageKey);
    window.sessionStorage.removeItem(sessionStorageKey);
  }
}

/**
 * 退出登录：先在服务端吊销这个 access token，再清本地态。
 *
 * 只清本地等于「前端假装退了」——令牌在有效期内仍然可用，
 * 拿到过它的人（共享电脑、浏览器历史里的 fetch）还能继续调接口。
 * 吊销失败不阻塞退出，本地态照清，否则用户会卡在登不出的页面。
 */
export async function signOut(accessToken: string | null | undefined): Promise<void> {
  if (accessToken) {
    try {
      await fetch(apiUrl("/auth/logout"), { method: "POST", headers: { Authorization: `Bearer ${accessToken}` } });
    } catch {
      // 网络失败不拦退出：本地已经清掉，服务端令牌到期自然失效。
    }
  }
  clearSession();
}

async function platformRequest<T>(path: string, accessToken: string, body: object, method = "POST", extraHeaders: Record<string, string> = {}): Promise<T> {
  const response = await fetch(apiUrl(path), { method, headers: { "Content-Type": "application/json", Authorization: `Bearer ${accessToken}`, ...extraHeaders }, body: JSON.stringify(body) });
  if (!response.ok) {
    const payload = await response.json().catch(() => null) as { detail?: string } | null;
    const detail = payload?.detail;
    if (detail === "no text model is configured") throw new Error("老师还没有开启文字模型，请稍后再试。");
    // Chinese detail messages are student-facing explanations from the API
    // (for example "AI 音乐暂未开放…"). English ones are internal errors and
    // must stay behind a generic message.
    if (detail && /[\u4e00-\u9fff]/.test(detail)) throw new Error(detail);
    throw new Error("创作服务暂时不可用，请稍后再试。");
  }
  return await response.json() as T;
}

export interface SelectableTextModel { providerId: string; modelId: string; name: string; providerKind: string; }
export async function listSelectableTextModels(accessToken: string): Promise<SelectableTextModel[]> {
  const response = await fetch(apiUrl("/models/text/available"), { headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error("暂时无法读取可用模型");
  return (await response.json() as { models: SelectableTextModel[] }).models;
}
export async function generateText(accessToken: string, prompt: string, providerId?: string): Promise<TextGeneration> {
  return textGenerationFromResponse(await platformRequest<TextGeneration>("/models/text/generate", accessToken, { prompt, ...(providerId ? { providerId } : {}) }));
}
export async function listStudentAgents(accessToken: string): Promise<StudentAgentProfile[]> {
  const response = await fetch(apiUrl("/agents/mine"), { headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error("无法读取我的智能体");
  return (await response.json() as { agents: StudentAgentProfile[] }).agents;
}
export async function saveStudentAgent(accessToken: string, draft: StudentAgentDraft, agentId?: string): Promise<StudentAgentProfile> {
  return await platformRequest<StudentAgentProfile>(agentId ? `/agents/mine/${encodeURIComponent(agentId)}` : "/agents/mine", accessToken, draft, agentId ? "PUT" : "POST");
}
export async function deleteStudentAgent(accessToken: string, agentId: string): Promise<void> {
  const response = await fetch(apiUrl(`/agents/mine/${encodeURIComponent(agentId)}`), { method: "DELETE", headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error("删除智能体失败");
}
export interface PromptPolishPolicy { capability: "text" | "html" | "image" | "music" | "video"; name: string; instruction: string; enabled: boolean; }
export async function polishPrompt(accessToken: string, capability: PromptPolishPolicy["capability"], content: string): Promise<TextGeneration> { return textGenerationFromResponse(await platformRequest<TextGeneration>("/prompt-polish", accessToken, { capability, content })); }
export async function listPromptPolishPolicies(accessToken: string): Promise<PromptPolishPolicy[]> { const response = await fetch(apiUrl("/prompt-polish/policies"), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取润色策略"); return (await response.json() as { policies: PromptPolishPolicy[] }).policies; }
export async function savePromptPolishPolicy(accessToken: string, capability: PromptPolishPolicy["capability"], policy: Pick<PromptPolishPolicy, "instruction" | "enabled">): Promise<PromptPolishPolicy> { const response = await fetch(apiUrl(`/prompt-polish/policies/${capability}`), { method: "PUT", headers: { "Content-Type": "application/json", Authorization: `Bearer ${accessToken}` }, body: JSON.stringify(policy) }); if (!response.ok) throw new Error("保存润色策略失败"); return await response.json() as PromptPolishPolicy; }
export async function resetPromptPolishPolicy(accessToken: string, capability: PromptPolishPolicy["capability"]): Promise<PromptPolishPolicy> { const response = await fetch(apiUrl(`/prompt-polish/policies/${capability}/reset`), { method: "POST", headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("恢复默认润色策略失败"); return await response.json() as PromptPolishPolicy; }

/** 一次提交用的幂等键：浏览器重放、代理重试、用户连点都靠它去重。 */
function idempotencyKey(): string {
  const cryptoApi = typeof crypto === "undefined" ? undefined : crypto;
  if (cryptoApi && typeof cryptoApi.randomUUID === "function") return cryptoApi.randomUUID();
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

export async function createMediaJob(accessToken: string, kind: "image" | "music" | "video", prompt: string, referenceImageUrl?: string, options: { title?: string; lyrics?: string; aspectRatio?: string } = {}): Promise<MediaJob> {
  // 带上 Idempotency-Key：同一个 POST 被打两遍时，服务端按键回放原任务，不会
  // 新造一条、也不会再预留一次积分。按钮的 pending 只挡得住连点，挡不住网络层
  // 重放（浏览器重试、代理超时重发）。
  // 注意：这里每次调用生成一个新键 —— 将来若要做「前端自动重试」，重试必须复用
  // 同一个键，否则每次重试都是新任务，幂等白做。
  return await platformRequest<MediaJob>("/media/jobs", accessToken, { kind, prompt, ...options, ...(referenceImageUrl ? { referenceImageUrl } : {}) }, "POST", { "Idempotency-Key": idempotencyKey() });
}
export async function createMediaBatch(accessToken: string, prompt: string, referenceImageUrl?: string, options: { title?: string; aspectRatio?: string; count?: number } = {}): Promise<{ batchId: string; jobs: MediaJob[] }> {
  return await platformRequest<{ batchId: string; jobs: MediaJob[] }>("/media/jobs/batch", accessToken, { kind: "image", prompt, ...options, count: options.count ?? 4, ...(referenceImageUrl ? { referenceImageUrl } : {}) });
}
export async function uploadReferenceImage(accessToken: string, file: File): Promise<string> {
  const body = new FormData();
  body.append("file", file);
  const response = await fetch(apiUrl("/media/jobs/reference-images"), { method: "POST", headers: { Authorization: `Bearer ${accessToken}` }, body });
  if (!response.ok) throw new Error("参考图需为 5MB 以内的 PNG、JPG 或 WEBP 文件。");
  return (await response.json() as { referenceImageUrl: string }).referenceImageUrl;
}

export async function getMediaJob(accessToken: string, jobId: string): Promise<MediaJobStatus> {
  const response = await fetch(apiUrl(`/media/jobs/${encodeURIComponent(jobId)}`), { headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error("无法读取创作任务状态");
  return await response.json() as MediaJobStatus;
}
export async function listMediaOperations(accessToken: string, filters: { state?: string; kind?: string } = {}): Promise<MediaOperation[]> { const query = new URLSearchParams({ ...(filters.state ? { state: filters.state } : {}), ...(filters.kind ? { kind: filters.kind } : {}) }); const response = await fetch(apiUrl(`/media/jobs/operations?${query.toString()}`), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取生成任务"); return (await response.json() as { jobs: MediaOperation[] }).jobs; }
export async function retryMediaOperation(accessToken: string, jobId: string): Promise<void> { const response = await fetch(apiUrl(`/media/jobs/${encodeURIComponent(jobId)}/operations/retry`), { method: "POST", headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) { const payload = await response.json().catch(() => null) as { detail?: string } | null; throw new Error(payload?.detail ?? "任务重试失败"); } }

export async function generateHtml(accessToken: string, projectId: string, prompt: string): Promise<HtmlGeneration> {
  return await platformRequest<HtmlGeneration>(`/projects/${encodeURIComponent(projectId)}/html/generate`, accessToken, { prompt });
}

export async function getHtmlProject(accessToken: string, projectId: string): Promise<HtmlGeneration | null> {
  const response = await fetch(apiUrl(`/projects/${encodeURIComponent(projectId)}/html`), { headers: { Authorization: `Bearer ${accessToken}` } });
  if (response.status === 404) return null;
  if (!response.ok) throw new Error("暂时无法读取上次创作的网页。");
  return await response.json() as HtmlGeneration;
}

export async function listInspirationCases(accessToken: string, grade = 4, interests: string[] = []): Promise<InspirationCase[]> {
  const query = new URLSearchParams({ grade: String(grade), ...(interests.length ? { interests: interests.join(",") } : {}) });
  const response = await fetch(apiUrl(`/inspiration?${query.toString()}`), { headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error("无法读取灵感案例");
  return (await response.json() as { cases: InspirationCase[] }).cases;
}

export async function favoriteInspirationCase(accessToken: string, caseId: string, enabled: boolean): Promise<void> {
  await platformRequest(`/inspiration/${encodeURIComponent(caseId)}/favorite`, accessToken, { enabled });
}
export async function importInspirationCase(accessToken: string, input: { title: string; prompt: string; capability: InspirationCase["capability"]; gradeMin: number; gradeMax: number; difficulty: string; durationMinutes: number; interests: string; file?: File }): Promise<InspirationCase> {
  const body = new FormData();
  Object.entries(input).forEach(([key, value]) => { if (key !== "file" && value !== undefined) body.append(key.replace(/[A-Z]/g, (match) => `_${match.toLowerCase()}`), String(value)); });
  if (input.file) body.append("file", input.file);
  const response = await fetch(apiUrl("/inspiration/import"), { method: "POST", headers: { Authorization: `Bearer ${accessToken}` }, body });
  if (!response.ok) throw new Error("灵感素材上传失败");
  return await response.json() as InspirationCase;
}
export function inspirationAttachmentUrl(caseId: string): string { return apiUrl(`/inspiration/${encodeURIComponent(caseId)}/attachment`); }

/** 后台管理视角的灵感卡清单（含平台通用卡与种子卡）。 */
export async function listManageableInspirationCases(accessToken: string): Promise<InspirationCase[]> {
  const response = await fetch(apiUrl("/inspiration/manage"), { headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error("无法读取灵感卡列表");
  return (await response.json() as { cases: InspirationCase[] }).cases;
}
export interface InspirationCaseInput { title: string; prompt: string; capability: InspirationCase["capability"]; gradeMin: number; gradeMax: number; difficulty: string; durationMinutes: number; interests: string[]; organizationIds?: string[]; }
export async function updateInspirationCase(accessToken: string, caseId: string, input: InspirationCaseInput): Promise<InspirationCase> {
  return await platformRequest<InspirationCase>(`/inspiration/${encodeURIComponent(caseId)}`, accessToken, input, "PUT");
}
export async function deleteInspirationCase(accessToken: string, caseId: string): Promise<void> {
  const response = await fetch(apiUrl(`/inspiration/${encodeURIComponent(caseId)}`), { method: "DELETE", headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error("删除灵感卡失败");
}

export async function listProviders(accessToken: string): Promise<ProviderSummary[]> {
  const response = await fetch(apiUrl("/models/providers"), { headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error("无法读取模型配置");
  return (await response.json() as { providers: ProviderSummary[] }).providers;
}

export async function registerProvider(accessToken: string, provider: { providerId: string; capability: string; region: string; apiKey?: string; providerKind?: string; modelId?: string; baseUrl?: string; priority?: number; enabled?: boolean; modelCatalog?: string[] }): Promise<{ providerId: string; status: string }> {
  return await platformRequest<{ providerId: string; status: string }>("/models/providers", accessToken, provider);
}

export async function deleteProvider(accessToken: string, providerId: string): Promise<{ providerId: string; status: string }> {
  const response = await fetch(apiUrl(`/models/providers/${encodeURIComponent(providerId)}`), { method: "DELETE", headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error("删除模型配置失败");
  return await response.json() as { providerId: string; status: string };
}

export async function testProvider(accessToken: string, providerId: string): Promise<{ providerId: string; status: string; message: string }> {
  const response = await fetch(apiUrl(`/models/providers/${encodeURIComponent(providerId)}/test`), { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${accessToken}` }, body: "{}" });
  if (!response.ok) {
    const payload = await response.json().catch(() => null) as { detail?: string } | null;
    throw new Error(payload?.detail ?? "连接测试失败。");
  }
  return await response.json() as { providerId: string; status: string; message: string };
}

export interface AvailableProviderModel { id: string; name: string; }
export async function listAvailableProviderModels(accessToken: string, providerId: string): Promise<AvailableProviderModel[]> {
  const response = await fetch(apiUrl(`/models/providers/${encodeURIComponent(providerId)}/available-models`), { headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error("暂时无法从服务商获取最新模型列表");
  return (await response.json() as { models: AvailableProviderModel[] }).models;
}

/**
 * 封面的来源。前端只在管理端展示「这张封面是哪来的」，
 * 渲染时并不依赖它：任何来源的封面都走同一套四级回退规则。
 */
export type WorkCoverSource = "none" | "manual" | "ai" | "origin" | "doc_embed" | "video_frame";

export interface CreativeWork { assetId: string; projectId: string; ownerUserId: string; kind: string; title: string; previewUrl: string; prompt: string; reviewState: string; workState: string; featured: boolean; coverUrl: string; /** 审核意见：驳回时是「为什么退回」，学生端与管理端都要显示。 */ reviewNote?: string; processSteps: string[]; gradeMin: number; gradeMax: number; visibility: "organization" | "private"; isExample: boolean; lyrics?: string; durationSeconds?: number | null; content?: string; contentAvailable?: boolean; contentUrl?: string; versionId?: string; reviewedVersionId?: string; likeCount?: number; favoriteCount?: number; liked?: boolean; favorited?: boolean; deletedAt?: string; deletedBy?: string; deletedReason?: string; origin?: WorkOrigin; originRef?: string; /** 老师/AI 写的一句话简介，展厅卡片与详情页的「作品简介」都用它。 */ summary?: string; /** 简介来源：manual 老师手写、ai 模型生成、template 本地模板兜底。 */ summarySource?: string; /** 封面来源，见 {@link WorkCoverSource}。 */ coverSource?: WorkCoverSource; /** 上一次生图用的提示词，便于老师复用与微调。 */ coverPrompt?: string; /** 老师锁定了封面，自动生成不会覆盖。 */ coverLocked?: boolean; /** 老师锁定了简介，自动生成不会覆盖。 */ summaryLocked?: boolean; /** 标题来源：legacy 历史存量、manual 人工、filename_clean / fallback 规范化结果。 */ titleSource?: string; /** 最近一次自动生成封面的失败原因；非空时管理端要显式提示。 */ coverError?: string; /** 需要登录鉴权的封面地址（`/works/{id}/media/cover`），优先级高于 coverUrl。 */ coverMediaUrl?: string; /** 学科分类：语文/数学/英语/科学/综合。 */ subject?: string; /** 用途分类：游戏互动/知识学习/绘本漫画/科普探究/故事剧场/自由创作。 */ purpose?: string; }
/** 作品来源出处（与「是否作为示例展示」的 isExample 是两个不同维度）。 */
export type WorkOrigin = "student" | "teacher_upload" | "platform";
export interface WorkTrash { works: CreativeWork[]; retentionDays: number; }
export interface WorkComment { commentId: string; authorUserId: string; authorRole: string; body: string; createdAt: string; }
export interface WorkDeployment { deploymentId: string; assetId: string; projectType: string; state: string; manifest: { fileCount: number; projectType: string; entrypoints: string[]; dependencies: string[]; envTemplate: Record<string, string>; hasDatabaseHint: boolean; topLevelDirs: string[] }; envTemplate: Record<string, string>; createdAt: string; updatedAt: string; publishedUrl: string; }
export async function createWork(accessToken: string, work: { projectId: string; kind: "text" | "image" | "music" | "video" | "webpage" | "lesson" | "report"; title: string; previewUrl?: string; prompt?: string; content?: string }): Promise<CreativeWork> { return await platformRequest<CreativeWork>("/works", accessToken, work); }
/**
 * 上传一件外部作品。
 *
 * 支持三类文件：`.html/.htm`（静态网页）、`.zip`（Web 工程包）、
 * `.pdf/.docx/.pptx`（课件，后端识别为 `kind=document` 并自动排封面与简介）。
 * 页面上的 `accept` 列表与此保持一致。
 */
export type ExternalWorkUploadMode = "static_html" | "deployment_package" | "document";

export async function uploadExternalWork(accessToken: string, file: File, title = "", ownerUserId = "", publishAsExample = false, submitForReview = true): Promise<CreativeWork & { artifact: { filename: string; contentType: string; size: number }; uploadMode: ExternalWorkUploadMode; deployment: WorkDeployment | null }> {
  const body = new FormData();
  body.append("file", file);
  if (title.trim()) body.append("title", title.trim());
  if (ownerUserId.trim()) body.append("ownerUserId", ownerUserId.trim());
  if (publishAsExample) body.append("publishAsExample", "true");
  body.append("submitForReview", String(submitForReview));
  const response = await fetch(apiUrl("/works/upload"), { method: "POST", headers: { Authorization: `Bearer ${accessToken}` }, body });
  if (!response.ok) { const payload = await response.json().catch(() => null) as { detail?: string } | null; throw new Error(payload?.detail ?? "作品上传失败"); }
  return await response.json() as CreativeWork & { artifact: { filename: string; contentType: string; size: number }; uploadMode: ExternalWorkUploadMode; deployment: WorkDeployment | null };
}
/**
 * 上传一整个作品文件夹。
 *
 * 老师手里的作品通常是「一个文件夹」：index.html + css/ + js/ + assets/。
 * 逐文件带相对路径发过去，后端打包、解包并挂上 `/public-works/` 预览，
 * 传完就能在作品详情页直接打开，不用再找台服务器部署。
 */
export async function uploadWorkFolder(
  accessToken: string,
  files: File[],
  folderName: string,
  options: { title?: string; ownerUserId?: string; publishAsExample?: boolean; submitForReview?: boolean } = {},
): Promise<CreativeWork & { artifact: { filename: string; contentType: string; size: number }; uploadMode: ExternalWorkUploadMode; deployment: WorkDeployment | null }> {
  const body = new FormData();
  for (const file of files) {
    // webkitRelativePath 才是文件夹里的真实相对路径；直接传 file.name 会把子目录压平，
    // css/ 与 js/ 下的同名文件会互相覆盖。
    const relative = (file as File & { webkitRelativePath?: string }).webkitRelativePath || file.name;
    body.append("files", file);
    body.append("paths", relative.startsWith(folderName + "/") ? relative : `${folderName}/${relative}`);
  }
  if (options.title?.trim()) body.append("title", options.title.trim());
  if (options.ownerUserId?.trim()) body.append("ownerUserId", options.ownerUserId.trim());
  if (options.publishAsExample) body.append("publishAsExample", "true");
  body.append("submitForReview", String(options.submitForReview ?? true));
  const response = await fetch(apiUrl("/works/upload-folder"), { method: "POST", headers: { Authorization: `Bearer ${accessToken}` }, body });
  if (!response.ok) {
    const payload = await response.json().catch(() => null) as { detail?: unknown } | null;
    const detail = typeof payload?.detail === "string" ? payload.detail : "作品文件夹上传失败";
    throw new Error(detail);
  }
  return await response.json() as CreativeWork & { artifact: { filename: string; contentType: string; size: number }; uploadMode: ExternalWorkUploadMode; deployment: WorkDeployment | null };
}

/**
 * 整包作品（文件夹上传）的静态预览地址。
 *
 * 后端把文件夹解包到 ``/public-works/<asset>/<签名>/<entry>``：
 * - 要补 API 基址（本地是 8000，线上是 /api），不能直接塞进 iframe；
 * - 预览签名由后端出载荷时算在**路径**里，前端只补基址，不要再拼 ``?t=`` ——
 *   查询串传不到子资源，``css/`` 与 ``js/`` 会 404，页面只剩没样式的裸文字。
 */
export function publicWorkPreviewUrl(previewUrl: string): string {
  if (!previewUrl.startsWith("/public-works/")) return previewUrl;
  return apiUrl(previewUrl);
}

/** 该作品是否是文件夹上传（整包托管）的作品。 */
export function isFolderWork(previewUrl: string): boolean {
  return previewUrl.startsWith("/public-works/");
}

export async function prepareWorkDeployment(accessToken: string, assetId: string): Promise<WorkDeployment> { return await platformRequest<WorkDeployment>(`/works/${encodeURIComponent(assetId)}/deployments/prepare`, accessToken, {}); }
export async function listWorkDeployments(accessToken: string, assetId: string): Promise<WorkDeployment[]> { const response = await fetch(apiUrl(`/works/${encodeURIComponent(assetId)}/deployments`), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取部署记录"); return (await response.json() as { deployments: WorkDeployment[] }).deployments; }
export async function publishWorkDeployment(accessToken: string, assetId: string, deploymentId: string, previewUrl: string): Promise<{ deployment: WorkDeployment; work: CreativeWork }> { return await platformRequest<{ deployment: WorkDeployment; work: CreativeWork }>(`/works/${encodeURIComponent(assetId)}/deployments/${encodeURIComponent(deploymentId)}/publish`, accessToken, { previewUrl }, "PUT"); }
export async function listReviewWorks(accessToken: string, filters: { kind?: string; reviewState?: string; featured?: boolean; search?: string; origin?: WorkOrigin; subject?: string; purpose?: string } = {}): Promise<CreativeWork[]> { const query = new URLSearchParams(); if (filters.kind) query.set("kind", filters.kind); if (filters.reviewState) query.set("reviewState", filters.reviewState); if (filters.featured !== undefined) query.set("featured", String(filters.featured)); if (filters.search) query.set("search", filters.search); if (filters.origin) query.set("origin", filters.origin); if (filters.subject) query.set("subject", filters.subject); if (filters.purpose) query.set("purpose", filters.purpose); const response = await fetch(apiUrl(`/works/review?${query.toString()}`), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取作品审核列表"); return (await response.json() as { works: CreativeWork[] }).works; }
export async function listShowcaseWorks(accessToken: string, kind?: string, limit = 24, sort: "featured" | "newest" | "popular" = "featured", origin?: WorkOrigin, subject?: string, purpose?: string): Promise<CreativeWork[]> { const query = new URLSearchParams({ limit: String(limit), sort, ...(kind && kind !== "all" ? { kind } : {}), ...(origin ? { origin } : {}), ...(subject ? { subject } : {}), ...(purpose ? { purpose } : {}) }); const response = await fetch(apiUrl(`/works/showcase?${query.toString()}`), { headers: { Authorization: `Bearer ${accessToken}` }, cache: "no-store" }); if (!response.ok) throw new Error("无法读取作品展示"); return (await response.json() as { works: CreativeWork[] }).works; }
export async function reviewWork(accessToken: string, assetId: string, state: "approved" | "rejected", featured: boolean, reviewNote = ""): Promise<CreativeWork> { return await platformRequest<CreativeWork>(`/works/${encodeURIComponent(assetId)}/review`, accessToken, { state, featured, reviewNote }); }
export async function updateWorkMetadata(accessToken: string, assetId: string, metadata: { title?: string; previewUrl?: string; coverUrl?: string; processSteps?: string[]; gradeMin?: number; gradeMax?: number; visibility?: "organization" | "private"; isExample?: boolean; summary?: string; coverLocked?: boolean; summaryLocked?: boolean; subject?: string; purpose?: string }): Promise<CreativeWork> { return await platformRequest<CreativeWork>(`/works/${encodeURIComponent(assetId)}/metadata`, accessToken, metadata, "PUT"); }
export async function uploadWorkMedia(accessToken: string, assetId: string, slot: "cover" | "preview", file: File): Promise<{ work: CreativeWork; media: { slot: string; filename: string; contentType: string; size: number; url: string } }> { const body = new FormData(); body.append("file", file); const response = await fetch(apiUrl(`/works/${encodeURIComponent(assetId)}/media/${slot}`), { method: "POST", headers: { Authorization: `Bearer ${accessToken}` }, body }); if (!response.ok) { const payload = await response.json().catch(() => null) as { detail?: string } | null; throw new Error(payload?.detail ?? "作品媒体上传失败"); } return await response.json() as { work: CreativeWork; media: { slot: string; filename: string; contentType: string; size: number; url: string } }; }
// ---------------------------------------------------------------------------
// 封面 / 简介富化（Enrichment）
//
// 后端把这些动作放进作业队列由 enrichment worker 异步执行，所以「重生成」类
// 接口统一返回 202 + 作业信息，页面只需要轮询 `/works/enrichment/jobs` 看进度。
// ---------------------------------------------------------------------------

/** `/works/{id}/enrichment/{cover,summary}` 的请求参数。 */
export interface EnrichmentOptions {
  /** true 时即使已有封面/简介也重新生成。 */
  regenerate?: boolean;
  /** 给生图用的补充提示词（≤800 字）。 */
  prompt?: string;
  /** 越过「已锁定」「单作品次数用满」两条业务规则；日上限与「没有模型」越不过去。 */
  force?: boolean;
}

/** 入队成功后的回执。 */
export interface EnrichmentAccepted {
  jobId: string;
  state: string;
  /** true 表示队列里已有同作品同类型的作业，本次没有新建。 */
  deduplicated: boolean;
  coverState?: string;
  summaryState?: string;
}

export type EnrichmentMode = "cover" | "summary" | "both" | "title";
/** 六态：retrying = 失败后等下一次重试（仍会被认领），cancelled = 账号不可用/人工取消且已退积分。 */
export type EnrichmentJobState = "queued" | "retrying" | "running" | "succeeded" | "failed" | "cancelled";

export interface EnrichmentScope {
  kind?: string;
  origin?: string;
  workState?: string;
  /** 只处理缺封面/缺简介的作品，默认 true。 */
  missingOnly?: boolean;
}

export interface EnrichmentBatchRequest {
  mode: EnrichmentMode;
  assetIds?: string[];
  scope?: EnrichmentScope;
  /** 单次最多处理多少件，后端上限 100。 */
  limit?: number;
  /** 只统计不执行，用于「本次预计 N 张生图」的确认弹窗。 */
  dryRun?: boolean;
}

export interface EnrichmentBatchItem {
  assetId: string;
  kind?: string;
  jobId?: string;
  before?: string;
  after?: string;
}

export interface EnrichmentBatchResult {
  queued: number;
  skipped: number;
  dryRun: boolean;
  items: EnrichmentBatchItem[];
}

export interface EnrichmentStats {
  total: number;
  withCover: number;
  missingCover: number;
  coverBySource: Record<string, number>;
  withSummary: number;
  missingSummary: number;
  todayCoverCalls: number;
  dailyLimit: number;
  pendingJobs: number;
  failedJobs: number;
  lastError: string;
}

export interface EnrichmentJob {
  jobId: string;
  assetId: string;
  kind: string;
  state: EnrichmentJobState | string;
  attempts: number;
  nextAttemptAt: string;
  error: string;
  createdAt: string;
  updatedAt: string;
}

export interface EnrichmentJobList {
  jobs: EnrichmentJob[];
  states: string[];
}

export interface TitleNormalizeResult {
  before: string;
  after: string;
  looksLikeFilename: boolean;
  applied: boolean;
}

/** 课件大纲里的一页（pptx 按页、docx 合成一页、pdf 只返回 kind=pdf）。 */
export interface DocumentSlide {
  index: number;
  title: string;
  bullets: string[];
}

export interface DocumentOutline {
  kind: string;
  title: string;
  slides: DocumentSlide[];
  truncated: boolean;
}

/** 重新生成封面。作品已被锁定且未传 force 时后端返回 409。 */
export async function regenerateWorkCover(accessToken: string, assetId: string, options: EnrichmentOptions = {}): Promise<EnrichmentAccepted> {
  return await platformRequest<EnrichmentAccepted>(`/works/${encodeURIComponent(assetId)}/enrichment/cover`, accessToken, {
    regenerate: options.regenerate ?? true,
    prompt: options.prompt ?? "",
    force: options.force ?? false,
  });
}

/** 重新生成简介。 */
export async function regenerateWorkSummary(accessToken: string, assetId: string, options: EnrichmentOptions = {}): Promise<EnrichmentAccepted> {
  return await platformRequest<EnrichmentAccepted>(`/works/${encodeURIComponent(assetId)}/enrichment/summary`, accessToken, {
    regenerate: options.regenerate ?? true,
    prompt: "",
    force: options.force ?? false,
  });
}

/** 批量排封面 / 简介 / 标题；`dryRun: true` 只统计不排队。 */
export async function batchEnrichment(accessToken: string, body: EnrichmentBatchRequest): Promise<EnrichmentBatchResult> {
  return await platformRequest<EnrichmentBatchResult>("/works/enrichment/batch", accessToken, body);
}

/** 封面 / 简介的覆盖统计，管理端顶部数据条用它。 */
export async function getEnrichmentStats(accessToken: string): Promise<EnrichmentStats> {
  const response = await fetch(apiUrl("/works/enrichment/stats"), { headers: { Authorization: `Bearer ${accessToken}` }, cache: "no-store" });
  if (!response.ok) throw new Error("无法读取封面与简介统计");
  return await response.json() as EnrichmentStats;
}

/** 富化作业队列，用于展示「排队中 / 生成中 / 失败」进度。 */
export async function listEnrichmentJobs(accessToken: string, params: { state?: string; kind?: string; limit?: number } = {}): Promise<EnrichmentJobList> {
  const query = new URLSearchParams();
  if (params.state) query.set("state", params.state);
  if (params.kind) query.set("kind", params.kind);
  query.set("limit", String(params.limit ?? 50));
  const response = await fetch(apiUrl(`/works/enrichment/jobs?${query.toString()}`), { headers: { Authorization: `Bearer ${accessToken}` }, cache: "no-store" });
  if (!response.ok) throw new Error("无法读取生成进度");
  return await response.json() as EnrichmentJobList;
}

/** 课件大纲：pptx 返回分页要点，docx 合成一页，pdf 只回 kind。 */
export async function getWorkOutline(accessToken: string, assetId: string): Promise<DocumentOutline> {
  const response = await fetch(apiUrl(`/works/${encodeURIComponent(assetId)}/document/outline`), { headers: { Authorization: `Bearer ${accessToken}` }, cache: "no-store" });
  if (!response.ok) throw new Error("无法读取课件目录");
  return await response.json() as DocumentOutline;
}

/** 课件本体地址（需登录鉴权，取回 blob 后再预览或下载）。 */
export function workDocumentUrl(assetId: string): string {
  return apiUrl(`/works/${encodeURIComponent(assetId)}/document`);
}

/** 规范化标题；`apply=false` 只看会改成什么，不改库。 */
export async function normalizeWorkTitle(accessToken: string, assetId: string, apply: boolean): Promise<TitleNormalizeResult> {
  return await platformRequest<TitleNormalizeResult>(`/works/${encodeURIComponent(assetId)}/title/normalize`, accessToken, { apply });
}

export async function batchReviewWorks(accessToken: string, assetIds: string[], state: "approved" | "rejected", featured: boolean, reviewNote = ""): Promise<{ reviewed: number; works: CreativeWork[] }> { return await platformRequest<{ reviewed: number; works: CreativeWork[] }>("/works/review/batch", accessToken, { assetIds, state, featured, reviewNote }); }

/** 学生/教师提交作品进入审核队列（draft → submitted）。详见三态分离设计 R63。 */
export async function submitWork(accessToken: string, assetId: string): Promise<CreativeWork> { return await platformRequest<CreativeWork>(`/works/${encodeURIComponent(assetId)}/submit`, accessToken, {}); }
/** 撤回已提交作品（submitted/pending → draft），仅审核未出结果时可撤。详见三态分离设计 R63。 */
export async function withdrawWork(accessToken: string, assetId: string): Promise<CreativeWork> { return await platformRequest<CreativeWork>(`/works/${encodeURIComponent(assetId)}/withdraw`, accessToken, {}); }
/** 被驳回的作品重新送审（M6 resubmit → M2 submit），一次调用回到「待处理」。 */
export async function resubmitWork(accessToken: string, assetId: string): Promise<CreativeWork> { return await platformRequest<CreativeWork>(`/works/${encodeURIComponent(assetId)}/resubmit`, accessToken, {}); }
export interface DeleteWorkResult { assetId: string; status: string; deletedAt: string; deletedBy: string; deletedReason: string; revokedShares: number; retentionDays: number; }
/** Moves a work into the 30-day trash; the reason is shown in the trash list. */
export async function deleteWork(accessToken: string, assetId: string, reason = ""): Promise<DeleteWorkResult> {
  const response = await fetch(apiUrl(`/works/${encodeURIComponent(assetId)}`), { method: "DELETE", headers: { "Content-Type": "application/json", Authorization: `Bearer ${accessToken}` }, body: JSON.stringify({ reason }) });
  if (!response.ok) throw new Error("删除作品失败");
  return await response.json() as DeleteWorkResult;
}
export async function listTrashedWorks(accessToken: string, filters: { offset?: number; limit?: number } = {}): Promise<WorkTrash> {
  const query = new URLSearchParams({ limit: String(filters.limit ?? 200), offset: String(filters.offset ?? 0) });
  const response = await fetch(apiUrl(`/works/trash?${query.toString()}`), { headers: { Authorization: `Bearer ${accessToken}` }, cache: "no-store" });
  if (!response.ok) throw new Error("无法读取回收站");
  return await response.json() as WorkTrash;
}
export async function restoreWork(accessToken: string, assetId: string): Promise<CreativeWork> {
  const response = await fetch(apiUrl(`/works/${encodeURIComponent(assetId)}/restore`), { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${accessToken}` }, body: "{}" });
  if (!response.ok) throw new Error("恢复作品失败");
  return await response.json() as CreativeWork;
}
export async function purgeWork(accessToken: string, assetId: string): Promise<{ assetId: string; status: string; removed: Record<string, number> }> {
  const response = await fetch(apiUrl(`/works/${encodeURIComponent(assetId)}/purge`), { method: "DELETE", headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error("彻底删除作品失败，请确认是平台管理员");
  return await response.json() as { assetId: string; status: string; removed: Record<string, number> };
}
export async function listMyWorks(accessToken: string): Promise<CreativeWork[]> { const response = await fetch(apiUrl("/works/mine"), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取我的作品"); return (await response.json() as { works: CreativeWork[] }).works; }
export async function getWork(accessToken: string, assetId: string): Promise<CreativeWork> { const response = await fetch(apiUrl(`/works/${encodeURIComponent(assetId)}`), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取作品详情"); return await response.json() as CreativeWork; }
export async function getWorkInteractions(accessToken: string, assetId: string): Promise<{ comments: WorkComment[]; likeCount: number; liked: boolean; favoriteCount: number; favorited: boolean }> { const response = await fetch(apiUrl(`/works/${encodeURIComponent(assetId)}/comments`), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取作品互动"); return await response.json() as { comments: WorkComment[]; likeCount: number; liked: boolean; favoriteCount: number; favorited: boolean }; }
export async function likeWork(accessToken: string, assetId: string, enabled: boolean): Promise<{ liked: boolean; likeCount: number }> { return await platformRequest<{ liked: boolean; likeCount: number }>(`/works/${encodeURIComponent(assetId)}/like`, accessToken, { enabled }); }
export async function favoriteWork(accessToken: string, assetId: string, enabled: boolean): Promise<{ favorited: boolean; favoriteCount: number }> { return await platformRequest<{ favorited: boolean; favoriteCount: number }>(`/works/${encodeURIComponent(assetId)}/favorite`, accessToken, { enabled }); }
export async function commentOnWork(accessToken: string, assetId: string, body: string): Promise<WorkComment> { return await platformRequest<WorkComment>(`/works/${encodeURIComponent(assetId)}/comments`, accessToken, { body }); }
export async function createShare(accessToken: string, assetId: string): Promise<{ token: string; expiresAt: string }> { return await platformRequest(`/shares`, accessToken, { assetId, expiresInHours: 72, allowDownload: false }); }
export interface WorkShareLink { token: string; shareUrl: string; createdAt: string; expiresAt: string | null; revoked: boolean; }
export async function listWorkShares(accessToken: string, assetId: string): Promise<WorkShareLink[]> { const response = await fetch(apiUrl(`/works/${encodeURIComponent(assetId)}/shares`), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取分享链接"); return (await response.json() as { shares: WorkShareLink[] }).shares; }
export async function revokeShare(accessToken: string, token: string): Promise<{ token: string; status: string }> { const response = await fetch(apiUrl(`/shares/${encodeURIComponent(token)}/revoke`), { method: "POST", headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("撤销分享链接失败"); return await response.json() as { token: string; status: string }; }
export async function getPublicShare(token: string): Promise<{ work: CreativeWork; allowDownload: boolean }> {
  const response = await fetch(apiUrl(`/shares/public/${encodeURIComponent(token)}`));
  if (!response.ok) throw new Error("该分享链接已失效或被撤回");
  return await response.json() as { work: CreativeWork; allowDownload: boolean };
}
export interface UsageMetric { metric: string; limit: number; used: number; reserved: number; }
export interface MyUsageMetric extends UsageMetric { scope: string; scopeId: string; remaining: number; }
export async function myUsageSummary(accessToken: string): Promise<MyUsageMetric[]> { const response = await fetch(apiUrl("/usage/mine"), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取创作积分"); return (await response.json() as { metrics: MyUsageMetric[] }).metrics; }
export interface ProvisionedStudent { username: string; classId: string; initialPassword: string; initialCredits: number; }
export interface ProvisionBatch { batchId: string; organizationId: string; operatorId: string; prefix: string; classId: string; requested: number; created: number; initialCredits: number; expiresAt: string | null; createdAt: string; usernames: string[]; }
export async function provisionStudents(accessToken: string, organizationId: string, request: { prefix: string; count: number; classId: string; initialPassword: string; initialCredits: number; expiresAt?: string | null }): Promise<{ students: ProvisionedStudent[]; batch: ProvisionBatch | null }> { return await platformRequest<{ students: ProvisionedStudent[]; batch: ProvisionBatch | null }>(`/organizations/${encodeURIComponent(organizationId)}/students/batch`, accessToken, request); }
/** 账号分发记录：服务端按时间倒序，带每批实际写入的账号名。 */
export async function listProvisionBatches(accessToken: string, organizationId: string, limit = 20): Promise<ProvisionBatch[]> {
  const response = await fetch(apiUrl(`/organizations/${encodeURIComponent(organizationId)}/provision-batches?limit=${limit}`), { headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error("无法读取账号分发记录");
  return (await response.json() as { batches: ProvisionBatch[] }).batches;
}

/** 插班生单个补建：用户名由管理员指定，不走 prefix-NNN 的批量生成。 */
export async function createStudentAccount(accessToken: string, organizationId: string, request: { username: string; password: string; classId?: string; initialCredits?: number; expiresAt?: string | null }): Promise<{ username: string; userId: string; classId: string; initialCredits: number }> { return await platformRequest<{ username: string; userId: string; classId: string; initialCredits: number }>(`/organizations/${encodeURIComponent(organizationId)}/students`, accessToken, request); }

export interface StudentCredits { granted: number; spent: number; reserved: number; balance: number; }
export type UsageEntryKind = "grant" | "charge" | "refund";
export interface UsageEntry {
  entryId: string;
  scope: string;
  scopeId: string;
  metric: string;
  amount: number;
  kind: UsageEntryKind;
  reservationId: string;
  reference: string;
  note: string;
  actorId: string;
  createdAt: string;
  refunded: number;
}
export interface CreditRefundResult extends StudentCredits { entry: UsageEntry; scope: string; scopeId: string; }

export async function myCredits(accessToken: string): Promise<StudentCredits & { configured: boolean }> {
  const response = await fetch(apiUrl("/usage/credits/mine"), { headers: { Authorization: `Bearer ${accessToken}` }, cache: "no-store" });
  if (!response.ok) throw new Error("无法读取积分余额");
  return await response.json() as StudentCredits & { configured: boolean };
}
export async function myCreditBalance(accessToken: string): Promise<StudentCredits & { configured: boolean }> {
  return await myCredits(accessToken);
}
export async function myCreditEntries(accessToken: string, limit = 10): Promise<UsageEntry[]> {
  const response = await fetch(apiUrl(`/usage/credits/mine/entries?limit=${encodeURIComponent(String(limit))}`), { headers: { Authorization: `Bearer ${accessToken}` }, cache: "no-store" });
  if (!response.ok) throw new Error("无法读取我的积分流水");
  return (await response.json() as { entries: UsageEntry[] }).entries;
}
export async function listUsageEntries(accessToken: string, filters: { scope?: string; scopeId?: string; metric?: string; limit?: number; offset?: number } = {}): Promise<UsageEntry[]> {
  const query = new URLSearchParams({ scope: filters.scope ?? "student", metric: filters.metric ?? "credits", limit: String(filters.limit ?? 50) });
  if (filters.scopeId) query.set("scope_id", filters.scopeId);
  if (filters.offset !== undefined) query.set("offset", String(filters.offset));
  const response = await fetch(apiUrl(`/usage/entries?${query.toString()}`), { headers: { Authorization: `Bearer ${accessToken}` }, cache: "no-store" });
  if (!response.ok) throw new Error(response.status === 403 ? "你没有查看该范围积分流水的权限。" : "无法读取积分流水");
  return (await response.json() as { entries: UsageEntry[] }).entries;
}
export async function refundUsageCharge(accessToken: string, entryId: string, amount: number, reason = "", requestId?: string): Promise<CreditRefundResult> {
  const response = await fetch(apiUrl(`/usage/entries/${encodeURIComponent(entryId)}/refund`), { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${accessToken}` }, body: JSON.stringify({ amount, reason, ...(requestId ? { requestId } : {}) }) });
  if (!response.ok) {
    const payload = await response.json().catch(() => null) as { detail?: string } | null;
    const detail = payload?.detail ?? "";
    throw new Error(detail === "refund exceeds the original charge" ? "退款金额超过该笔扣费，请核对后重试。" : detail === "only charge entries can be refunded" ? "只有扣费记录可以退款。" : detail === "usage entry not found" ? "该条流水已不存在。" : "退款失败，请检查管理权限。");
  }
  return await response.json() as CreditRefundResult;
}

export type UsageReportBasis = "membership" | "current_class" | "unassigned";
export interface UsageReportRow {
  key: string;
  name: string;
  count: number;
  charged: number;
  refunded: number;
  net: number;
  /** 该行班级归属依据；同一行取最弱的一条，`current_class` 表示历史记录缺失。 */
  basis: UsageReportBasis;
}
export interface UsageReportTotals { charged: number; refunded: number; net: number; }
export interface UsageReport {
  scope: string;
  scopeId: string;
  from: string;
  to: string;
  unit: string;
  total: UsageReportTotals;
  rows: UsageReportRow[];
}
export async function getUsageReport(accessToken: string, filters: { scope: string; scopeId?: string; from?: string; to?: string; groupBy?: string }): Promise<UsageReport> {
  const query = new URLSearchParams({ scope: filters.scope });
  if (filters.scopeId) query.set("scopeId", filters.scopeId);
  if (filters.from) query.set("from", filters.from);
  if (filters.to) query.set("to", filters.to);
  if (filters.groupBy) query.set("groupBy", filters.groupBy);
  const response = await fetch(apiUrl(`/usage/report?${query.toString()}`), { headers: { Authorization: `Bearer ${accessToken}` }, cache: "no-store" });
  if (!response.ok) throw new Error(response.status === 403 ? "你没有查看该范围成本报表的权限。" : "无法读取成本归因报表");
  return await response.json() as UsageReport;
}

export async function grantStudentCredits(accessToken: string, studentId: string, amount: number, note = ""): Promise<{ studentId: string; granted: number; balance: number }> {
  const response = await fetch(apiUrl(`/usage/students/${encodeURIComponent(studentId)}/credits`), { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${accessToken}` }, body: JSON.stringify({ amount, note }) });
  if (!response.ok) throw new Error("添加积分失败，请检查管理权限。");
  return await response.json() as { studentId: string; granted: number; balance: number };
}
export async function studentCreditDetail(accessToken: string, studentId: string): Promise<StudentCredits & { studentId: string }> {
  const response = await fetch(apiUrl(`/usage/students/${encodeURIComponent(studentId)}/credits`), { headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error("无法读取学生积分明细");
  return await response.json() as StudentCredits & { studentId: string };
}
export interface ManagedStudent { username: string; userId: string; organizationId: string; classId: string | null; enabled: boolean; expired: boolean; expiresAt: string | null; creditBalance?: number | null; }
export async function listStudents(accessToken: string, organizationId: string, filters: { search?: string; classId?: string; enabled?: boolean; expired?: boolean; offset?: number; limit?: number } = {}): Promise<ManagedStudent[]> {
  const query = new URLSearchParams();
  if (filters.search) query.set("search", filters.search);
  if (filters.classId) query.set("classId", filters.classId);
  if (filters.enabled !== undefined) query.set("enabled", String(filters.enabled));
  if (filters.expired !== undefined) query.set("expired", String(filters.expired));
  if (filters.offset !== undefined) query.set("offset", String(filters.offset));
  if (filters.limit !== undefined) query.set("limit", String(filters.limit));
  const response = await fetch(apiUrl(`/organizations/${encodeURIComponent(organizationId)}/students?${query.toString()}`), { headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error("无法读取学生账号");
  return (await response.json() as { students: ManagedStudent[] }).students;
}
export async function setStudentState(accessToken: string, organizationId: string, username: string, enabled: boolean): Promise<void> { const response = await fetch(apiUrl(`/organizations/${encodeURIComponent(organizationId)}/students/${encodeURIComponent(username)}/state`), { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${accessToken}` }, body: JSON.stringify({ enabled }) }); if (!response.ok) throw new Error("更新账号状态失败"); }
export async function resetStudentPassword(accessToken: string, organizationId: string, username: string, password: string): Promise<void> { await platformRequest(`/organizations/${encodeURIComponent(organizationId)}/students/${encodeURIComponent(username)}/reset-password`, accessToken, { password }); }
export async function setStudentExpiry(accessToken: string, organizationId: string, username: string, expiresAt: string | null): Promise<void> { await platformRequest(`/organizations/${encodeURIComponent(organizationId)}/students/${encodeURIComponent(username)}/expiry`, accessToken, { expiresAt }); }
export interface ManagedStaff { username: string; userId: string; organizationId: string; role: "teacher" | "organization_admin"; enabled: boolean; expiresAt: string | null; }
export async function listStaff(accessToken: string, organizationId: string): Promise<ManagedStaff[]> { const response = await fetch(apiUrl(`/organizations/${encodeURIComponent(organizationId)}/staff`), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取教师与管理员账号"); return (await response.json() as { staff: ManagedStaff[] }).staff; }
export interface ExpiringStaff extends Pick<ManagedStaff, "username" | "userId" | "role" | "expiresAt"> { daysRemaining: number; pendingTaskCount: number; }
export async function listExpiringStaff(accessToken: string, organizationId: string, days = 7): Promise<ExpiringStaff[]> { const response = await fetch(apiUrl(`/organizations/${encodeURIComponent(organizationId)}/staff/expiring?days=${days}`), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取账号到期提醒"); return (await response.json() as { staff: ExpiringStaff[] }).staff; }
export async function createStaff(accessToken: string, organizationId: string, request: { username: string; password: string; role: "teacher" | "organization_admin"; expiresAt?: string | null }): Promise<ManagedStaff> { return await platformRequest<ManagedStaff>(`/organizations/${encodeURIComponent(organizationId)}/staff`, accessToken, request); }
export interface StaffBatchResult { staff: Array<{ username: string; userId: string; role: string; initialPassword: string }>; failed: Array<{ username: string; reason: string }>; requested: number; }
/** 一次建多位老师：前缀 + 序号，撞名自动续号。 */
export async function createStaffBatch(accessToken: string, organizationId: string, request: { prefix: string; count: number; password: string; role: "teacher" | "organization_admin"; expiresAt?: string | null }): Promise<StaffBatchResult> {
  return await platformRequest<StaffBatchResult>(`/organizations/${encodeURIComponent(organizationId)}/staff/batch`, accessToken, request);
}
export async function setAccountsState(accessToken: string, organizationId: string, usernames: string[], enabled: boolean): Promise<number> { return (await platformRequest<{ changed: number }>(`/organizations/${encodeURIComponent(organizationId)}/accounts/bulk-state`, accessToken, { usernames, enabled })).changed; }
export async function setAccountsExpiry(accessToken: string, organizationId: string, usernames: string[], expiresAt: string | null): Promise<number> { return (await platformRequest<{ changed: number }>(`/organizations/${encodeURIComponent(organizationId)}/accounts/bulk-expiry`, accessToken, { usernames, expiresAt })).changed; }
export interface AuditRecord { record_id: number; organization_id: string; actor_id: string; action: string; target_type: string; target_id: string; created_at: string; }
export async function platformReadiness(): Promise<{ status: string; storage: string }> { const response = await fetch(apiUrl("/health/ready")); if (!response.ok) throw new Error("平台存储暂不可用"); return await response.json() as { status: string; storage: string }; }
export async function listAuditRecords(accessToken: string, filters: { offset?: number; limit?: number; actorId?: string; action?: string; targetType?: string; since?: string; until?: string } = {}): Promise<AuditRecord[]> { const query = new URLSearchParams({ limit: String(filters.limit ?? 100), ...(filters.offset !== undefined ? { offset: String(filters.offset) } : {}), ...(filters.actorId ? { actorId: filters.actorId } : {}), ...(filters.action ? { action: filters.action } : {}), ...(filters.targetType ? { targetType: filters.targetType } : {}), ...(filters.since ? { since: filters.since } : {}), ...(filters.until ? { until: filters.until } : {}) }); const response = await fetch(apiUrl(`/audit?${query.toString()}`), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取审计记录"); return (await response.json() as { records: AuditRecord[] }).records; }
export async function exportAuditRecords(accessToken: string): Promise<Blob> { const response = await fetch(apiUrl("/audit/export.csv"), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("导出审计记录失败"); return await response.blob(); }
export async function usageSummary(accessToken: string, scope = "organization", scopeId?: string): Promise<UsageMetric[]> { const query = new URLSearchParams({ scope, ...(scopeId ? { scope_id: scopeId } : {}) }); const response = await fetch(apiUrl(`/usage/summary?${query.toString()}`), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取额度统计"); return (await response.json() as { metrics: UsageMetric[] }).metrics; }
export async function setUsageLimit(accessToken: string, metric: "text" | "image" | "video" | "music" | "storage", limit: number, scope = "organization", scopeId?: string): Promise<void> { await platformRequest("/usage/limits", accessToken, { metric, limit, scope, ...(scopeId ? { scopeId } : {}) }); }
export async function modelCallSummary(accessToken: string): Promise<{ providerId: string; capability: string; outcome: string; count: number }[]> { const response = await fetch(apiUrl("/models/calls/summary"), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取调用日志"); return (await response.json() as { calls: { providerId: string; capability: string; outcome: string; count: number }[] }).calls; }
export interface ModelCallRecord { organization_id: string; provider_id: string; capability: string; outcome: string; created_at: string; }
export async function listModelCalls(accessToken: string, filters: { offset?: number; limit?: number; providerId?: string; capability?: string; outcome?: string } = {}): Promise<ModelCallRecord[]> { const query = new URLSearchParams({ ...(filters.limit !== undefined ? { limit: String(filters.limit) } : {}), ...(filters.offset !== undefined ? { offset: String(filters.offset) } : {}), ...(filters.providerId ? { providerId: filters.providerId } : {}), ...(filters.capability ? { capability: filters.capability } : {}), ...(filters.outcome ? { outcome: filters.outcome } : {}) }); const response = await fetch(apiUrl(`/models/calls?${query.toString()}`), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取模型调用记录"); return (await response.json() as { calls: ModelCallRecord[] }).calls; }
export type AgentCapability = "text" | "image" | "video" | "music" | "html";
export interface ManagedAgent {
  agentId: string;
  name: string;
  capability: AgentCapability;
  gradeRange: string;
  published: boolean;
  description: string;
  icon: string;
  sortOrder: number;
  /** 只有管理员能拿到：后台设定的提示词就是智能体的全部能力来源。 */
  instructions?: string;
}
export interface ManagedAgentMessage { role: "student" | "assistant"; text: string; capability?: string; html?: string }
export interface ManagedAgentConversation { sessionId: string; agentId: string; title: string; createdAt: string; messages: ManagedAgentMessage[] }
export async function listAgents(accessToken: string): Promise<ManagedAgent[]> { const response = await fetch(apiUrl("/agents"), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取智能体列表"); return (await response.json() as { agents: ManagedAgent[] }).agents; }
export async function getAgent(accessToken: string, agentId: string): Promise<ManagedAgent> {
  // 走裸 fetch：platformRequest 会带上 body，而浏览器不允许 GET 带 body。
  const response = await fetch(apiUrl(`/agents/${encodeURIComponent(agentId)}`), { headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error(response.status === 404 ? "这位智能体已经下线了。" : "智能体暂时打不开。");
  return await response.json() as ManagedAgent;
}
/** 派发一次生成。``agentId`` 留空 = 让服务端按 prompt 推断能力后自动挑一个智能体。 */
export async function dispatchAgent(accessToken: string, payload: { agentId?: string; prompt: string }): Promise<{ agentId: string; capability?: string; routedBy?: "explicit" | "inferred"; status: string; message: string }> { return await platformRequest<{ agentId: string; capability?: string; routedBy?: "explicit" | "inferred"; status: string; message: string }>("/agents/dispatch", accessToken, { agentId: payload.agentId ?? "", prompt: payload.prompt, classroomOpen: true, featureEnabled: true, quotaAvailable: true, modelAvailable: true, modelRegion: "domestic", mcpApproved: true }); }
export async function saveAgent(accessToken: string, agent: ManagedAgent): Promise<ManagedAgent> { return await platformRequest<ManagedAgent>("/agents", accessToken, agent); }
export async function deleteAgent(accessToken: string, agentId: string): Promise<void> { const response = await fetch(apiUrl(`/agents/${encodeURIComponent(agentId)}`), { method: "DELETE", headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("删除智能体失败"); }

export async function listManagedAgentSessions(accessToken: string, agentId: string): Promise<ManagedAgentConversation[]> {
  const response = await fetch(apiUrl(`/agents/${encodeURIComponent(agentId)}/sessions`), { headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error("无法读取对话记录");
  return (await response.json() as { sessions: ManagedAgentConversation[] }).sessions;
}
export async function chatWithAgent(accessToken: string, agentId: string, payload: { text: string; sessionId?: string }): Promise<{ agent: ManagedAgent; conversation: ManagedAgentConversation; reply: string }> {
  return await platformRequest(`/agents/${encodeURIComponent(agentId)}/chat`, accessToken, payload);
}

export async function uploadCourseMaterial(accessToken: string, courseId: string, file: File, lessonId?: string): Promise<CourseMaterial> {
  const body = new FormData();
  body.append("file", file);
  const query = lessonId ? `?lessonId=${encodeURIComponent(lessonId)}` : "";
  const response = await fetch(apiUrl(`/courses/${encodeURIComponent(courseId)}/materials${query}`), { method: "POST", headers: { Authorization: `Bearer ${accessToken}` }, body });
  if (!response.ok) throw new Error("课件上传失败，请稍后再试。");
  return await response.json() as CourseMaterial;
}

export async function listCourses(accessToken: string): Promise<ManagedCourse[]> {
  const response = await fetch(apiUrl("/courses"), { headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error("无法读取课程列表");
  return (await response.json() as { courses: ManagedCourse[] }).courses;
}

export async function getCourse(accessToken: string, courseId: string): Promise<ManagedCourse> {
  const response = await fetch(apiUrl(`/courses/${encodeURIComponent(courseId)}`), { headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error("无法读取课程内容");
  return await response.json() as ManagedCourse;
}

export async function saveCourse(accessToken: string, course: ManagedCourse): Promise<ManagedCourse> {
  return await platformRequest<ManagedCourse>("/courses", accessToken, course);
}

export async function listCourseMaterials(accessToken: string, courseId: string): Promise<CourseMaterial[]> {
  const response = await fetch(apiUrl(`/courses/${encodeURIComponent(courseId)}/materials`), { headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error("无法读取课件资源");
  return (await response.json() as { materials: CourseMaterial[] }).materials;
}
export async function listStudentCourses(accessToken: string, classId: string): Promise<ManagedCourse[]> {
  const response = await fetch(apiUrl(`/courses/classrooms/${encodeURIComponent(classId)}/published`), { headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error("无法读取已发布课程");
  return (await response.json() as { courses: ManagedCourse[] }).courses;
}
export async function listStudentCourseMaterials(accessToken: string, classId: string, courseId: string): Promise<CourseMaterial[]> {
  const response = await fetch(apiUrl(`/courses/classrooms/${encodeURIComponent(classId)}/published/${encodeURIComponent(courseId)}/materials`), { headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error("无法读取课程课件");
  return (await response.json() as { materials: CourseMaterial[] }).materials;
}
export function courseMaterialDownloadUrl(materialId: string): string { return apiUrl(`/courses/materials/${encodeURIComponent(materialId)}/download`); }

/** 浏览器里保存一份 Blob（后台导出、下载课件共用）。 */
function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

/**
 * 带令牌下载课件。
 *
 * ``courseMaterialDownloadUrl`` 只是地址：后端只认 ``Authorization: Bearer``，
 * 直接塞进 ``<a href>`` 必然 401，所以必须自己取 blob 再存盘。
 */
export async function downloadCourseMaterial(accessToken: string, materialId: string, filename: string): Promise<void> {
  const response = await fetch(courseMaterialDownloadUrl(materialId), { headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error(response.status === 401 ? "登录状态已失效，请重新登录后再下载。" : "课件下载失败。");
  saveBlob(await response.blob(), filename || "course-material");
}

/**
 * 带令牌下载灵感卡参考素材。
 *
 * ``inspirationAttachmentUrl`` 指向的端点同样只认 ``Authorization: Bearer``，
 * 塞进 ``<a href>`` 会被浏览器裸请求打回 401。文件名取列表里已有的
 * ``attachmentFilename``，避免再去解析 Content-Disposition。
 */
export async function downloadInspirationAttachment(accessToken: string, caseId: string, filename: string): Promise<void> {
  const response = await fetch(inspirationAttachmentUrl(caseId), { headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error(response.status === 401 ? "登录状态已失效，请重新登录后再下载。" : "参考素材下载失败。");
  saveBlob(await response.blob(), filename || "inspiration-resource");
}

/** 导出整门课程：html 单页或 zip 离线包（含课件附件）。 */
export async function downloadCourseExport(accessToken: string, courseId: string, title: string, format: "html" | "zip" = "html", audience: "teacher" | "student" = "teacher"): Promise<void> {
  const response = await fetch(apiUrl(`/courses/${encodeURIComponent(courseId)}/export.${format}?audience=${audience}`), { headers: { Authorization: `Bearer ${accessToken}` } });
  if (!response.ok) throw new Error(response.status === 401 ? "登录状态已失效，请重新登录后再导出。" : "课程导出失败。");
  saveBlob(await response.blob(), `${title || courseId}.${format === "zip" ? "zip" : "html"}`);
}

/** 教师把课程送审（review_status → pending_review），管理员在「待审核」里处理。 */
export async function submitCourseReview(accessToken: string, courseId: string): Promise<ManagedCourse> { return await platformRequest<ManagedCourse>(`/courses/${encodeURIComponent(courseId)}/submit-review`, accessToken, {}); }
export async function publishCourse(accessToken: string, courseId: string, classId: string): Promise<void> { await platformRequest(`/courses/${encodeURIComponent(courseId)}/publish`, accessToken, { classId }); }
export async function unpublishCourse(accessToken: string, courseId: string, classId: string): Promise<void> { await platformRequest(`/courses/${encodeURIComponent(courseId)}/unpublish`, accessToken, { classId }); }
export interface CourseVersionSummary { versionId: string; courseId: string; versionNumber: number; createdAt: string; createdBy: string; }
export interface CourseVersion extends CourseVersionSummary { contentHash: string; title: string; summary: string; blocks: { kind: string; content: string; authoredBy: string }[]; lessons: CourseLesson[]; teacherScript: string; promptExamples: string[]; studentFlow: string[]; }
export async function listCourseVersions(accessToken: string, courseId: string): Promise<CourseVersionSummary[]> { const response = await fetch(apiUrl(`/courses/${encodeURIComponent(courseId)}/versions`), { headers: { Authorization: `Bearer ${accessToken}` }, cache: "no-store" }); if (!response.ok) throw new Error("无法读取课程版本历史"); return (await response.json() as { versions: CourseVersionSummary[] }).versions; }
export async function getCourseVersion(accessToken: string, courseId: string, versionId: string): Promise<CourseVersion> { const response = await fetch(apiUrl(`/courses/${encodeURIComponent(courseId)}/versions/${encodeURIComponent(versionId)}`), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取该版本内容"); return await response.json() as CourseVersion; }
export async function restoreCourseVersion(accessToken: string, courseId: string, versionId: string): Promise<ManagedCourse> { return await platformRequest<ManagedCourse>(`/courses/${encodeURIComponent(courseId)}/versions/${encodeURIComponent(versionId)}/restore`, accessToken, {}); }
export async function archiveCourse(accessToken: string, courseId: string): Promise<ManagedCourse> { return await platformRequest<ManagedCourse>(`/courses/${encodeURIComponent(courseId)}/archive`, accessToken, {}); }
export async function unarchiveCourse(accessToken: string, courseId: string): Promise<ManagedCourse> { return await platformRequest<ManagedCourse>(`/courses/${encodeURIComponent(courseId)}/unarchive`, accessToken, {}); }
export async function listCourseReviewQueue(accessToken: string): Promise<ManagedCourse[]> { const response = await fetch(apiUrl("/courses/admin/review"), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取待审核课程"); return (await response.json() as { courses: ManagedCourse[] }).courses; }
export async function reviewCourse(accessToken: string, courseId: string, action: "approve" | "reject", note: string): Promise<ManagedCourse> { return await platformRequest<ManagedCourse>(`/courses/${encodeURIComponent(courseId)}/review/${action}`, accessToken, { note }); }
export interface CourseLesson { lessonId: string; courseId: string; title: string; sortOrder: number; content: string; required: boolean; }
export async function listCourseLessons(accessToken: string, courseId: string): Promise<CourseLesson[]> { const response = await fetch(apiUrl(`/courses/${encodeURIComponent(courseId)}/lessons`), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取课程课时"); return (await response.json() as { lessons: CourseLesson[] }).lessons; }
export async function deleteCourse(accessToken: string, courseId: string): Promise<void> { const response = await fetch(apiUrl(`/courses/${encodeURIComponent(courseId)}`), { method: "DELETE", headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("删除课程失败"); }
export async function replaceCourseMaterial(accessToken: string, materialId: string, file: File): Promise<CourseMaterial> {
  const body = new FormData();
  body.append("file", file);
  const response = await fetch(apiUrl(`/courses/materials/${encodeURIComponent(materialId)}`), { method: "PUT", headers: { Authorization: `Bearer ${accessToken}` }, body });
  if (!response.ok) {
    const payload = await response.json().catch(() => null) as { detail?: string } | null;
    throw new Error(payload?.detail ?? "课件替换失败，请确认文件类型与大小。");
  }
  return await response.json() as CourseMaterial;
}
export async function deleteCourseMaterial(accessToken: string, materialId: string): Promise<void> { const response = await fetch(apiUrl(`/courses/materials/${encodeURIComponent(materialId)}`), { method: "DELETE", headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("删除课件失败"); }

export interface LearningProgress { studentId: string; courseId: string; percent: number; completed: boolean; lastBlockIndex: number; updatedAt: string; }
export interface HomeworkSubmission { submissionId: string; studentId: string; courseId: string; content: string; status: "submitted" | "reviewed" | "rejected"; teacherFeedback: string; submittedAt: string; reviewedAt: string; assetId?: string; assetVersion?: string; assetOutdated?: boolean; }
export async function upsertLearningProgress(accessToken: string, courseId: string, progress: { percent: number; completed: boolean; lastBlockIndex: number }): Promise<LearningProgress> { return await platformRequest<LearningProgress>(`/learning/progress/${encodeURIComponent(courseId)}`, accessToken, progress, "PUT"); }
export async function listMyLearningProgress(accessToken: string): Promise<LearningProgress[]> { const response = await fetch(apiUrl("/learning/me/progress"), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取学习进度"); return (await response.json() as { progress: LearningProgress[] }).progress; }
export async function submitHomework(accessToken: string, courseId: string, content: string, assetId?: string): Promise<HomeworkSubmission> { return await platformRequest<HomeworkSubmission>(`/learning/courses/${encodeURIComponent(courseId)}/submissions`, accessToken, { content, ...(assetId ? { assetId } : {}) }); }
export async function listMyHomework(accessToken: string): Promise<HomeworkSubmission[]> { const response = await fetch(apiUrl("/learning/me/submissions"), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取作业"); return (await response.json() as { submissions: HomeworkSubmission[] }).submissions; }
export async function listCourseLearningProgress(accessToken: string, courseId: string): Promise<LearningProgress[]> { const response = await fetch(apiUrl(`/learning/courses/${encodeURIComponent(courseId)}/progress`), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取课程进度"); return (await response.json() as { progress: LearningProgress[] }).progress; }
export async function listCourseHomework(accessToken: string, courseId: string): Promise<HomeworkSubmission[]> { const response = await fetch(apiUrl(`/learning/courses/${encodeURIComponent(courseId)}/submissions`), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取作业提交"); return (await response.json() as { submissions: HomeworkSubmission[] }).submissions; }
export async function annotateHomework(accessToken: string, submissionId: string, feedback: string, status: "reviewed" | "rejected" = "reviewed"): Promise<HomeworkSubmission> { return await platformRequest<HomeworkSubmission>(`/learning/submissions/${encodeURIComponent(submissionId)}/annotate`, accessToken, { feedback, status }); }

export interface ClassroomStudent { studentId: string; activeFeature: string; taskState: string; lessonStep: number; helpNeeded: boolean; assistanceGranted: boolean; }
export interface ManagedClassroom { classId: string; state: "open" | "paused" | "closed"; teacherCount: number; onlineStudents: number; helpNeeded: number; }
export interface ClassroomSchedule { startDate: string; endDate: string; weekdays: number[]; dailyWindows: { start: string; end: string }[]; holidayExceptions?: string[]; }
export async function classroomRequest<T>(path: string, accessToken: string, method = "POST", body?: object): Promise<T> {
  const response = await fetch(apiUrl(path), { method, headers: { "Content-Type": "application/json", Authorization: `Bearer ${accessToken}` }, ...(body ? { body: JSON.stringify(body) } : {}) });
  if (!response.ok) throw new Error("课堂操作失败");
  return await response.json() as T;
}
export async function listClassroomStudents(accessToken: string, classId: string): Promise<ClassroomStudent[]> { return (await classroomRequest<{ students: ClassroomStudent[] }>(`/classrooms/${encodeURIComponent(classId)}/students`, accessToken, "GET")).students; }
export interface StudentView { classId: string; studentId: string; mode: string; readOnly: boolean; activeFeature: string; taskState: string; lessonStep: number; helpNeeded: boolean; }
export async function getStudentClassroomView(accessToken: string, classId: string, studentId: string): Promise<StudentView> { return await classroomRequest<StudentView>(`/classrooms/${encodeURIComponent(classId)}/students/${encodeURIComponent(studentId)}/view`, accessToken, "GET"); }
export async function assistStudent(accessToken: string, classId: string, studentId: string): Promise<void> { await classroomRequest(`/classrooms/${encodeURIComponent(classId)}/assistance`, accessToken, "POST", { studentId }); }
export async function listClassrooms(accessToken: string): Promise<ManagedClassroom[]> { return (await classroomRequest<{ classrooms: ManagedClassroom[] }>("/classrooms", accessToken, "GET")).classrooms; }
export async function createClassroom(accessToken: string, classId: string): Promise<{ classId: string; state: string }> { return await classroomRequest<{ classId: string; state: string }>("/classrooms", accessToken, "POST", { classId }); }
export async function setClassroomState(accessToken: string, classId: string, state: "open" | "paused" | "closed"): Promise<void> { await classroomRequest(`/classrooms/${encodeURIComponent(classId)}/${state === "closed" ? "close" : state === "open" ? "open" : "pause"}`, accessToken); }
export async function assignClassroomTeachers(accessToken: string, classId: string, teacherIds: string[]): Promise<void> { await classroomRequest(`/classrooms/${encodeURIComponent(classId)}/teachers`, accessToken, "PUT", { teacherIds }); }
export async function getClassroom(accessToken: string, classId: string): Promise<{ classId: string; state: string; schedule: ClassroomSchedule | null }> { return await classroomRequest(`/classrooms/${encodeURIComponent(classId)}`, accessToken, "GET"); }
export async function saveClassroomSchedule(accessToken: string, classId: string, schedule: ClassroomSchedule): Promise<void> { await classroomRequest(`/classrooms/${encodeURIComponent(classId)}/schedule`, accessToken, "PUT", schedule); }

// 班级成员与任教关系：对应后端 apps/api/app/classrooms/routes.py 的生命周期接口。
export type TeacherAssignmentRole = "lead" | "assistant" | "substitute";
export interface TeacherAssignmentDetail { teacherId: string; role: TeacherAssignmentRole; validFrom: string | null; validUntil: string | null; }
export interface TeacherAssignmentDraft { teacherId: string; role: TeacherAssignmentRole; validFrom?: string | null; validUntil?: string | null; }
export interface ClassroomEnrollmentResult { studentId: string; classId: string; previousClassId: string | null; joinedAt: string; }
export interface StudentMembership { classId: string; active: boolean; joinedAt: string; leftAt: string | null; reason: string; }

/** 与 classroomRequest 相同，但把后端 422 / 404 的 detail 透传出来，供表单展示具体错误。 */
async function classroomDetailRequest<T>(path: string, accessToken: string, method: string, body?: object): Promise<T> {
  const response = await fetch(apiUrl(path), { method, headers: { "Content-Type": "application/json", Authorization: `Bearer ${accessToken}` }, ...(body ? { body: JSON.stringify(body) } : {}) });
  if (!response.ok) {
    const payload = await response.json().catch(() => null) as { detail?: string } | null;
    throw new Error(payload?.detail ?? "课堂操作失败");
  }
  return await response.json() as T;
}

/** POST /classrooms/{id}/members：入班与转班同一入口，previousClassId 非空表示由原班转入。 */
export async function enrollClassroomStudent(accessToken: string, classId: string, studentId: string, reason = ""): Promise<ClassroomEnrollmentResult> {
  return await classroomDetailRequest<ClassroomEnrollmentResult>(`/classrooms/${encodeURIComponent(classId)}/members`, accessToken, "POST", { studentId, reason });
}
export interface ClassroomWithdrawalResult { studentId: string; classId: string; previousClassId: string; withdrawnAt: string; reason: string; membershipClosed: boolean; }
/** POST /classrooms/{id}/members/{studentId}/withdraw：退班同时清掉成员关系与账号上的班级；membershipClosed=false 表示存量学生只有账号班级、历史里本来就没记录。 */
export async function withdrawClassroomStudent(accessToken: string, classId: string, studentId: string, reason = ""): Promise<ClassroomWithdrawalResult> {
  return await classroomDetailRequest<ClassroomWithdrawalResult>(`/classrooms/${encodeURIComponent(classId)}/members/${encodeURIComponent(studentId)}/withdraw`, accessToken, "POST", { reason });
}
/** GET /classrooms/{id}/staff：读取当前生效的任教关系（主讲 / 助教 / 代课及有效期）。 */
export async function listClassroomStaff(accessToken: string, classId: string): Promise<TeacherAssignmentDetail[]> {
  return (await classroomDetailRequest<{ assignments: TeacherAssignmentDetail[] }>(`/classrooms/${encodeURIComponent(classId)}/staff`, accessToken, "GET")).assignments;
}
/** PUT /classrooms/{id}/staff：全量替换该班任教关系，后端校验 role 与 validUntil > validFrom。 */
export async function updateClassroomStaff(accessToken: string, classId: string, assignments: TeacherAssignmentDraft[]): Promise<TeacherAssignmentDetail[]> {
  return (await classroomDetailRequest<{ classId: string; assignments: TeacherAssignmentDetail[] }>(`/classrooms/${encodeURIComponent(classId)}/staff`, accessToken, "PUT", { assignments })).assignments;
}
/** GET /classrooms/students/{id}/memberships：学生班级成员历史（含 joinedAt / leftAt / reason）。 */
export async function listStudentMemberships(accessToken: string, studentId: string): Promise<StudentMembership[]> {
  return (await classroomDetailRequest<{ memberships: StudentMembership[] }>(`/classrooms/students/${encodeURIComponent(studentId)}/memberships`, accessToken, "GET")).memberships;
}
export interface OrganizationSettings { displayName: string; studentHomeEnabled: boolean; maintenanceMessage: string; showcaseColumns: number; showcaseRows: number; showcaseSort: "featured" | "newest" | "popular"; showcaseKind: "all" | "webpage" | "image" | "music" | "video"; videoDurationSeconds: 5 | 10; }
export interface StudentAccess { enabled: boolean; displayName: string; maintenanceMessage: string; showcaseColumns: number; showcaseRows: number; showcaseSort: "featured" | "newest" | "popular"; showcaseKind: "all" | "webpage" | "image" | "music" | "video"; videoDurationSeconds: 5 | 10; }
export async function getOrganizationSettings(accessToken: string): Promise<OrganizationSettings> { const response = await fetch(apiUrl("/settings"), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取系统设置"); return await response.json() as OrganizationSettings; }
export async function saveOrganizationSettings(accessToken: string, settings: OrganizationSettings): Promise<OrganizationSettings> { const response = await fetch(apiUrl("/settings"), { method: "PUT", headers: { "Content-Type": "application/json", Authorization: `Bearer ${accessToken}` }, body: JSON.stringify(settings) }); if (!response.ok) throw new Error("保存系统设置失败"); return await response.json() as OrganizationSettings; }
export async function revokeOrganizationSessions(accessToken: string): Promise<number> { const response = await fetch(apiUrl("/settings/security/revoke-sessions"), { method: "POST", headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("强制下线失败"); return (await response.json() as { revoked: number }).revoked; }
export async function getStudentAccess(accessToken: string): Promise<StudentAccess> { const response = await fetch(apiUrl("/settings/student-access"), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new ApiStatusError(response.status, "无法读取学生端状态"); return await response.json() as StudentAccess; }

export function destinationForRole(role: PlatformRole): string {
  if (role === "platform_admin" || role === "organization_admin") return "/admin";
  if (role === "teacher") return "/teacher";
  return "/";
}

export interface LearningReport { studentId: string; completedLessons: string[]; submittedAssignments: string[]; reviewedAssignments: string[]; aiGenerated: boolean; }
export async function myLearningReport(accessToken: string): Promise<LearningReport> { const response = await fetch(apiUrl("/reports/me"), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("成长报告还没有生成，请先完成课程或提交作业。"); return await response.json() as LearningReport; }
export async function getStudentLearningReport(accessToken: string, studentId: string): Promise<LearningReport> { const response = await fetch(apiUrl(`/reports/students/${encodeURIComponent(studentId)}`), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("该学生暂时没有成长报告。"); return await response.json() as LearningReport; }
export async function recordLearningEvent(accessToken: string, eventType: string, label: string): Promise<void> { const response = await fetch(apiUrl("/reports/events"), { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${accessToken}` }, body: JSON.stringify({ eventType, label }) }); if (!response.ok) throw new Error("学习事件记录失败"); }

export interface ModerationPolicy { enabled: boolean; modes: string[]; status: string; blockedTerms: string[]; }
export async function getModerationPolicy(accessToken: string): Promise<ModerationPolicy> { const response = await fetch(apiUrl("/moderation/policy"), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("无法读取安全审核策略"); return await response.json() as ModerationPolicy; }
export async function saveModerationPolicy(accessToken: string, policy: { enabled: boolean; blockedTerms: string[] }): Promise<ModerationPolicy> { const response = await fetch(apiUrl("/moderation/policy"), { method: "PUT", headers: { "Content-Type": "application/json", Authorization: `Bearer ${accessToken}` }, body: JSON.stringify(policy) }); if (!response.ok) throw new Error("保存安全审核策略失败"); return await response.json() as ModerationPolicy; }
export async function checkModerationContent(accessToken: string, content: string, mode = "classroom"): Promise<{ decision: string; mode: string }> {
  const response = await fetch(apiUrl("/moderation/check"), { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${accessToken}` }, body: JSON.stringify({ content, mode }) });
  // 后端用 422 表达「命中策略」，与参数校验（pydantic 返回 detail 数组）共用一个状态码。
  if (response.status === 422) {
    const payload = await response.json().catch(() => null) as { detail?: unknown } | null;
    if (Array.isArray(payload?.detail)) throw new Error("检测参数不合规（内容可能超长或模式不正确），未能完成检测。");
    return { decision: "blocked", mode };
  }
  // 检测失败 ≠ 命中策略。原先把任何非 2xx 都当 blocked 返回，
  // 会话过期（401）或服务出错（5xx）会被显示成「已拦截」，
  // 管理员据此误判黑名单有效，实际上一句都没拦。
  if (!response.ok) {
    if (response.status === 401) throw new Error("登录状态已失效，请重新登录后再检测。");
    const payload = await response.json().catch(() => null) as { detail?: string } | null;
    throw new Error(payload?.detail ?? `检测接口返回 ${response.status}，未能完成检测。`);
  }
  return await response.json() as { decision: string; mode: string };
}

export interface AgentReadiness { mode: "gateway" | "agentscope"; ready: boolean; reason: string; mcpServers: string[]; checks: { id: string; ready: boolean; detail: string }[]; }
export async function agentReadiness(): Promise<AgentReadiness> { const response = await fetch(apiUrl("/health/agents")); if (!response.ok) throw new Error("无法读取智能体运行时状态"); return await response.json() as AgentReadiness; }
export async function mediaWorkerReadiness(): Promise<{ workerReady: boolean; reason?: string }> { const response = await fetch(apiUrl("/health/media-worker")); if (!response.ok) return { workerReady: false, reason: "生成队列未配置" }; return await response.json() as { workerReady: boolean; reason?: string }; }
export interface DeadLetterJob { jobId: string; kind: string; state: string; error: string | null; attempts: number; }
export async function listDeadLetters(accessToken: string): Promise<DeadLetterJob[]> { const response = await fetch(apiUrl("/media/jobs/operations/dead-letters"), { headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) return []; return (await response.json() as { jobs: DeadLetterJob[] }).jobs; }
export async function retryDeadLetter(accessToken: string, jobId: string): Promise<void> { const response = await fetch(apiUrl(`/media/jobs/operations/dead-letters/${encodeURIComponent(jobId)}/retry`), { method: "POST", headers: { Authorization: `Bearer ${accessToken}` } }); if (!response.ok) throw new Error("重试失败任务失败"); }
