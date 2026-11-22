# 后台重构说明（玻璃皮肤版）

> 落地时间：2026-11-17 起，2026-11-19 换肤收尾。目标是把「17 个平铺页面 + 381 条散落样式」收敛成 **5 组 10 项 + 一套 token**。
>
> **当前状态：主线已收尾**。第 13 节待办表全部关闭，第 14 节皮肤落地，第 15 节补掉最后两件运维缺口（自助改密 + 视觉回归入库）。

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

## 10 暗色模式（2026-11-18，2026-11-19 改为手动开关）

2026-11-19 起**默认明亮，不再跟随系统**。切换方式见第 12 节；下面列出的暗色 token 取值保持不变，触发条件从 `@media (prefers-color-scheme: dark)` 改为 `:root[data-admin-theme="dark"]`。只覆盖 `--adm-*` token，组件不写第二套样式：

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

## 12 主题开关：默认明亮（2026-11-19）

原来暗色跟随系统，用户机器是暗色时后台一进来就是黑的。现在改成显式选择：

- `components/admin-theme.tsx`：模块级 store + `useSyncExternalStore`，默认 `light`，选择写 `localStorage["admin-theme"]`；`AdminThemeProvider` 挂在 `app/admin/layout.tsx` 上，把 `<html data-admin-theme="light|dark">` 写进去，登录页和会话检查页也吃到同一份设置。
- 顶栏开关 `admin-theme-toggle`：亮色时显示「暗色 / 月亮」，暗色时显示「明亮 / 太阳」；有 `aria-label` 与 `title`，≤560px 只留图标。
- `admin-ui.css` 第 15 节把暗色规则从 `@media (prefers-color-scheme: dark)` 换成 `:root[data-admin-theme="dark"]`，并补 `color-scheme: dark` 覆盖，避免原生滚动条/输入框仍是亮色。
- 清理属性放在 Provider 卸载时（`delete document.documentElement.dataset.adminTheme`），离开 `/admin` 段不会给学生端留暗色标记。
- 测试：`tests/admin-ui.test.ts` 断言默认 light、显式开关、无 `@media (prefers-color-scheme: dark)`。

## 13 下一批待办（2026-11-19 审计）

路由层、导航层、设计 token 层已经收口，剩下的都集中在「合并进 tab 但没重写的旧面板」：

| 优先级 | 位置 | 现状 | 建议 |
| --- | --- | --- | --- |
| P0 | `providers/page.tsx:327-329` 的 quota / jobs / runtime | 三个 tab 整页嵌 `QuotasPanel` / `JobsPanel` / `OperationsPanel`，靠 `.admin-embedded` 隐藏二级页头（CSS 1693-1706） | 拆掉嵌套 `AdminPageLayout`，改写为 `AdminSection` + `DataTable` + `Drawer` |
| P0 | `showcase/page.tsx:203` 的 import | `AssetsImportPanel` 仍全量使用 `assets/assets.module.css`（`styles.thumb` / `statsBar` / `batchBar` / `jobBar` / `workCell` 等） | 迁到 `admin-ui.css` token，删 CSS Module，顺带验暗色 |
| P0 | `quotas-panel.tsx:49,281,374,378,387` | 内联写死 `#1f8a4c` / `#475569` / `#94a3b8` | 改 `var(--adm-green)` / `var(--adm-label-2)` 等语义色 |
| P1 | `moderation/page.tsx:65` 的 audit | 嵌 `AuditPanel`，虽已用 `DataTable`，仍是嵌套页头 | 去嵌套，并入父页骨架 |
| P1 | `users/page.tsx:197` 的 batch、`settings/page.tsx:72` 的 prompts | 分别嵌 `OrganizationsPanel` / `PromptPanel`（即 polish-panel），后者用 `polish-policy-card` 自定义类 | 统一到 `admin-field-grid` / `admin-form-panel` |
| P1 | `jobs-panel.tsx` | `job-status-strip` 自定义指标条 + 无 `DataTable` 的任务列表 | 改 `admin-metrics` + `DataTable` |
| P2 | 测试 | 166 条静态断言全过，但无主题切换/暗色的可视化回归 | 补 Playwright：亮暗各截 11 页，扫浅底块与横向溢出 |

旧路径（`assets` / `audit` / `jobs` / `operations` / `organizations` / `polish` / `quotas`）已确认全是 `redirect()`，不需要再动。

补审计发现的四处「不是样式、是功能」问题，优先级高于上表 P1：

| 优先级 | 位置 | 问题 |
| --- | --- | --- |
| P0 | `classrooms/page.tsx:36,118,309-315` | 星期复选框用 `index`（0=周一），初值与回显却用 `[1,2,3,4,5]`（后端 0~6 的 Python weekday）。结果默认勾中「周二～周六」，周一漏排；保存值也错位。 |
| P0 | `e2e/admin-teacher-flows.spec.ts:21-34` | 三条断言已失效：`账号目录`/`安全审核` 不再是 h1，`/admin/operations` 已 302 到 `providers?tab=runtime`，标题「系统运维」还被 `.admin-embedded` 隐藏。E2E 套件实际会红。 |
| P1 | `moderation/page.tsx:45-53` | `catch { setTestResult("已拦截：内容命中安全策略。") }`——网络错误/服务异常一律伪装成「命中策略」，误判。应区分请求失败与真实决策。 |
| P1 | `operations-panel.tsx:61`、`quotas-panel.tsx:436` 等 | `log-success` / `log-warning` 类名在 `admin-ui.css` 里没有定义，状态色实际靠浏览器默认，明/暗两套都不可控。统一改 `admin-status--ok/warn` 或补 token 规则。 |

第 10 节「跟随系统」与第 12 节「默认明亮」的文档冲突已在本次一并改正。

### 13.1 同批完工记录（2026-11-19）

上表与四条功能问题已全部处理：

- 两条 P0 功能：`classrooms/page.tsx` 星期统一 0=周一（默认 `[0,1,2,3,4]`）；E2E 改指 `账号管理` / `内容安全` / `providers?tab=runtime` + `运行保障` / `保存资料`，并新增 4 条静态断言防回退。
- 七个面板全部去掉 `AdminPageLayout`，改成父页 `.admin-embedded` 网格里的 `AdminSection`；`.admin-embedded` 自己承担 16px 间距，不再靠隐藏二级页头。
- `assets.module.css` 已从 `assets-panel.tsx` 移除，缩略图/统计条/批量条/任务条/作品表全走 token；`assets` 目录里的旧 CSS Module 只剩文件，不再被引用。
- `jobs` / `operations` / `organizations` / `polish` / `audit` / `quotas` 的 div 表格全进 `DataTable`（含分页、空态、ARIA）；`job-status-strip` / `account-health-strip` 改 `admin-metrics`，`polish-policy-*` 改 `admin-form-panel` / `admin-field-grid`。
- 额度页硬编码色全换语义 token；`log-success` / `log-warning` 补成 `--adm-green` / `--adm-orange` 的规则；内容安全检测失败改为显示真实错误，不再伪装成「命中策略」。
- 账号页「批量启用 / 批量停用 / 批量设置有效期」从「选中后才出现」改成常驻 toolbar、未选中时 disabled，避免按钮闪烁，E2E 也能直接找到。
- 验证：`tsc --noEmit` 干净；前端测试 **169/169**；真实 Chrome 跑 `e2e/admin-teacher-flows.spec.ts` **9/9**；生产构建通过。
- 浏览器复核：初始 `data-admin-theme=light`、背景 `rgb(242,242,247)`；切暗后 `dark` / `rgb(0,0,0)`，刷新仍为 dark，再切回 light；8 条后台路由 × 1440/1024/390 三档 `scrollWidth - innerWidth` 全部 ≤1。本地无 API 时的 255 条 CORS 报错属预期（E2E 已 mock 接口），非前端异常。
- 中途发现并修掉一处新溢出：作品导入页筛选组在 1024/390 把页面撑宽 165/215px，原因是 `.admin-toolbar-group` 强制 `nowrap`；内嵌面板改为可换行并限定 `min-width:0` 后归零。

## 14 玻璃皮肤（2026-11-19 定稿）

参考图给的是「浅蓝天空 + 暖米 + 森林绿 + 玻璃卡片」的金融仪表盘语言。落地时只换皮肤，不动结构：5 组 10 项导航、路由、业务流程、组件 API 全部保持原样。

### 14.1 token 层改了什么

`admin-ui.css` 顶部 `:root` 是唯一来源，本轮换值不换名（上万处选择器继续用 `--adm-blue` 等旧名）：

| 变量 | 旧值 | 新值 | 用途 |
| --- | --- | --- | --- |
| `--adm-blue` | `#007AFF` | `#1F4D3A` | 主 CTA、选中态、链接、focus ring（变量名沿用，值改森林绿） |
| `--adm-blue-hover` | `#0066D6` | `#163A2B` | 主按钮悬停 |
| `--adm-green` | `#248A3D` | `#2F6A50` | 成功/在线 |
| `--adm-orange` | `#B25000` | `#A2603F` | 警告（暖陶土） |
| `--adm-red` | `#D70015` | `#B4453F` | 危险/停用（砖红） |
| `--adm-label` | `#000000` | `#1C2A24` | 正文（带绿的近黑，不用纯黑） |
| `--adm-surface` | `#FFFFFF` | `rgba(255,255,255,.76)` | 卡片/控件底（半透，才有玻璃感） |
| `--adm-r-lg / xl` | 12 / 16 | 18 / 22 | 卡片与浮层圆角 |
| `--adm-gutter` | — | `18px` | 外壳留白，外壳、侧栏、顶栏共用 |

新增玻璃三件套与底色：`--adm-glass`（面）、`--adm-glass-stroke`（白边）、`--adm-glass-blur`（糊）、`--adm-glass-shadow(-sm)`、`--adm-sky`（天空→雾→暖米的固定渐变）。

### 14.2 外壳布局

- `.admin-shell`：`padding: var(--adm-gutter)` + `gap`，底色是**固定**（`background-attachment: fixed`）的天空渐变 + 三层 radial 光。不写 `background-size: cover`——多图层 cover 会把 radial 的像素尺寸拉变形。
- `.admin-sidebar`：`position: sticky; top: gutter; height: calc(100dvh - gutter*2)`，整列玻璃圆角卡；≤900px 转抽屉时改 `border-radius: 0 22px 22px 0`、`height: 100dvh`。
- `.admin-topbar`：玻璃胶囊，`top: gutter` 吸顶；上方那条 gutter 缝隙用 `::before`（同款 backdrop-filter + mask 渐变）盖住，避免内容从缝里穿出来。
- `.admin-content`：`padding: 2px 6px 24px`（外壳已经承担留白，这里只做微调）。
- `.admin-main` 用 `gap` 隔开顶栏与内容，不再靠内容 padding-top。

### 14.3 组件映射

| 组件 | 做法 |
| --- | --- |
| 导航项 | 透明 → 悬停半透明白 → 选中「白色实心胶囊 + 森林绿字 + 轻投影」 |
| 卡片 `.admin-section` / `.admin-panel` / `.admin-metrics article` | `--adm-glass` + 白边 + `blur(16px)` |
| 表格 `.admin-log-table` | 表体 `rgba(255,255,255,.52)`、表头 `.4`、行悬停 `.55`；**表格保持接近不透明，长文本可读优先** |
| 按钮 | 主按钮 `linear-gradient(150deg,#2B5C45,#1F4D3A)` + 绿投影；次按钮半透明白 + 白边 |
| Tabs | 从下划线 tab 改成玻璃分段控件，选中是实心绿药丸 |
| 抽屉 / 确认框 / Toast | 高不透明度玻璃（.92~.96），必须盖住背景内容，不做过度透明 |
| 输入框 | `rgba(255,255,255,.72)` + `rgba(60,80,70,.16)` 描边 + 12px 圆角 |
| 登录页 | 品牌方块与 CTA 跟随森林绿，右栏补两层柔光，卡片改玻璃白 |

### 14.4 暗色

暗色不是第二套样式，只是把同一批 token 翻一遍：玻璃换深色渐变（`rgba(44,52,48,.9)`）、底色换深海到墨绿的 `--adm-sky`。**亮色专属的白色半透明（按钮底、表格底、tab 轨道、输入框）在 `:root[data-admin-theme="dark"]` 末尾逐块覆盖**，因为它们是字面量而非 token。

### 14.5 验证口径

- `tsc --noEmit` 干净；前端测试 169/169；`e2e/admin-teacher-flows.spec.ts` 9/9（冷启动首次会因 dev 编译 30s 超时，热跑通过）。
- 溢出：11 条后台路由 × 1440/1024/768/390 四档，`scrollWidth - innerWidth` 全部 ≤1。
- 主题：默认 `light`、切暗、刷新保持、再切回；`backdrop-filter` 实际生效（`saturate(1.8) blur(18px)`）。
- 本地预览走真实数据：本地 API + `next dev`，浏览器跨域靠 Playwright `route.fetch` 补 CORS 头（等价线上 nginx `/api` 反代），不是 mock 假数据。
- 依赖 `backdrop-filter`：Safari 需 `-webkit-` 前缀（已写）；不支持时降级为半透明纯色，仍是可读的浅底。

## 15 收尾两件（2026-11-19 夜）

第 13 节把「结构 + 组件 + 皮肤」做完了，但留了两个**不是视觉问题**的缺口，这轮补掉。

### 15.1 平台管理员自助改密

**问题**：线上唯一的 `platform_admin` 改不了自己的密码。

- `/organizations/{org}/staff/{username}/reset-password` 里 `validate_change()` 明确拒绝两种情况：目标是 `platform_admin`、目标是操作者自己。所以管理页对平台管理员根本没有「改密」按钮。
- `AuthService._users` 是**进程内缓存**，直接改库不会生效 —— 实测 `update platform_users set password_hash` 后旧密码仍能登录，必须重启 api 进程重新 `_load_users()` 才认。这等于每次改密都要安排一次重启。

**做法**：新增本人自助通道，不放开 `validate_change`。

| 层 | 改动 |
| --- | --- |
| `auth/service.py` | `change_password(user_id, current, new)`：先 `verify_password` 校验当前密码，新旧相同直接拒绝，再走既有的 `reset_password()`（顺带 `delete from access_sessions where user_id`，吊销该账号全部会话） |
| `auth/routes.py` | `POST /auth/password`，body `{currentPassword, newPassword}`，`newPassword` 至少 8 位；错误码 400 / 401 / 404 / 422 分别对应「当前密码不对」「未登录」「账号不存在」「新密码太短」 |
| `src/api-client.ts` | `changePassword()`：只把 400 的中文 detail 透给用户，401 提示重新登录，其它一律「修改密码失败，请稍后再试」—— 不把 FastAPI 的英文 `Not Found` 甩给用户 |
| `admin-shell.tsx` | 顶栏「平台管理员 · xxx」本身变成按钮，点开 440px 抽屉：当前密码 / 新密码 / 确认新密码 + 行内错误；成功后提示「正在退出」，1.4s 后清本地登录态回登录页（因为服务端已经吊销了所有会话，留着也调不通） |
| 窄屏 | ≤900px 顶栏原本隐藏用户名，这里退化成一个「改密」文字按钮，避免手机端没有入口 |

**测试**：`apps/api/tests/auth/test_password_change.py` 四条 —— 改密后旧密码失效/新密码可用/旧 token 401、当前密码错误不落库、新旧相同被拒、未登录 401 + 少于 8 位 422。

### 15.2 视觉回归入库

第 13 节 P2 只写了「补 Playwright」，当时是一次性脚本（截图 + 量 `scrollWidth`），没进仓库，下次改样式还得重来。现在固化成 `apps/web/e2e/admin-visual-regression.spec.ts`：

1. **溢出**：11 条后台路由 × 1440 / 1024 / 390 三档，`documentElement.scrollWidth - innerWidth ≤ 1`，失败时把「档宽 + 路由 + 溢出像素」列成一张清单。
2. **皮肤几何**：外壳 padding 必须是 `18px`、背景 `attachment: fixed` 且带 gradient、侧栏圆角 > 12px、顶栏 `backdrop-filter` 含 `blur`。
3. **主题**：默认 `light` → 点暗 → 刷新仍是 `dark` 且 `localStorage.admin-theme = dark` → 再切回 `light`。

用例不依赖后端数据（接口 401 时外壳照常渲染），所以能在没有数据库的环境里跑。耗时约 1.2 分钟。

### 15.3 一个必须记住的坑：浮层不能半透明

抽屉最初写成 `rgba(252, 252, 250, .94)` + `backdrop-filter`，本地看没问题（背景是浅色页面），
上线后在 `/admin/users` 打开就是一片重影 —— 顶栏那排白色药丸（运行正常 / 头像 / 退出）和表格工具栏的按钮
透过抽屉糊成灰影子，标题都读不清。

结论写死：**抽屉、确认框、Toast 是覆盖层，一律用实底**，模糊只留给贴在页面上的卡片。
对应断言已经加进 `tests/admin-ui.test.ts` —— `.admin-drawer` 的 background 必须是十六进制实色，出现 `rgba` 即失败。

### 15.4 验证

- 后端 `pytest apps/api/tests -q` → **1063 passed**；`/auth/password` 已确认出现在 `create_app().openapi()["paths"]`。
- 前端 `tsc --noEmit` 干净；`pnpm test` → **170/170**（新增一条改密静态断言）。
- 真实浏览器实测改密抽屉：错误密码提交后行内显示「当前密码不正确」（来自服务端 400 detail），未落库。

## 16 功能项第一批：把断掉的主流程接回来（2026-11-20）

皮肤和结构是「看着对」，这一轮按功能审计（每条都带 file:line）修的是「点下去走不通」。
按对管理员日常操作的影响排序，前五条里四条在本轮关闭。

### 16.1 上传作品默认路径断了

`AssetsImportPanel` 调 `uploadExternalWork(..., publishExample && !targetStudentId)`：不勾「直接上架」
就只 `create` 出 `work_state=draft`，而 `GET /works/review` 的过滤是 `work_state == "submitted"`。
结果 —— 上传成功、刷新后作品库没有它、「去编辑这件作品」跳到 `/admin/showcase?edit=…` 报「未找到编号」。
上传面板是后台的主入口，这条等于主流程断在第一屏。

| 层 | 改动 |
| --- | --- |
| `POST /works/upload` | 新增 `submitForReview: bool = Form(True)`，默认 `create → submit`（M2）；`publishAsExample` 仍走 `create → submit → approve`。要留草稿的调用方显式传 `false` |
| `uploadExternalWork` | 第 6 个参数显式传 `true`，不依赖后端默认值 |
| 文案 | 不勾选时提示改成「已进入作品库『待处理』，在作品管理点发布即可上墙」，不再说「保存后可在…编辑」这种含糊话 |

### 16.2 驳回后的作品上不了架

状态机对 `approve` 的要求是 `submitted + pending`（N3：被驳回必须 resubmit → submit 才能再入队），
但后端从来没有暴露 M6，后台于是只剩「删除重传」一条路。

新增 `POST /works/{id}/resubmit`：`resubmit`（M6）+ `submit`（M2）在**一次请求**里完成，
中间没有「resubmit 成功、submit 失败」留下草稿的窗口。作品库对 `rejected` 显示「重新送审」，
不再是所有非 approved 状态都显示「发布」然后被 409 打回来。

### 16.3 配置表单会把手写的默认值写回线上

这是本轮最危险的一条，四处同构：`settings`、作品库的「首页展示规则」、`moderation` 策略、`quotas` 额度，
全都用 `useState(硬编码默认值)` 起手。弱网点 / 接口 502 时 GET 失败，页面显示的是
「星芽 AI 创作岛 / 4 列 2 行 / 额度 10000 / 审核开着黑名单空」—— 看着像正常配置，
一点保存就把线上真实值覆盖掉，而且**没有任何报错**。

统一改成：加载完成前状态是 `null`，表单不渲染，保存路径拿不到数据（类型系统兜住）。

- 没读到时只给「重新读取」按钮 + 一行红色说明，不给可编辑表单。
- 配额面板额外加一条硬拦：`审核已启用但黑名单是空的` 直接拒绝保存 —— 那等于静默放行全部内容。
- 配额草稿从 `{text:"10000", …}` 改为 `{}`，空值不许保存（`Number("")` 是 0，会静默关掉能力）。

### 16.4 列表静默截断

| 位置 | 原状 | 改法 |
| --- | --- | --- |
| 审计 | 只取 100 条，标题写「N 条记录」 | `offset` 翻页 + 「加载更多」+ 「已加载 N 条 / 已到底」 |
| 审计导出 | CSV 只写 200 行 | 按 `offset` 翻页取全，硬上限 5 万行；按钮改「导出全部 CSV」 |
| 账号目录 | 默认 100，标题写「全部账号」 | 每批 200 + 「加载更多学生账号」+ 明说「搜索只在已加载范围内」 |
| 积分流水 | 50 条，无出口 | 「加载更多流水」；偏移量走 `ref`，塞进 `useCallback` 依赖会让翻页自我重置 |
| 回收站 | 200 条 | 超过时在描述里说明上限 |

### 16.5 「检测失败」曾被当成「已拦截」

`checkModerationContent` 原先 `if (!response.ok) return { decision: "blocked" }`。
会话过期（401）或服务 5xx 全被渲染成「已拦截：内容命中安全策略」——
管理员据此以为黑名单在起作用，实际上一句都没拦。

现在：`422` 且 `detail` 不是数组 → 命中策略（后端用 422 表达拦截，与 pydantic 校验共用状态码，只能这样区分）；
`401` → 「登录状态已失效」；其余抛错，页面显示「检测失败」并且是红色。
策略页另加一行说明：**这条策略是平台级单例，不分机构**。

### 16.6 课件与课程：从「只能传文件」补成完整链路

原 `/admin/courses` 只有「选课程 → 上传 → 下载 → 删除」。三个断点：

1. **没有新建课程的入口** —— 新环境里 `listCourses` 返回空，页面就卡在「暂无课程」，课件根本传不了。
2. **课件下载必然 401** —— `courseMaterialDownloadUrl()` 被塞进 `<a href>`，而后端只认 `Authorization: Bearer`。
3. **课程审核队列后端有、前端零入口** —— `GET /courses/admin/review`、`approve`、`reject`、`saveCourse`、`publish`、`archive`、`delete`、`versions`、`export` 全都在 `api-client.ts` 里躺着没人调。

现在拆成三个 tab：

- **课件**：原有能力，下载改为「带令牌取 blob 再存盘」。
- **课程管理**：新建 / 编辑（标题、简介、教师脚本、学生步骤、提示词示例、逐行正文）/ 送审 / 发布到指定班级 / 撤下 / 版本历史与回滚 / 导出 HTML 或离线包 / 结课归档 / 删除。导航文案同步改成「课件与课程」。
- **待审核**：队列列表 + 通过 + 驳回（驳回理由必填，写进 `review_note`）。

顺带修了一个后端副作用：`submit-review` / `approve` / `reject` 原本都 `replace(..., published=False)`，
而 `published` 的真实含义是「有班级在用」。审核一门已发布到班级的课，会让它显示成「未发布」，
但班级绑定还在、学生照样在上 —— 显示与事实分裂。现在审核只改 `review_status`，不动 `published`；
发布 / 撤下之后前端回读 `getCourse()` 取权威值（因为一门课可能同时在多个班，撤掉一个班时 `published` 仍是 true）。

编辑保存时把非文字块（图片 / 视频 / 交互）与已有课时原样带回：逐行正文只覆盖 `kind === "text"` 的块，
否则一次编辑会把内容清空；课时若被课件绑定，服务端会拒绝「删掉有课件的课时」。

### 16.7 验证

- 后端 `pytest apps/api/tests -q` → **1067 passed**（新增：默认送审、显式留草稿、驳回后重新送审、课程审核不改编发布状态）。
- 前端 `tsc --noEmit` 干净；`pnpm test` → **182/182**（新增 `admin-config-guardrails.test.ts` 9 条、`admin-course-admin.test.ts` 4 条）。
- 视觉回归 `e2e/admin-visual-regression.spec.ts` 覆盖 11 条路由 × 3 档宽度，课程页改造后仍零溢出。

### 16.8 同批小修四件

审计里排在五条之后、但每条都能让人丢真实数据的四个小口子：

| 问题 | 现状 | 改法 |
| --- | --- | --- |
| 退出不吊销会话 | 只 `clearSession()`，服务端 access token 在到期前一直可用 | 新增 `signOut(accessToken)`：先 `POST /auth/logout` 吊销，再清本地；网络失败也照清本地，不让人卡在登不出的页面 |
| 删除模型配置无二次确认 | 点一下就连密钥一起没了 | `useConfirm()` 二次确认，写明「密钥一并清除、正在用它的任务会失败」 |
| 发布顺手打上精选 | `review(assetId, "approved", true)`，无法只发布不置顶 | 拆「发布」（保留当前精选状态）与「发布并精选」两个按钮 |
| 排课保存丢时段与节假日 | 保存时写死 `dailyWindows: [{start, end}]`，`holidayExceptions` 从没被提交 | 抽屉改为多时段可增删 + 节假日文本框（本地先校验 `YYYY-MM-DD`，后端 `set[date]` 格式不对会 422） |

### 16.9 生产实测发现的两个真问题

用真实管理员令牌在生产上点了一遍（走 Playwright，注入 `ai-workbench-session`）， 4 条断言跑通三条，
失败的这条暴露出两个只有真点才会发现的问题：

1. **点 tab 会被弹回第一个**（上一批带上线的回归）。`useTabFromQuery` 的 effect 依赖里放了
   `allowed`，而调用方都传数组字面量 —— 每次渲染都是新引用，effect 每次渲染都跑，
   `apply(fallback)` 把用户刚点的 tab 立刻顶回去。`?tab=` 深链是好的，所以之前的视觉回归没发现。
   修法：依赖改成 `allowed.join(",")` 的字符串，`apply` 走 ref。
2. **空库时课程页落在「课件」tab**，看到的是「暂无课程」加一个禁用的下拉框，管理员不知道下一步点哪。
   线上 `GET /api/courses` 返回 0 门课，等于课件功能在无人建课的环境里是死的。
   修法：首次加载发现 0 门课且 URL 没显式指定 `?tab=` 时，自动落到「课程管理」。

生产实测结果（`shaoer.seaai.com.cn`，管理员 `ohliang`）：

| 检查 | 结果 |
| --- | --- |
| `/api/works/review` | 200，**54 件**（上传即送审后作品库才有内容） |
| `/api/courses` / `/api/courses/admin/review` | 200，0 门课（证实空库死路） |
| `/api/audit?limit=100&offset=0/100/200` | 记录号 2674→2575 / 2574→2475 / 2474→2375，翻页真的往后走 |
| `/api/auth/logout`、`/api/audit`、`/api/works/{id}/resubmit` 无令牌 | 401（路由已注册，不是 404） |
| 浏览器：课程页自动落地 + 新建抽屉 | 通过 |
| 浏览器：tab 切换后保持 | 通过（修复前会弹回） |
| 浏览器：设置页显示真实配置 | 通过（输入框非空，不是盲默认值） |
| 浏览器：作品库 54 件 | 通过 |

## 17 功能项第二批：让待办可见，把最后两处截断收干净（2026-11-20）

### 17.1 侧栏待办角标

作品待处理与课程待审的入口都在页面内部，管理员不点进去就不知道有活等着，攒成一批才处理，
学生那边就一直看不到新作品。侧栏现在直接给数字。

| 项 | 处理 |
| --- | --- |
| 数据来源 | 两个队列接口本来就全量返回，直接取长度；为两个数字单开一条计数路由不划算 |
| 作品口径 | `reviewState === "pending"`，已发布与已下架的都不算 |
| 课程口径 | `GET /courses/admin/review` 返回条数 |
| 刷新 | 切页立刻刷一次 + 60 秒轮询兜底 —— 审核完停在原页不动，数字也会自己减 |
| 权限 | 没有课程审核权限时 403，按 0 处理，不弹错 |

视觉上角标用暖陶土底白字（`--adm-orange`），红色留给出错，不混用；选中项的白色胶囊会把陶土压闷，
选中态换主色。折叠后只剩图标，用一个 6px 圆点提示「这里有待办」，点开侧栏才看数字。
暗色下陶土与主色都被提亮，白字压不住，角标文字翻成深色。

### 17.2 回收站能翻页了

`GET /works/trash` 原先硬取 200 件就没了，更早删的作品谁都看不到，而回收站正是「删错了来找回」的地方。
后端 `list_deleted` 加 `offset`，排序键 `(deleted_at, asset_id)` 保证同一秒删除的多件也有稳定次序；
路由加 `limit`（上限 500）/`offset` 并回显，前端加「加载更多已删除作品」。

### 17.3 调用日志能翻页了

后端 `GET /models/calls` 早就支持 `offset`，前端一直只调默认的那 100 条。现在加「加载更早的调用」。

调用表一直在写入，按 `offset` 往后翻会因新记录插入而漂移，所以追加时按
`created_at + provider_id + capability + outcome` 去重 —— 既避免重复行，也避免 `DataTable` 的 rowKey 撞车。
页面上同时写明「成功率只按已加载的这批算」，免得把局部数据当全局结论。

### 17.4 验证

- 后端 **1068 passed**（新增：回收站翻页两页不重样、合起来正好是全部、越界返回空）。
- 前端 189/189，`tsc --noEmit` 干净。
- 视觉回归 2/2：11 条路由 × 五档宽度（375/390/768/1024/1440）零溢出，加角标后侧栏宽度未变。

## 18 端到端验收撞出的两个断点（2026-11-20）

功能项、视觉、结构都收完之后，最后一步是拿生产真账号把管理员的日常路径点一遍：
**上传作品 → 作品库发布 → 新建课程 → 送审 → 待审核通过**。接口层全部 200，浏览器
点下去却在一个地方停住 —— 这类问题只有真点才会暴露。

### 18.1 已发布作品根本下不了架（P0）

展厅页对 `approved` 作品一直显示「下架」按钮，点击走 `POST /works/{id}/review` 且
`state=rejected`。但后端把 `rejected` 一律交给 `machine.reject()`（M5），而 M5 的前置
是 **`review_state == "pending"`** —— 已发布作品是 `approved`，于是每次都 409。

线上现状让这个洞更难被发现：54 件作品**全部**是 `approved`，等于「下架」对任何一件真实
作品都点不通，而它从没成功过，也没人报错，因为页面只把 409 写进一行状态条。

根因是设计缺口，不是实现 bug：三态设计文档的迁移表只有 M1–M7（M7 是 `approved → draft`，
学生继续迭代），没有「已发布 → 已下架」这条；而管理端 PRD 第 144 行明确写着
「已发布作品可以下架并恢复」。

| 项 | 处理 |
| --- | --- |
| 新增迁移 | `AssetStateMachine.takedown()`（M8）：`submitted/approved → submitted/rejected`，要求未软删、已提交、已通过；理由必填 |
| 路由接线 | `POST /works/{id}/review` 与 `/works/review/batch`：`rejected` 时按起点分流 —— `approved` 走 M8，其余走 M5 |
| 草稿拦 | 草稿没上过墙，M8 直接拒（N1）；待审件仍走 M5，两条路径不重叠 |
| 精选标记 | **不清理** `featured`：展示墙按 `is_published` 判定，下架的自然不出现；恢复时编辑部当初的精选决定还在 |
| 恢复路径 | 复用既有 M6→M2→M4（「重新送审」→「发布」），不需要删了重传，也不需要新端点 |

### 18.2 作品驳回理由全链路断了（P1）

`review_note` 一直写进库，但：

- `asset_payload` 不带这个字段 → 前端拿不到；
- 展厅页「下架」没有填理由的入口（连输入框都没有，批量更是一键）；
- 学生「我的作品」只显示「已退回」，老师审核页也只显示「已退回」。

于是驳回意见只存在于数据库里，唯一看得见它的是 DBA。课程侧一直有 `reviewNote`，作品侧漏了。

| 位置 | 处理 |
| --- | --- |
| `asset_payload` | 增加 `reviewNote`（列表同样返回 —— 学生要知道改什么，这条不能只在详情里有） |
| 批量审核 | `BatchReviewRequest.reviewNote`（≤400 字），一堆积压件写同一句理由，比一件件填现实 |
| 展厅页 | 单件「下架」与「批量下架」合并到同一个抽屉，理由必填，空着按钮禁用；失败不关抽屉，理由不用重打 |
| 老师审核页 | 工具栏加「退回意见」输入框，退回按钮在空理由时禁用 |
| 学生「我的作品」 | `rejected` 时显示「老师退回意见：…」 |
| 管理端作品库 | 「已下架」下方显示「下架原因：…」 |
| 重新送审 | `resubmit` 本来就清空 `review_note`，学生改完不会还看到上一轮的批注（已加断言） |

顺带把上一轮「加 `reviewNote` 会撞坏全载荷比对用例所以回退」的判断纠正了：撞的是
`test_media_routes` 里对整份 payload 做全等比对的旧断言，补一行期望值就行，
不该为了省这一行让整条链路看不到理由。

### 18.3 验证

| 层 | 结果 |
| --- | --- |
| 后端 | **1074 passed**（新增 6 条：驳回理由回传 / 重新送审清理由 / 批量理由 / M8 下架+恢复 / M8 拒草稿与待审 / 路由层下架恢复 / 批量混合起点） |
| 前端 | **194/194**（新增 `admin-work-reject-reason.test.ts` 5 条：字段、传参、必填、三端显示） |
| 类型 | `tsc --noEmit` 干净 |
| 视觉回归 | 2/2（11 路由 × 五档宽度） |
| 生产接口 | 上传→pending、通过→approved、**已发布→下架 200 且理由回读**、重新送审→pending 且理由清空、再发布→approved；课程 draft→pending_review→approved 且 `published` 保持 false |
| 生产浏览器 | **8/8**：作品库搜得到新件、下架抽屉要求填理由、空理由禁用、填后可用、列表回显「下架原因：…」、课程管理能看到验收课程且状态「已通过」、待审核队列已清空 |
| 收尾 | 测试件与测试课程全部 purge，作品回到 54 件、课程 0 门、回收站无残留 |

`/admin/courses` 的 tab 参数是 `materials|courses|review`（不是 `manage`），
用错值会静默落回「课件」tab —— 写验收脚本时踩到过一次。

## 19 整包作品：上传整个文件夹 + 自带样式脚本能跑起来（2026-11-20 夜）

海鸥的要求原话是：「所有上架的产品在后台必须要列出来……应该有标题、描述、简介、
上传整个文件夹、封面图，然后也可以删除也可以编辑」。前三项与删除/编辑上一批已通，
这一批补的是**上传整个文件夹**——老师交上来的作品从来不是一个 html 文件，而是
`index.html` + `css/` + `js/` + `assets/` 一整套。

### 19.1 为什么要自己解包

只收单文件等于让老师把整包压成 zip 传上来，然后展厅点开是空的（只能下载）；
要么自己找台服务器部署再回来登记地址。所以后端必须「传完就能打开」：

| 层 | 落点 |
| --- | --- |
| 打包 | `POST /works/upload-folder`：前端逐文件带 `files` + `paths`（`webkitRelativePath`），后端 `zipfile` 打包，前端不必装 zip 库 |
| 剥顶层目录 | `strip_shared_root()`：浏览器给的路径一律 `我的作品/index.html`，顶层留着入口就落到 `/public-works/<id>/我的作品/`，相对引用整体错层 |
| 解包 | `PublicWorkStore.unpack()` 摊到 `PUBLIC_WORK_STORAGE_PATH/<asset_id>/`，`pick_entry()` 认入口 |
| 服务 | `GET /public-works/<asset_id>/<path>`，扩展名白名单 + 路径穿越拦截 + zip 炸弹上限 |
| 清理 | `purge` 时 `public_store.remove()`，只删库不删目录会让下次同编号上传读到旧文件 |
| 入库 | 与单文件共用 `_register_upload()` 下半段（建作品→迁移→存档→富化→回载荷），两份实现迟早分叉 |

安全边界按「全站唯一一处把外部文件放进浏览器执行」的标准守：`.php/.jsp/.cgi` 与可执行
一律不收；HTML 响应带 `Content-Security-Policy: sandbox`（不透明源，读不到本站
localStorage 里的令牌），`/public-works/` **不写** `X-Frame-Options`（否则本地跨源预览被挡成白屏），
详情页 iframe 的 `sandbox` 也**不含** `allow-same-origin`。

### 19.2 撞到的真缺陷：首页能开，样式和脚本全 404

第一版把预览令牌放在查询串里（`index.html?t=<会话令牌>`），本地端到端一跑就露馅：

```
PASS 详情页 iframe 渲染出整包首页
FAIL 外部 CSS 生效 — 32px          （默认字号，说明 site.css 没进来）
FAIL 外部 JS 生效（点击有反馈） — —
```

原因不是打包错，而是**令牌根本传不到子资源**：`index.html` 里写的是相对引用
`css/site.css`，浏览器解析时保留目录、**丢掉查询串**，子资源请求就成了匿名访问，
未发布作品统一 404。curl 逐条验过：已发布 200/200/200，未发布 404/404/404 ——
页面只剩没样式的裸文字，看着像「作品坏了」。

修法：签名放进**路径**，不放查询串。

| 项 | 处理 |
| --- | --- |
| 签名 | `preview_signature(asset_id)` = HMAC-SHA256(asset_id)[:24]，密钥取 `PUBLIC_WORK_PREVIEW_SECRET` → `PROVIDER_ENCRYPTION_KEY` → 固定兜底，**不落库** |
| 地址 | 载荷出站时 `display_preview_url()` 换成 `/public-works/<id>/<sig>/<entry>`，库里仍然存干净地址（`/public-works/<id>/<entry>`） |
| 校验 | `split_signature()` 认出首段签名并 `hmac.compare_digest`，通过则放行未发布作品；否则退回原判定（已发布匿名可读 / `?t=` 令牌 / 否则 404） |
| 前端 | `publicWorkPreviewUrl()` 只补 API 基址，**不再拼 `?t=`**；展厅自动封面与分享页也走同一个函数 |
| 密钥轮换 | 地址每次响应现算，换密钥不影响已发布作品，也不用洗数据 |

`?t=` 保留但降级为「接口层预览/curl 调试」用：子资源走不通它，整包预览只能靠路径签名。
这条写进注释，避免下次有人又把它当成 iframe 的正解。

另外顺手补了两个漏网的 iframe：展厅卡片的自动封面（`app/showcase/page.tsx`）与
分享页（`app/share/[token]/page.tsx`）此前直接把 `previewUrl` 塞进 `src`，对整包作品是
「网站自身路径 404」；封面 iframe 的 `sandbox` 也从 `allow-scripts allow-same-origin`
改成整包作品只给 `allow-scripts`。

### 19.3 视觉回归用例的前提过期了

跑视觉回归时 2 条全红，报 `.admin-shell` 找不到。截图显示被踢回了
`/admin/sign-in?expired=1` —— 用例塞的是假令牌 `e2e-token`，而 `src/session-expiry.ts`
在 fetch 层拦任何 401 就清会话整页跳登录页。也就是说「接口 401 时页面仍是完整外壳」
这个前提已经不成立（守卫是后来加的）。

修法不是改守卫，而是让用例回到它本来的意思「不依赖后端」：`loginAsAdmin()` 里加一层
`page.route`，把跨源的 fetch/xhr 一律 `abort()`（网络错误，不是 401）。页面进入
「连接异常」态，外壳与表格骨架都在，正好量布局。

### 19.4 验证

| 层 | 结果 |
| --- | --- |
| 后端 | **1088 passed**（新增 3 条：子资源靠路径签名才通、已发布用干净地址也通、签名只碰整包作品且换作品不通用） |
| 前端 | **200/200**（新增「每个整包 iframe 都走同一个基址函数」） |
| 类型 | `tsc --noEmit` 干净 |
| 视觉回归 | 2/2（11 路由 × 五档宽度，改法见 19.3） |
| 本地端到端（上传） | **9/9**：登录 → 选整个文件夹（4 个文件）→ 上传成功并提示下一步 → 作品库列出 → 接口查到 → 详情页 iframe 渲染首页 → **外部 CSS 生效 44px** → **外部 JS 点击有反馈「太阳系有 8 颗行星」** → 编辑抽屉含名称/简介/描述/封面 |
| 生产接口 | 上传→`draft`（签名地址）+ 子资源 200；再传一次走送审→`submitted/pending`→发布 200→**匿名干净入口 200**、干净 css 200、签名 js 200；CSP `sandbox …` 存在、`X-Frame-Options` 无；作品总数 54→55 |
| 生产浏览器 | 详情页 h1「太阳系验收」、**fontSize 44px**（外部 CSS 生效）、点按钮输出「太阳系有 8 颗行星」（外部 JS 生效）、iframe `src=/api/public-works/<id>/<sig>/index.html`、零 4xx |
| 生产后台 | 作品库搜得到「太阳系验收件 · 已发布」，编辑抽屉含作品名称/简介/作品描述/上传封面图，行内出现「编辑资料 / 下架 / 删除」 |
| 收尾 | 测试件走界面「删除」进回收站 → 接口 purge；作品回到 **54 件、回收站 0**，`/data/public-works` 只剩空目录 |
| 已知残留 | 本地 9 条 404 全部是 `/works/<id>/media/cover`（无图像模型，`coverError: 没有可用的图像生成模型`），与文件夹链路无关 |

### 19.5 顺带发现的既有问题（未改，记在这）

`resolveWorkCover()` 的四级回退第一级是 `coverMediaUrl || coverUrl`，而
`asset_payload` 无条件返回 `coverMediaUrl = /works/<id>/media/cover` ——
于是 `poster`（网页首屏当封面）与 `image-preview` 两级**永远走不到**，
没有封面的网页作品在墙上只会显示占位块。19.2 里给 poster 分支补的
「整包作品也走 API 基址」因此暂时是备用路径。要修得先定：
`coverMediaUrl` 该不该无条件给（前端拿不到「封面没生成」这个事实）。

### 19.6 顺手补上的「删除」（以及一个只在真机上才现形的 bug）

海鸥的要求里还有半句「也可以删除也可以编辑」。编辑在作品库行内就有，删除没有 ——
它只在另一个「作品管理」页（`/admin/assets`）出现。作品库才是列全部作品的那一页，
管理员不会想到还要去别处找，等于没有。于是把「删除」补进行内操作：

| 项 | 处理 |
| --- | --- |
| 软删 | 走 `deleteWork()` 移入回收站（30 天可恢复），不在这里做彻底删除 |
| 确认 | `useConfirm().ask()`，文案写明「展厅与分享链接会立即失效」 |
| 即时反馈 | 删完从列表与勾选里移除，toast 提示「作品已移入回收站」 |
| 与下架的区别 | 下架保留作品只撤下展示；删除进回收站。两个动作不合并 |

上线后真机点「删除」——**什么都不弹**。原因是 `confirm.ask()` 只往状态里塞请求，
必须由页面渲染 `{confirm.node}` 才会出现确认框；作品库这一页漏了这一行，
而「作品管理」页有（所以那页一直正常）。补上节点后生产实测：弹「删除「太阳系验收件」？
作品会移入回收站…」，确认后该行消失、toast 提示正确。

前端断言里因此多了一条：`{confirm.node}` 必须出现。这类「状态设置了但没挂载」的
缺陷静态检查看不出来，只能靠真点 —— 也是这一轮反复强调的那句：接口 200 不等于用户能点。
