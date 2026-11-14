import assert from "node:assert/strict";
import { test } from "node:test";

import { ApiStatusError, apiUrl, createMediaJob, getStudentAccess, isSessionExpiredError, protectedMediaPath, sessionFromLoginResponse, textGenerationFromResponse, uploadCourseMaterial } from "../src/api-client.ts";

test("expired token errors are distinguished from server faults and network failures", () => {
  assert.equal(isSessionExpiredError(new ApiStatusError(401, "authentication required")), true);
  // 403 是"这个角色没权限"，不是失效，不能拿来踢人下线
  assert.equal(isSessionExpiredError(new ApiStatusError(403, "forbidden")), false);
  assert.equal(isSessionExpiredError(new ApiStatusError(500, "internal error")), false);
  assert.equal(isSessionExpiredError(new Error("Failed to fetch")), false);
  assert.equal(isSessionExpiredError(null), false);
});

test("student access probe surfaces the real status so a stale token never looks like maintenance", async () => {
  const original = globalThis.fetch;
  globalThis.fetch = (async () => new Response(JSON.stringify({ detail: "authentication required" }), { status: 401, headers: { "Content-Type": "application/json" } })) as typeof fetch;
  try {
    await assert.rejects(() => getStudentAccess("stale-token"), (error: unknown) => isSessionExpiredError(error));
  } finally {
    globalThis.fetch = original;
  }
});

test("api client builds versioned API URLs without exposing provider keys", () => {
  assert.equal(apiUrl("/auth/login"), "http://127.0.0.1:8000/auth/login");
  assert.equal(apiUrl("/auth/login", "http://localhost:8000"), "http://localhost:8000/auth/login");
  assert.equal(apiUrl("projects/project-001/html/generate", "http://localhost:8000/"), "http://localhost:8000/projects/project-001/html/generate");
});

test("login response becomes a browser-safe platform session", () => {
  const session = sessionFromLoginResponse({
    userId: "student-001",
    organizationId: "org-001",
    role: "student",
    accessToken: "opaque-access-token",
    expiresAt: "2026-09-24T10:00:00+00:00",
  });

  assert.equal(session.role, "student");
  assert.equal(session.accessToken, "opaque-access-token");
  assert.equal("apiKey" in session, false);
});

test("text generation response never contains a provider secret", () => {
  assert.deepEqual(textGenerationFromResponse({ content: "你好", providerId: "platform-deepseek-text", modelId: "deepseek-chat" }), {
    content: "你好", providerId: "platform-deepseek-text", modelId: "deepseek-chat",
  });
});

test("a missing music model surfaces the API's Chinese explanation instead of a generic failure", async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => new Response(
    JSON.stringify({ detail: "AI 音乐暂未开放：管理员还没有配置可用的生成模型，请联系老师。" }),
    { status: 503 },
  );
  try {
    await assert.rejects(
      () => createMediaJob("token", "music", "星星歌", undefined, { title: "星星歌" }),
      /AI 音乐暂未开放.*联系老师/,
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("internal English errors stay hidden behind the generic message", async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => new Response(JSON.stringify({ detail: "internal upstream failure" }), { status: 502 });
  try {
    await assert.rejects(
      () => createMediaJob("token", "music", "星星歌", undefined, { title: "星星歌" }),
      /创作服务暂时不可用/,
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("the existing text-model hint keeps its student wording", async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => new Response(JSON.stringify({ detail: "no text model is configured" }), { status: 503 });
  try {
    await assert.rejects(
      () => createMediaJob("token", "music", "星星歌", undefined, { title: "星星歌" }),
      /老师还没有开启文字模型/,
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("generated assets are recognised as protected media under a relative /api prefix", () => {
  assert.equal(
    protectedMediaPath("/api/generated-assets/job-1.jpeg", "/api"),
    "/generated-assets/job-1.jpeg",
  );
  assert.equal(
    protectedMediaPath("/generated-assets/job-1.jpeg", "/api"),
    "/generated-assets/job-1.jpeg",
  );
  assert.equal(
    protectedMediaPath("/api/works/asset-1/media/preview", "/api"),
    "/works/asset-1/media/preview",
  );
  assert.equal(protectedMediaPath("/api/imported/example.png", "/api"), null);
  assert.equal(protectedMediaPath("//evil.example/generated-assets/x.jpeg", "/api"), null);
  assert.equal(protectedMediaPath("https://evil.example/api/generated-assets/x.jpeg", "/api"), null);
});

test("protected media detection still works with absolute API base URLs", () => {
  assert.equal(
    protectedMediaPath("http://localhost:8000/generated-assets/job-1.jpeg", "http://localhost:8000"),
    "/generated-assets/job-1.jpeg",
  );
  assert.equal(
    protectedMediaPath("http://127.0.0.1:8000/generated-assets/job-1.jpeg", "http://localhost:8000"),
    "/generated-assets/job-1.jpeg",
  );
  assert.equal(
    protectedMediaPath(
      "https://shaoer.seaai.com.cn/api/generated-assets/job-1.jpeg",
      "https://shaoer.seaai.com.cn/api",
    ),
    "/generated-assets/job-1.jpeg",
  );
  assert.equal(
    protectedMediaPath("https://other.example/generated-assets/job-1.jpeg", "http://localhost:8000"),
    null,
  );
});

test("course material upload sends the selected lesson to the API", async () => {
  const originalFetch = globalThis.fetch;
  let requestedUrl = "";
  globalThis.fetch = async (input) => {
    requestedUrl = String(input);
    return new Response(JSON.stringify({ materialId: "material-1", lessonId: "lesson-2" }), { status: 200 });
  };
  try {
    await uploadCourseMaterial("token", "course-1", new File(["%PDF-1.7"], "课件.pdf", { type: "application/pdf" }), "lesson-2");
    assert.match(requestedUrl, /courses\/course-1\/materials\?lessonId=lesson-2$/);
  } finally {
    globalThis.fetch = originalFetch;
  }
});
