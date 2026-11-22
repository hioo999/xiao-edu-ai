# 前端 UI 审查 · 2026-11-22

对 44 个页面在 1440×900 与 390×844 两档宽度、本地真实数据下做的视觉审查。
**审查结论已在当日全部落地修复，并用同一套脚本复测**（见 `index.html` 的「修复记录」一节）。

## 目录

| 路径 | 内容 |
|---|---|
| `index.html` | **报告正文**，双击即开（离线，无外链依赖）。含审查结论 + 修复记录 |
| `shots/` | 修复前的截图证据。`ev-*` 是局部放大图 |
| `shots/after/` | 修复后的对照截图 |
| `tools/screenshot-audit.mjs` | 布局 / 字号 / 点击区采样脚本（Playwright），前置条件写在文件头 |
| `tools/contrast-audit.mjs` | 对比度扫描脚本，支持 `ROUTES="/a,/b"` 分批 |
| `tools/audit-report.json` | 修复前 88 条原始指标 |
| `tools/audit-report-after.json` | 修复后 92 条原始指标（多出 setup / 分享页） |
| `tools/contrast-report.json` | 修复后对比度明细（44 路由，确定问题 0 处） |

## 复跑

```bash
# 1. 起 API（用库副本，别动 var/platform.db）
PYTHONPATH=<repo> PLATFORM_DB_PATH=/tmp/review-platform.db \
  uv run --project apps/api python -m uvicorn apps.api.app.main:app --host 127.0.0.1 --port 8000

# 2. 起前端（Turbopack，普通 next dev 会撞 sandbox 删除保护）
cd apps/web && corepack pnpm exec next dev --turbopack

# 3. 跑脚本（都在 apps/web 下运行，才能解析 @playwright/test）
cd apps/web && node ../../docs/reviews/2026-11-22-ui-audit/tools/screenshot-audit.mjs
cd apps/web && node ../../docs/reviews/2026-11-22-ui-audit/tools/contrast-audit.mjs
```

## 结论与结果

P0 五项：教师端三套皮肤 + 不可见文字（对比度 1.15–1.18:1）、原生 select 裸露、灵感卡按钮竖排、
根背景 `#08111f` 导致页底黑边、后台表格手机端丢列。**五项均已修复。**

| 指标 | 修复前 | 修复后 |
|---|---|---|
| 对比度不足（纯色底，确定结论） | 335 处 | **0 处** |
| 12px 以下文字 | 32 / 44 路由 | **4 / 44**（2 个为 `font-size:0` 误报） |
| 32px 以下点击区 | 34 / 44 路由 | **0** |
| 页面级横向溢出 | 0 | 0 |

详见 `index.html`。
