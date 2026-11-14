> 归档文件：2026-11-14 蒸馏前的 MEMORY.md 全文（9041 字），非会话注入文件。
> 保留原因：需求文档代际、文档治理问题、历史基线等细节只在这里。
> 新版精简记忆见同目录 `MEMORY.md`。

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
- 验证命令：`python -m pytest -q`、`pnpm --dir apps/web test`、`pnpm --dir apps/web exec tsc --noEmit`、`pnpm --dir apps/web test:e2e`、`pnpm --dir apps/web build`。本地实际用 `uv run --project apps/api --with pytest`（需 `PYTHONPATH=仓库根`），pnpm 用 `corepack pnpm`。
- FastAPI 0.162+ 的 `app.routes` 存的是 `_IncludedRouter` 惰性包装（无 `.path`），**查路由要走 `create_app().openapi()["paths"]`**，别遍历 `app.routes`。后端全量基线 458 passed。
- 线上源码快照是 rsync 维护、非 git：**每次提交代码后必须把改动文件同步到 `/opt/shaoer.seaai.com.cn`，再用 `rsync -rnic --include='*.py' --exclude='*' apps/api/app/ ...` 核对差异为空**，否则将来重建镜像会静默丢修复（11-12 曾漏同步 gateway.py / registry.py）。
- 真实供应商、收费音视频、外部云资源与压测验收一律单列，不能用模拟测试代替。
- 生产部署（2026-11-07 实证）：`shaoer.seaai.com.cn` → `106.53.105.40`，SSH 用 `ubuntu`（root 被拒）+ `~/.ssh/id_ed25519`、免密 sudo；代码在 `/opt/shaoer.seaai.com.cn`（**非 git 仓库**，靠 rsync 快照），Docker Compose 项目 `shaoerseaaicomcn`，数据卷 `shaoerseaaicomcn_platform-data:/data`，宿主机 nginx 反代 `/api/`→8001、`/`→3001。切换须显式 `docker compose up -d api web worker backup`，**不要启 compose 里的 caddy proxy**（会抢 nginx 的 80/443）。代码同步只对 `apps/web/app/` 用 `--delete`，`public/` 的 3GB 静态资源绝不能删；`.env` 与线上 7 个静态挂载必须保留。完整回滚点与踩坑见 `.workbuddy/memory/2026-11-07.md`。

## 音乐生成供应商（2026-11-08）
- 已接火山引擎「AI 音乐生成大模型」（provider_kind=`volc_music`，AK/SK HMAC-SHA256 签名，GenSongForTime 提交 + QuerySong 轮询，异步，音频由 worker 落盘）。注册走现有 `POST /models/providers`（apiKey 存 `ACCESS_KEY_ID:SECRET_ACCESS_KEY`，零 schema 改动）。**代码完成、单测通过，待真实 AK/SK 端到端验证 + 部署**。成本 0.002 元/秒，一首约 0.24 元。详见 `.workbuddy/memory/2026-11-08.md`。

## 线上供应商与媒体 URL（2026-11-12 实测）
- 线上 `model_providers` 由 1 条修为 2 条：`text-1`(deepseek-chat) + `platform-doubao-image`(doubao-seedream-4-0-20260415)，用线上主密钥重加密写入、零 schema 改动。**文本与 AI 绘画已真实跑通**；视频/配音/音乐仍无供应商，`volc_music` 代码未部署。
- 本地 `.env` 的 `PROVIDER_ENCRYPTION_KEY` 与线上主密钥是同一把；本地图片供应商密文线上可直接解开 → 跨环境搬供应商可只传密文、不传明文 Key。
- compose 读 `${PUBLIC_APP_BASE_URL}`（**不是** `PUBLIC_API_BASE_URL`），线上须配 `PUBLIC_APP_BASE_URL=/api`；生成物 URL 为相对 `/api/generated-assets/...`。该路由需 Bearer 令牌（401 是正常设计），前端靠 `useWorkMediaUrl` 带令牌取 blob。
- `apps/web/src/api-client.ts` 的 `protectedMediaPath` 曾因相对基址 `/api` 触发 `new URL` TypeError 恒返回 null，令所有生成媒体 401；已修（提交 `7eca1ff`）。
- 工具链：本机 `pnpm` 不在 PATH，用 `corepack pnpm --dir apps/web test` / `exec tsc --noEmit`；Python 测试用 `PYTHONPATH=<repo-root> uv run --project apps/api --with pytest python -m pytest ...`。
- 完整证据、回滚点与遗留项见 `.workbuddy/memory/2026-11-12.md`。

## 学生端验收与跨进程缓存（2026-11-12）
- **文本 + AI 绘画已从真实学生账号跑通全链路**（登录→出图→作品夹→展示墙→公开分享，18/18 验收）。测试学生 `xttest-001`（密码不入库，详见今日日志）。
- 修掉 P0 级 bug：SQLite `CreativeAssetCatalog` 只在启动加载一次，worker 独立进程写库后 API 看不到新作品（作品夹空 / 详情 404 / 展示墙上不了）。已在六个读入口加轻量指纹同步（提交 `ff7f526`）；PostgreSQL 版本来就有 `_refresh()`。线上用 `docker cp` 单文件补丁 + 重启生效，**重建镜像前须确认宿主机源码已同步该文件**。
- 后端全量 457 passed，`test_usage_entry_routes_are_append_only` 是既有失败（与本改动无关）。磁盘清理后 84%（剩 6.4G），11-07 旧回滚标签已删，保留 `pre-media-url-fix-20261112`。

## 作品富化：封面 / 简介 / 标题 / 课件（2026-11-13~14 上线）
- 提交 `f63348d`(主体 57 文件) + `cac69e6` + `1d35367` + `d75f14b`。后端基线**905 passed**（旧的 458 已过时）。
- 线上 58 件已回填完成：标题 36 改写（22 件原生正常）+ 16 件兜底由 DeepSeek 起名、简介 58 件全 AI、封面 55 件（46 AI 生图 / 9 原图 / 3 视频走首帧）。展厅 38 件公开，封面匿名 200。
- 封面四级回退唯一实现 `apps/web/src/work-cover.ts:resolveWorkCover()`；生成物是**相对 URL** `/generated-assets/…`，绝对 URL 会被 `LEGACY_HOSTS` 判空。
- 标题规则集中在 `apps/api/app/projects/title_normalizer.py`（纯函数零依赖），10 条规则与幂等约束见 `2026-11-14.md`。`title_source` 取值 `legacy/filename_clean/fallback/ai/manual`。
- AI 标题借 summary job 一轮顺带生成，只认 `title_source=="fallback"`。**简介已齐时不会再入队 summary job ⇒ AI 标题不触发**，需容器内直接调 `service._maybe_generate_title(asset)`；**切勿用 force 重排 summary job**，降级路径会用模板句覆盖已有 AI 简介。
- 两个致命坑：① **`enrichment` 是独立镜像标签**，改后端必须 `docker compose build api enrichment` 两个都建，只建 api 会让 enrichment 跑旧代码；② Python 3.11 禁止 f-string 表达式内反斜杠，`ast.parse(feature_version=(3,11))` 拦不住，必须用真实 3.11 镜像 `compileall` 验。
- 封面提示词三条硬规则（三轮返工换来）：**简介一律不进封面提示词**（版式描述会让模型整页画满假汉字）；标题只能当「题材提示」不能裸写 `主题：`；构图限单场景并禁掉书本内页/卡片墙/九宫格/对话气泡，webpage/document 另禁浏览器外框。图片请求必须对 doubao 传 `watermark: False`，否则右下角带「AI生成」。
- **`cover_prompt` 有缓存**：`_process_cover` 优先复用库里存的旧串，改提示词不生效。重出封面必须先 `apply_enrichment(cover_prompt="")` 再 `enqueue(..., "cover", force=True)`。
- 后端基线已到 **1057 passed**（458 / 843 / 905 / 913 / 925 / 959 / 1042 都是历史值）。
- 快照：`/data/platform.db.pre-enrich-20261113.bak`、`/data/platform.db.pre-title-20261114-0411.bak`。

## 课件链路与简介防编造（2026-11-14 上线）
- 课件链路五步已真实跑通（上传→抽内嵌图当封面 `doc_embed`→抽目录→匿名下载→展厅预览）。`work-document-preview.tsx` 不是死代码，`gallery/[id]` 在用。
- 简介防编造两处（`6d0ff59` 课件 / `ff37050` 全 kind）：`_outline_text` 带上每页要点；`SUMMARY_STRUCTURE_BY_KIND["document"]` 换「分成哪几个部分 / 什么场景用 / 一个特点」；`SUMMARY_PROVENANCE_RULE` 要求「每个具体元素有出处才写」；`_material_is_thin` 在无提纲且标题+原话<20 字时把篇幅降到 60–90。
- **webpage 现在有材料了**（`e25166f`~`e3b0c9f` 一串提交）：`prompts.page_digest(html)` 把正文压成 ≤400 字「可见文字：… | 页面组成：…」，经 `service._page_digest_for(asset)` 传进 `summary_prompt(page_digest=...)`，同时作为 `summary_violations(material=...)` 的出处。三条硬约束：① 只取前 2MB，**不足 20 字且可见文字为空时改取尾部 2MB**（单文件 SPA 正文常在文件末尾：水浒外传 6.3MB 首个中文串在 @6,343,750）；② 兜底抽串要过 `PAGE_CJK_RUN_DENYLIST`（42 个代码词），否则简介会写成「业务脚本一上来就要先用它，解完即丢弃」；③ emoji 与 `‹›▣▲■□◆●○＋－★☆♪♫` 必须剥掉，**箭头保留**（校验器 `_EMOJI_PATTERN` 已移除 `2190-21FF`），否则模型照抄 → 判「含 emoji」→ 降级模板句。
- 线上 40 件网页作品：**38 件 AI 简介 + 2 件人工**（一年级数学、广西英语，正文只在 data.js/app.js 里，`content` 存的是 666B/722B 壳页，已 `summary_locked=1`）。重排后字数 69–120，零件降级。
- 线上 40 件网页作品：31 件有 `content` 正文、8 件原来没有但**页面一直托管在 `apps/web/public/imported/`**（`preview_url` 指向 `/imported/…`，点开能玩），9 件空壳未公开。**`content` 为空不等于作品打不开**——有 `preview_url` 时渲染走 iframe src，`content` 只是兜底；我曾据此误判并白搭了一套 `/pbl/` 托管，已撤除。
- 已把这 8 件的入口 HTML 回填进 `content`。但 **SPA 类（一年级数学、广西英语）正文全在 data.js/app.js**，`page_digest` 只见 14 个字符，要写好简介需让 digest 连本地 script 一起读。
- nginx 配置备份不能放 `sites-enabled/`（会被加载，报 `duplicate listen options`），放 `/etc/nginx/backups/`。
- **服务器连 PyPI 会间歇失败**（`No matching distribution found`），构建失败后 `up -d` 会用旧镜像重建容器且显示 healthy。必须 `grep` 容器内新常量确认；应急用 `docker cp` 单文件 + `docker restart`，但镜像会与容器不一致，下次构建前用三方 sha256 核对。
- **`docker cp` 补丁必须整目录补，且要验 service 层**：2026-11-14 只补了 `prompts.py` 没补 `service.py`，`_page_digest_for` 不存在 → 摘要压根没进提示词 → 29 件在无材料条件下重写，全是「页面呈现了与…相关的内容」这类空话。判断依据不能只看 prompts 有新常量，要 `hasattr(EnrichmentService, "_page_digest_for")` 一起验；补 `enrichment/` 整目录 + 清 `__pycache__` + 重启才对。
- **`docker compose build` 曾「极慢」**（pip 层不命中缓存 + pypi.org 12s 超时，实测 1h20m）。**已修 `180f755`**：`infra/docker/api.Dockerfile` 改用腾讯云内网源 `https://mirrors.cloud.tencent.com/pypi/simple`（实测 49ms），完整构建 **18s**。判断构建完成与否只看 `docker images --format "{{.CreatedSince}}"`，别看 SSH 有没有输出（输出阶段可能被 reset 而构建其实已完成）。
- **禁止在生产容器里跑 `build_worker()` / 全量 catalog / 读大 `content` 的 ad-hoc 脚本**：catalog 会把 58MB 级正文全载进内存，实测把 `api` 的 uvicorn OOM 掉（`dmesg` 有 `Out of memory: Killed process ... (uvicorn)`），站点约 1 分钟不可用，靠 restart policy 自愈。验证一律走外部 `curl`、`mode=ro` 单行查询、或本地单测。
- **比对容器与宿主机源码时先 `LC_ALL=C sort`**：两边 `sort` locale 不同，直接 diff `sha256sum` 输出会冒出 50 多条假差异，内容其实全等。2026-11-14 复核结果：121 个 py 文件 0 差异，两个容器都一样。
