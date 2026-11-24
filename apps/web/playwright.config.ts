import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 2 : 0,
  workers: process.env.CI ? 1 : undefined,
  reporter: process.env.CI ? [["html", { open: "never" }], ["list"]] : "list",
  use: { baseURL: process.env.PLAYWRIGHT_BASE_URL ?? "http://127.0.0.1:3000", trace: "retain-on-failure", screenshot: "only-on-failure" },
  projects: [
    { name: "chromium", use: { ...devices["Desktop Chrome"] } },
    {
      // Safari 内核：验证 CSS 解析与内核差异（dvh / overflow:clip / -webkit- 前缀 / flex 最小尺寸）。
      // 边界：Playwright 的 WebKit 是桌面内核，没有动态地址栏，复现不了 iOS「100vh 超出可视区」，
      // 那类问题只能在真机上看。这里不当它作数。
      // 只跑布局与视觉相关的用例，避免 CI 时间翻倍。
      // 刻意排除 admin-visual-regression：它是像素基线比对，Safari 与 Chrome 的字体渲染不同，跨内核必然误报。
      name: "webkit",
      use: { ...devices["Desktop Safari"] },
      testMatch: /(student-navigation|creative-completion)\.spec\.ts/,
    },
  ],
  webServer: process.env.PLAYWRIGHT_BASE_URL ? undefined : { command: "pnpm dev", url: "http://127.0.0.1:3000", reuseExistingServer: !process.env.CI, timeout: 60_000 },
});
