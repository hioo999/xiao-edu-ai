# 星芽 AI 创作岛｜项目长期记忆

## 项目形态（2026-11-05 核实）

- 仓库 `hioo999/xiao-edu-ai`，主分支 main，HEAD `380bc38`。Next.js + React + TS 前端 / FastAPI + Python 后端 / SQLite 单机 + 本地文件目录，Docker Compose 单服务器部署（api / worker / backup / web / proxy）。
- 实际规模：Python 251 个文件、前端 ts/tsx 238 个、后端测试 72 个、infra/migrations 11 个 SQL（001~011）、web 约 60 个 page.tsx、main.py 注册 26 个 router。`var/platform.db` 约 114 MB，有真实运行数据。

## 需求文档代际（关键，无单一事实源）

1. `docs/specs/2026-09-22-...-prd.md` 主 PRD v0.1（24 章，原始宏大版本）
2. `docs/plans/2026-09-22-...md` 实施计划（Task 1~18 + DoD 17 条，**104 个复选框全部未勾选，文档从未维护**）
3. `docs/course-mvp-development-requirements.md`（10-24，状态 In progress，当前执行状态 9 项全勾）+ `course-mvp-roadmap.md`（四阶段自述已完成）
4. `docs/admin-prd-v1.md` / `admin-v1-progress.md` / `admin-uivi-rebuild-plan.md`（11-03，后台 V1：14 项已完成、6 项待办、9 项 V1 暂不做）
5. `docs/specs/2026-11-03-agent-capability-alignment-prd.md`（**待评审**，Phase 1~4 基本未落地）
6. `docs/teaching-operations-plan.md` 教学运营闭环 V1 六阶段 —— **当前最接近真实排期的基线**（阶段 1 完成、阶段 2 部分、阶段 3~6 待实施）

## 架构已变更（不算欠账）

- PRD 写的 PostgreSQL + Redis + 腾讯云 COS + Celery → 实际 SQLite 单机 + 本地文件；apps/api 与 packages 中 PostgreSQL/COS 引用为 0，云相关测试均为环境不满足即 skip 的测试桩。
- AgentScope 从「智能体运行底座」降级为**可选适配器**，仅在设置 `AGENTSCOPE_AGENT_FACTORY` 时启用，默认走模型网关。
- 3D 首页已落地为**真 3D**（`apps/web/app/components/creative-book-3d.tsx`，R3F + Drei + Three），不是 2.5D 降级版。
- 后台 Skill / MCP / 知识库 / 模型供应商等内部页面**已实现**，按 V1 UI/VI 方案从主导航隐藏（真实实现在 `admin/components/tool-manager.tsx`）。主导航收敛为 8 项。

## 已知文档治理问题

- 文档滞后于代码：`teaching-operations-plan.md` 写「成员历史/转班/主讲助教代课待实施」，但 `classrooms/assistance.py` 的 `classroom_memberships` 表、`routes.py` 的 lead/assistant/substitute + validFrom/validUntil、`tests/integration/test_classroom_membership_lifecycle.py` 均已实现。
- 主 PRD 明确「不开发家长端」，但代码有 `apps/api/app/parents/` 及 `/parent`、`/admin/parents`、`/teacher/parents` 页面。
- `docs/index.md` 是模板残留，指向不存在的 `architecture.md`；`docs/operations/release-checklist.md` 全部未勾选且未维护。
- 11-03 的智能体对齐 PRD、后台 V1 三份文档均为 git 未跟踪文件；`packages/agent_runtime/src/{capabilities,intent}.py` 也是未提交新增（Phase 1 意图路由的关键词匹配初版）。

## 环境约定

- 本地 API 启动：`PLATFORM_DB_PATH=var/platform.db python -m uvicorn apps.api.app.main:app --host 127.0.0.1 --port 8000`；媒体生成需另起 worker，共用同一 DB / 文件目录 / 模型加密密钥。
- 验证命令：`python -m pytest -q`、`pnpm --dir apps/web test`、`pnpm --dir apps/web exec tsc --noEmit`、`pnpm --dir apps/web test:e2e`、`pnpm --dir apps/web build`。
- 真实供应商、收费音视频、外部云资源与压测验收一律单列，不能用模拟测试代替。
- 生产部署（2026-11-07 实证）：`shaoer.seaai.com.cn` → `106.53.105.40`，SSH 用 `ubuntu`（root 被拒）+ `~/.ssh/id_ed25519`、免密 sudo；代码在 `/opt/shaoer.seaai.com.cn`（**非 git 仓库**，靠 rsync 快照），Docker Compose 项目 `shaoerseaaicomcn`，数据卷 `shaoerseaaicomcn_platform-data:/data`，宿主机 nginx 反代 `/api/`→8001、`/`→3001。切换须显式 `docker compose up -d api web worker backup`，**不要启 compose 里的 caddy proxy**（会抢 nginx 的 80/443）。代码同步只对 `apps/web/app/` 用 `--delete`，`public/` 的 3GB 静态资源绝不能删；`.env` 与线上 7 个静态挂载必须保留。完整回滚点与踩坑见 `.workbuddy/memory/2026-11-07.md`。

## 音乐生成供应商（2026-11-08）
- 已接火山引擎「AI 音乐生成大模型」（provider_kind=`volc_music`，AK/SK HMAC-SHA256 签名，GenSongForTime 提交 + QuerySong 轮询，异步，音频由 worker 落盘）。注册走现有 `POST /models/providers`（apiKey 存 `ACCESS_KEY_ID:SECRET_ACCESS_KEY`，零 schema 改动）。**代码完成、单测通过，待真实 AK/SK 端到端验证 + 部署**。成本 0.002 元/秒，一首约 0.24 元。详见 `.workbuddy/memory/2026-11-08.md`。
