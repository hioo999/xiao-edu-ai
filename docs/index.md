# 星芽 AI 创作岛 · 文档索引

本文件是 docs/ 的唯一入口。**判断某份文档能不能作为开发依据，一律以本索引的状态列为准。**

## 一、当前生效（可作为开发依据）

| 文档 | 覆盖范围 |
|---|---|
| [范围冻结与后续排期（2026-11-05）](./plans/2026-11-05-scope-freeze-and-rollout.md) | **当前交付基线**。范围收敛后的交付与验收口径（2026-11-06 复核：本文是当前交付基线，最后核对日期已更新为 2026-11-06） |
| [教学运营闭环六阶段](./teaching-operations-plan.md) | ~~**排期基线**~~ **历史排期（阶段表已滞后，仅供追溯）**。六阶段拆解与验收口径（2026-11-06 复核：阶段 3~6 表全写「待实施」，代码里已实现，逐阶段差异见文内「2026-11-06 复核」段；不得作为排期依据，当前基线见本表首行 11-05 范围冻结排期） |
| [课程 MVP 需求](./course-mvp-development-requirements.md) | 课程、课件、学习记录的 MVP 功能口径 |
| [课程 MVP 路线图](./course-mvp-roadmap.md) | 上述需求的阶段划分 |
| [后台 V1 需求](./admin-prd-v1.md) | 后台各配置模块的功能口径 |
| [后台 V1 进度](./admin-v1-progress.md) | **后台进度的唯一准据**，优先于需求文档中的完成度描述（2026-11-06 复核：6 项待办实际状态见文内 2026-11-06 复核段） |
| [后台 V1 UI/VI 方案](./admin-uivi-rebuild-plan.md) | 后台视觉与交互规范 |

## 二、待评审（不得作为依据）

| 文档 | 原因 |
|---|---|
| [智能体能力对齐 PRD](./specs/2026-11-03-agent-capability-alignment-prd.md) | Phase 1~4 基本未落地，尚未评审通过（2026-11-06 复核：订正为「部分落地（能力枚举已接入生产、意图路由未接入 dispatch 主链路），整体尚未评审通过，不得作为依据」。`Capability` 枚举定义见 `packages/agent_runtime/src/capabilities.py`，生产调用点 `apps/api/app/media/routes.py:25,84-87`、`apps/api/app/agents/routes.py:14,20-25`；`infer_capability` 已在 `apps/api/app/polishing/routes.py:12,91` 生产调用（`main.py:197` 注册路由），但 `POST /agents/dispatch` 仍由前端指定 agentId（`apps/api/app/agents/routes.py:28-37,149-176`），五类意图路由未接线；`JobState` 只有 4 值，缺 PRD 的 `retrying`/`cancelled`） |

## 三、历史存档（已被取代，不得作为依据）

| 文档 | 原因 |
|---|---|
| [主 PRD v0.1](./specs/2026-09-22-ai-creative-learning-workbench-prd.md) | 架构假设（PostgreSQL / Redis / 腾讯云 COS / Celery）均未采用，实际为 SQLite 单机 + 本地文件 |
| [实施计划](./plans/2026-09-22-ai-creative-learning-workbench.md) | 104 个复选框与 17 条 DoD 从未维护，与真实进度无对应关系 |

## 四、专题文档

- `architecture/` —— `threat-model.md`（威胁模型）、`license-inventory.md`（依赖许可清单）
- `operations/` —— 发布检查表、腾讯云与日志、媒体供应商契约、MCP 运行说明、AgentScope 运行说明、未成年人隐私、**备份与加密钥匙（`backup-and-keys.md`，含密级要求与首次演练检查表）**
- `audits/` —— **功能可用性审查（`2026-11-20-functional-gap-audit.md`，按「用户能不能拿到结果」分级，含实测证据与修复顺序）**；`2026-11-06-p2-2-findings.md` 为历史发现记录
- `research/`、`agents/`、`superpowers/` —— 调研与智能体运营笔记

## 五、已知范围调整（2026-11-05）

以下能力已从产品范围中移除，相关文档段落仅作历史参考：

- **家长端**整体下线（`/parent`、`/admin/parents`、`/teacher/parents` 及后端 `parents` 模块）
- **专家团**（`/expert-team` 及后端 expert_teams）下线
- **Skill / MCP / 知识库**的后台管理界面下线（运行时适配层保留，供智能体与文案生成内部使用）
- 角色模型收敛为 `platform_admin` / `organization_admin` / `teacher` / `student` 四种

保留并继续展示：**小游戏**（`/play`，6 款）与**示例作品**（`/showcase`）。
