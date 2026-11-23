# 前端 UI 审查 · 2026-11-22

对 44 个页面在 1440×900 与 390×844 两档宽度、本地真实数据下做的视觉审查，共四轮。
**结论都已落地修复，并用同一套脚本复测**（见 `index.html` 的「修复记录」与各轮章节）。

## 目录

| 路径 | 内容 |
|---|---|
| `index.html` | **报告正文**，双击即开（离线，无外链依赖）。含四轮结论 + 修复记录 |
| `shots/` | 修复前的截图证据。`ev-*` 是局部放大图 |
| `shots/after/` | 修复后的对照截图 |
| `shots/states/` | 条件渲染态（满班课堂 / 有消息的对话 / 分享页）截图 |
| `tools/contrast-probe.mjs` | **共用探针**：按 WCAG 相对亮度找文字对比度不足的元素（计算几何） |
| `tools/layout-metrics.mjs` | **共用探针**：小字号 / 点击区 / 缺 alt / 内容裁切 / 横向溢出 |
| `tools/screenshot-audit.mjs` | 全站布局采样，`ROUTES="/a,/b"` 分批 |
| `tools/contrast-audit.mjs` | 全站对比度扫描（靠 `getComputedStyle` 反推背景，渐变/半透明底标 risky） |
| `tools/pixel-contrast.mjs` | **像素级对比度复核**：截图取色，把 risky 判成 fail / gradient / pass |
| `tools/state-audit.mjs` | 条件渲染态审查（三处本地默认打不开的状态） |
| `tools/keyboard-audit.mjs` | 键盘 / 读屏：无名称控件、焦点可见、对话框语义、正向 tabindex |
| `tools/interactive-audit.mjs` | 交互态：自动点开抽屉/弹窗/tab/筛选后重采 class 与对比度 |
| `tools/hover-audit.mjs` | hover / focus 态对比度 |
| `tools/collect-dom-classes.mjs` | DOM class 全集采集 |
| `tools/prune-dead-css.py` | 按死名单修剪选择器（判定规则写在文件头） |
| `tools/style-fingerprint.mjs` | 视觉指纹 `before`/`after`/`diff`（44 路由 × 全元素 × 23 属性） |
| `tools/seed-review-states.py` | 造数：30 人班级、带消息的对话、分享链接（只写库副本） |

## 复跑

```bash
# 1. 起 API（用库副本，别动 var/platform.db）
PYTHONPATH=<repo> PLATFORM_DB_PATH=/tmp/review-platform.db \
  uv run --project apps/api python -m uvicorn apps.api.app.main:app --host 127.0.0.1 --port 8000

# 2. 起前端（Turbopack，普通 next dev 会撞 sandbox 删除保护）
cd apps/web && corepack pnpm exec next dev --turbopack

# 3. 造条件态数据（幂等）
python3 docs/reviews/2026-11-22-ui-audit/tools/seed-review-states.py

# 4. 跑脚本：脚本目录里带相对 import，所以整份复制到 apps/web 下运行
rsync -a docs/reviews/2026-11-22-ui-audit/tools/ apps/web/.audit-run/
cd apps/web
node .audit-run/screenshot-audit.mjs       # 布局
node .audit-run/contrast-audit.mjs         # 对比度（几何法）
node .audit-run/pixel-contrast.mjs         # 对比度（像素法，慢一倍但能判渐变）
node .audit-run/state-audit.mjs            # 条件渲染态
node .audit-run/keyboard-audit.mjs         # 键盘 / 读屏
```

> 脚本依赖 `@playwright/test`，必须从 `apps/web` 下的副本运行（Node 的 ESM 解析按文件位置找人）。
> 审计期间**不要改源文件**：Turbopack 重编译会把 dev server 打断，后面的路由全 500。

## 结论与结果

P0 五项：教师端三套皮肤 + 不可见文字（对比度 1.15–1.18:1）、原生 select 裸露、灵感卡按钮竖排、
根背景 `#08111f` 导致页底黑边、后台表格手机端丢列。**五项均已修复。**

| 指标 | 修复前 | 修复后 |
|---|---|---|
| 对比度不足（纯色底，几何法） | 335 处 | **0 处** |
| 对比度不足（渐变/半透明底，像素法） | 188 处 | **0 处** |
| 12px 以下文字 | 32 / 44 路由 | **4 / 44**（2 例为 `font-size:0` 误报；第四轮另修 2 处 11px 标签，未全站复测） |
| 32px 以下点击区 | 34 / 44 路由 | **0** |
| 页面级横向溢出 | 0 | 0 |
| 键盘 / 读屏问题 | 未测 | **0 / 44 路由** |

条件是「本地库副本 + 造数」，三处条件态已覆盖：满班 30 人课堂、有历史消息的对话、公开分享落地页。

详见 `index.html`。
