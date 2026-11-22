# 前端 UI 审查 · 2026-11-22

对 44 个页面在 1440×900 与 390×844 两档宽度、本地真实数据下做的视觉审查。

## 目录

| 路径 | 内容 |
|---|---|
| `index.html` | **审查报告正文**，双击即开（离线，无外链依赖） |
| `shots/` | 截图证据。`ev-*` 是局部放大图，其余是整页截图 |
| `tools/screenshot-audit.mjs` | 复跑脚本（Playwright）。前置条件写在文件头 |
| `tools/audit-report.json` | 88 条原始指标：每页字号、点击区、溢出、404、控制台报错 |

## 复跑

```bash
# 1. 起 API（用库副本，别动 var/platform.db）
PYTHONPATH=<repo> PLATFORM_DB_PATH=/tmp/review-platform.db \
  uv run --project apps/api python -m uvicorn apps.api.app.main:app --host 127.0.0.1 --port 8000

# 2. 起前端（Turbopack，普通 next dev 会撞 sandbox 删除保护）
cd apps/web && corepack pnpm exec next dev --turbopack

# 3. 跑脚本
cd apps/web && node ../../docs/reviews/2026-11-22-ui-audit/tools/screenshot-audit.mjs
```

## 关键结论

P0 五项：教师端三套皮肤 + 不可见文字（对比度 1.15–1.18:1）、原生 select 裸露、灵感卡按钮竖排、
根背景 `#08111f` 导致页底黑边、后台表格手机端丢列。

详见 `index.html`。
