import assert from "node:assert/strict";
import { test } from "node:test";

import { loginPathForRole, shouldRedirectOnExpiry } from "../src/session-expiry.ts";

test("expired sessions land on the login page that matches the role", () => {
  assert.equal(loginPathForRole("platform_admin"), "/admin/sign-in");
  assert.equal(loginPathForRole("organization_admin"), "/admin/sign-in");
  assert.equal(loginPathForRole("teacher"), "/login");
  assert.equal(loginPathForRole("student"), "/login");
  assert.equal(loginPathForRole(null), "/login");
});

test("expiry redirects working pages but never bounces public or login pages", () => {
  assert.equal(shouldRedirectOnExpiry("/workspace/html"), true);
  assert.equal(shouldRedirectOnExpiry("/teacher/classes"), true);
  assert.equal(shouldRedirectOnExpiry("/admin/users"), true);
  assert.equal(shouldRedirectOnExpiry("/"), true);
  assert.equal(shouldRedirectOnExpiry("/login"), false);
  assert.equal(shouldRedirectOnExpiry("/admin/sign-in"), false);
  assert.equal(shouldRedirectOnExpiry("/setup"), false);
  assert.equal(shouldRedirectOnExpiry("/share/abc123"), false);
  assert.equal(shouldRedirectOnExpiry("/play/demo"), false);
  // 前缀必须按路径段匹配，/login-help 不是登录页
  assert.equal(shouldRedirectOnExpiry("/login-help"), true);
  assert.equal(shouldRedirectOnExpiry("/shared-notes"), true);
});
