# 后台重构说明（Apple HIG 版）

> 落地时间：2026-11-17。目标是把「17 个平铺页面 + 381 条散落样式」收敛成 **5 组 10 项 + 一套 token**。

## 1 为什么重做

审查线上后台（1440×900）得到的量化问题：

| 维度 | 原始状态 |
| --- | --- |
| 配色 | 18 种深蓝、40 种浅底/边色、4 套色系并存；`.admin-shell` 定义 11 次 |
| 层叠 | 552 个 `!important`，后台独占 172 条 |
| 字号 | 11 种（10–38px），`h1` 38px |
| 结构 | 侧栏固定 900px 不随滚动；390px 时 240px 侧栏遮住全部主内容 |
| 列表 | 作品管理 3992px / 166 个按钮；审计 6328px；均无分页 |
| 语义 | 0 个 `<table>`，23 处 div 模拟表格，无 ARIA |

## 2 信息架构：5 组 10 项

| 组 | 项 | 合并自 |
| --- | --- | --- |
| 概览 | 工作台 | `/admin` |
| 用户与班级 | 账号管理 | `users` + `organizations`（学生账号分发） |
| 用户与班级 | 课堂与排课 | `classrooms` |
| 内容 | 作品库 | `showcase` + `assets`（添加作品） |
| 内容 | 课件 | `courses` |
| 内容 | 灵感卡 | `inspiration` |
| AI | AI 能力中心 | `providers` + `quotas` + `jobs` + `operations` |
| AI | 智能体 | `agents` |
| 治理与系统 | 内容安全 | `moderation` + `audit` |
| 治理与系统 | 系统 | `settings` + `polish` |

旧路径保留为 `redirect()`，参数指向合并后的 tab：

```
/admin/assets        → /admin/showcase?tab=import
/admin/quotas        → /admin/providers?tab=quota
/admin/jobs          → /admin/providers?tab=jobs
/admin/operations    → /admin/providers?tab=runtime
/admin/audit         → /admin/moderation?tab=audit
/admin/polish        → /admin/settings?tab=prompts
/admin/organizations → /admin/users?tab=batch
```

`resolveActiveHref()` 同时认旧路径（`legacyAliases`），保证合并后侧栏仍有高亮。

## 3 设计系统

样式全部收在 `apps/web/app/admin/admin-ui.css`，只由 `app/admin/layout.tsx` 引入，不污染学生端。
`globals.css` 里 355 条纯后台规则已删除、26 条混合选择器已拆分（保留 `.teacher-*` 等公共部分）。

### 颜色（Apple 系统色，语义化取值）

```css
--adm-blue: #007aff;         /* 交互、链接、主按钮 */
--adm-green: #248a3d;        /* 通过、已发布 */
--adm-orange: #b25000;       /* 待处理、接近上限 */
--adm-red: #d70015;          /* 破坏性操作 */
--adm-label / -2 / -3;       /* 三级文字灰阶 */
--adm-bg: #f2f2f7;  --adm-surface: #fff;  --adm-sep;
```

### 字号

`caption2 11 / caption1 12 / footnote 13 / subhead 15 / body 17 / title3 20 / title2 24`，`h1` 从 38px 降到 28px。

### 尺寸

`--adm-sidebar: 248px`、`--adm-sidebar-collapsed: 68px`、`--adm-topbar: 60px`。
侧栏 `position: sticky; height: 100dvh`；≤900px 转为抽屉（`aria-expanded` + `.admin-scrim` + Esc 关闭）。

## 4 组件

| 组件 | 位置 | 作用 |
| --- | --- | --- |
| `AdminShell` | `components/admin-shell.tsx` | 外壳、导航、顶栏健康状态 |
| `AdminPageLayout` / `AdminSection` | `components/admin-page-layout.tsx` | 页头 + 卡片骨架 |
| `Tabs` / `Drawer` / `ConfirmDialog` / `PromptDialog` / `useConfirm` / `useAdminToast` / `EmptyState` / `Pagination` | `components/admin-ui-kit.tsx` | 交互件 |
| `DataTable` | `components/data-table.tsx` | 统一列表：`--log-cols` 网格 + 分页（10/20/50）+ 全选半选 + `role=table` |

约定：

- 表单统一用 `.settings-form`（两列网格，≤720px 单列），提交按钮 `justify-self: start`。
- 抽屉正文 `.admin-drawer__body` 是 14px 间距的纵向网格，字段直接写 `<label>`。
- 破坏性操作一律 `ConfirmDialog` + `destructive`，不出现 `window.confirm / prompt`。
- 表格末列若不是「操作」（`key !== "actions"`），`DataTable` 会加 `.admin-log-cell` 取消操作列排版，避免长 ID 被右对齐裁切。

## 5 已修的结构问题

- 侧栏不再随页面滚动露底；窄屏变抽屉。
- 所有长列表进 `DataTable` 分页（作品 50 条、账号 60 条、审计 55 条）。
- 作品编辑从内嵌大表单改成抽屉（17 字段分组，purpose 改多选 checkbox）。
- 账号页 `window.prompt` 全部换成抽屉 / 确认弹窗。
- 审计表格改用 `DataTable`，时间统一 `zh-CN`，对象列拆成两行不裁切。
- 能力中心去掉与「已配置模型」卡片重复的能力 tab。
- 空态文案改为「标题 + 说明」两行居中（此前被 `--log-cols` 切成五列，窄屏挤成竖条）。

## 6 后续可做

原清单三条已于 2026-11-18 全部处理（见第 8～10 节），无遗留项。

## 7 管理员登录页（2026-11-18 补）

`/admin/sign-in` 此前与学生端登录共用 `.auth-*`，保留品牌紫 `#796bf0` 与糖果渐变，和后台的苹果蓝割裂。处理方式是**只加 `.auth-page--admin` 覆盖**，学生端登录页一行未改：

- 右侧面板 `#f2f2f7`，卡片纯白 + 1px separator + 16px 圆角；主按钮改 systemBlue 纯色，去掉 6px 硬投影（原来是可按下沉 3px 的儿童向按钮）
- 左侧插画保留图案，品牌方块、标题强调字从紫色改 systemBlue，chips 与页脚降为中性灰，背景渐变改「浅蓝 → 中性灰」
- 输入框 10px 圆角，focus 用 4px 蓝色光环；错误提示与过期提示换成 `--adm-red` / `--adm-orange` 的 tint
- 窄屏（≤560px）修掉一条旧问题：插画原有 `margin-top:-10px` 会压住副标题最后一行，admin 变体改为下推 12px

覆盖规则写在 `admin-ui.css` 第 12 节，靠 `.auth-page--admin` 前缀提高权重，不改 `globals.css` 里的学生端定义。

## 8 AI 能力中心重写（2026-11-18）

原来 suppliers 标签页同时有「当前生效配置」「已配置模型」「四能力 tab」三套入口在说同一件事，页面 3791px。重写后只保留一条主线：

| 区块 | 结构 | 说明 |
| --- | --- | --- |
| 能力总览 | 4 张 `admin-capability` 卡 | 一卡看一项能力：模型名、服务商、`n / 3 已启用`；点卡即切能力，取代原来的 tab |
| 调用顺序 | `admin-slot` × 3 + `admin-route-note` | 左窄栏，主用 / 备用 / 兜底，选中态蓝框 |
| 配置表单 | `admin-form-panel` + `admin-field-grid` | 右侧宽栏，字段统一 `admin-field`，预设模式字段整行 |
| 调用记录 | `DataTable` | 三指标（调用 / 成功率 / 失败）收进 header，不再单占一个区块 |

逻辑与接口一行未改：preset 填充、模型列表更新、连接测试、保存并测试、删除全部沿用原 handler。

顺带修了三处：`model-*` 旧紫色系规则只剩兼容层兜底、页面高度 3791 → 2548px、能力卡在 1024 宽被压成竖排（1200 以下改两列）。

## 9 班级成员改成抽屉（2026-11-18）

`ClassroomMembersPanel` 从页面内嵌 `AdminSection` 改为 `Drawer`（640px）里的三段：入班 / 转班、任教关系、学生班级成员历史。

- 段标题用 `.admin-drawer__section > h3`（15px），段间 1px 分隔线
- 窄容器里 5 列表格换 `.admin-mini-row`（两行文字 + 右侧操作），比表格好读
- 空态加虚线框，避免两行灰字看着像正文
- 「保存任教关系」在 0 条时禁用，不再是点了才报错

## 10 暗色模式（2026-11-18）

跟随系统 `prefers-color-scheme`，只覆盖 `--adm-*` token，组件不写第二套样式：

| token | 暗色值 |
| --- | --- |
| `--adm-bg` | `#000000` |
| `--adm-surface` | `#1c1c1e` |
| `--adm-surface-2` / `--adm-gray-6` | `#242426` / `#2c2c2e` |
| `--adm-blue` | `#0a84ff`（系统蓝暗色版） |
| 语义色 | green `#30d158` / orange `#ff9f0a` / red `#ff453a` |

除了 token，还清了 globals.css 里三处会把后台染白的 `!important`：

1. `linear-gradient(180deg,#fff,#f8fafc)` 作用在 `.capability-status-grid article` —— 首页能力四宫格暗色下整块发白，删规则并补 `.list-icon` 到 admin-ui.css
2. `.settings-note` 被 `background:#f1f5ff!important` 强制浅蓝 —— 从混合选择器里摘出来，学生端保留浅蓝，后台用 `.admin-shell .settings-note` 中性灰
3. `.capability-status-grid` / `.list-icon` 的糖果色基础规则全部删除，只在后台定义

暗色验收用一个脚本扫 11 个页面里 `rgba` 不透明且三通道 > 200、面积 > 60×20 的块，结果 0 命中；同时补了 `--adm-label-3` 到 0.42、侧栏分组标题 0.55，保证小字对比度。

## 11 窄屏回归（2026-11-18）

重写后 390 宽曾横向溢出 304px，根因是 grid item 的 `min-width: auto` 让 `.admin-tabs` 和 `.admin-section` 被内容撑开。修法：

- `.admin-page-layout` / `.admin-page-layout__body` 显式 `grid-template-columns: minmax(0, 1fr)`
- `.admin-tabs { min-width: 0 }` + 子项 `flex: 0 0 auto`，四能力 tab 靠自身横滚
- `≤560px` 字段单列、下拉+按钮允许换行、能力卡单列

复验 1440 / 1200 / 1024 / 768 / 390 五档 × 11 页，全部 `scrollWidth - innerWidth ≤ 1`。
