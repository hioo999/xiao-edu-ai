import { expect, test, type Page } from "@playwright/test";

/**
 * 后台视觉回归：玻璃皮肤上线后固化下来的两条底线。
 * 1. 任何一页在任何档宽都不能把整页撑出横向滚动条（历史上 toolbar 的 nowrap 干过两次）。
 * 2. 亮/暗必须只靠 <html data-admin-theme> 切换，且刷新后保持。
 *
 * 这里不依赖后端数据：接口 401 时页面仍是完整外壳，正好拿来量布局。
 */

const ROUTES = [
  "/admin",
  "/admin/users?tab=batch",
  "/admin/classrooms",
  "/admin/showcase?tab=import",
  "/admin/courses",
  "/admin/inspiration",
  "/admin/providers?tab=runtime",
  "/admin/providers?tab=quota",
  "/admin/agents",
  "/admin/moderation?tab=audit",
  "/admin/settings?tab=prompts",
];

// 375 是 iPhone SE 一档的老窄屏，768 是 iPad 竖屏；两档都曾把工具栏挤出去过。
const WIDTHS = [1440, 1024, 768, 390, 375];

async function loginAsAdmin(page: Page) {
  await page.addInitScript(() => {
    window.localStorage.setItem("ai-workbench-session", JSON.stringify({
      userId: "admin-e2e",
      organizationId: "org-e2e",
      role: "platform_admin",
      accessToken: "e2e-token",
      expiresAt: "2099-01-01T00:00:00.000Z",
    }));
  });
  // 接口一律断成网络错误，不能让它回 401：`src/session-expiry.ts` 会拦下任何 401，
  // 清会话并整页跳 `/admin/sign-in?expired=1`，外壳直接消失，布局就量不到了。
  // 断网后页面进入「连接异常」态 —— 外壳与表格骨架仍在，正好量布局（本用例不依赖后端数据）。
  await page.route("**/*", (route) => {
    const request = route.request();
    const isApiCall = request.resourceType() === "fetch" || request.resourceType() === "xhr";
    const sameOrigin = new URL(request.url()).origin === new URL(page.url()).origin;
    return isApiCall && !sameOrigin ? route.abort() : route.continue();
  });
}

async function openAdminRoute(page: Page, route: string) {
  await page.goto(route, { waitUntil: "domcontentloaded" });
  await expect(page.locator(".admin-shell")).toBeVisible();
}

test("every admin route fits the viewport at 1440 / 1024 / 768 / 390 / 375", async ({ page }) => {
  test.setTimeout(240_000);
  await loginAsAdmin(page);

  const overflow: string[] = [];
  for (const width of WIDTHS) {
    await page.setViewportSize({ width, height: 900 });
    for (const route of ROUTES) {
      await openAdminRoute(page, route);
      const delta = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      if (delta > 1) overflow.push(`${width}px ${route} +${delta}px`);
    }
  }

  expect(overflow, `以下页面横向溢出：\n${overflow.join("\n")}`).toEqual([]);
});

test("glass skin keeps its shell geometry and theme tokens", async ({ page }) => {
  await loginAsAdmin(page);
  await openAdminRoute(page, "/admin");

  const light = await page.evaluate(() => {
    const shell = getComputedStyle(document.querySelector(".admin-shell") as Element);
    const sidebar = getComputedStyle(document.querySelector(".admin-sidebar") as Element);
    const topbar = getComputedStyle(document.querySelector(".admin-topbar") as Element);
    return {
      theme: document.documentElement.dataset.adminTheme ?? "light",
      padding: shell.paddingTop,
      backgroundAttachment: shell.backgroundAttachment.split(",")[0].trim(),
      hasSkyGradient: shell.backgroundImage.includes("gradient"),
      sidebarRadius: Number.parseFloat(sidebar.borderTopLeftRadius),
      topbarBlur: topbar.backdropFilter || topbar.getPropertyValue("-webkit-backdrop-filter"),
      primary: getComputedStyle(document.querySelector(".admin-primary-button") ?? document.body).backgroundImage,
    };
  });

  // 外壳留白 + 吸顶玻璃：这两个值变了，浮起来的观感就没了
  expect(light.theme).toBe("light");
  expect(light.padding).toBe("18px");
  expect(light.backgroundAttachment).toBe("fixed");
  expect(light.hasSkyGradient).toBe(true);
  expect(light.sidebarRadius).toBeGreaterThan(12);
  expect(light.topbarBlur).toContain("blur");

  await page.getByRole("button", { name: "切换到暗色模式" }).click();
  await page.reload({ waitUntil: "domcontentloaded" });
  await expect(page.locator(".admin-shell")).toBeVisible();

  const dark = await page.evaluate(() => ({
    theme: document.documentElement.dataset.adminTheme,
    saved: window.localStorage.getItem("admin-theme"),
    hasSkyGradient: getComputedStyle(document.querySelector(".admin-shell") as Element).backgroundImage.includes("gradient"),
  }));

  expect(dark.theme).toBe("dark");
  expect(dark.saved).toBe("dark");
  expect(dark.hasSkyGradient).toBe(true);

  await page.getByRole("button", { name: "切换到明亮模式" }).click();
  await expect.poll(async () => page.evaluate(() => document.documentElement.dataset.adminTheme)).toBe("light");
});
