# 星芽 AI 创作岛｜项目长期记忆

> 细节见 `YYYY-MM-DD.md`；全文见 `MEMORY-archive-2026-11-14.md`。

## 1 形态与基线
- 仓库 `hioo999/xiao-edu-ai`（gitee 同名自动推）；Next.js 15+TS / FastAPI+Py3.11 / SQLite+本地文件；Compose：api·worker·enrichment·backup·web。
- 需求文档多代并存：**排期基线只认 `docs/teaching-operations-plan.md`**（阶段 1 完成、3~6 待实施）；旧的 `docs/plans/2026-09-22-*` 已失效。
- 架构已变更不算欠账：PG/Redis/COS/Celery→SQLite+本地文件；AgentScope 是可选适配器（`AGENTSCOPE_AGENT_FACTORY`）；Skill/MCP/知识库后台页按 V1 从导航隐藏。

## 2 部署与运维
- 生产 `shaoer.seaai.com.cn`→`106.53.105.40`；SSH `ubuntu`+`~/.ssh/id_ed25519`（root 被拒）；代码 `/opt/shaoer.seaai.com.cn`（**非 git**，靠 rsync）；Compose 项目 `shaoerseaaicomcn`，卷 `shaoerseaaicomcn_platform-data:/data`；nginx 反代 `/api/`→8001、`/`→3001。
- 上线 `up -d api web worker backup`（+enrichment）；**绝不启 compose 里的 caddy proxy**（抢 80/443）。同步只对 `apps/web/app/` 用 `--delete`；`public/` 的 3GB 资源、`.env`、7 个静态挂载不能删。
- 改后端必须 `build api enrichment` **两个都建**。`api.Dockerfile` 已用腾讯云内网 pip 源，构建 **18s**；成败看 `docker images --format "{{.CreatedSince}}"`，别看 SSH 输出。
- **禁止在生产容器跑 `build_worker()`／全量 catalog／读大 `content` 的脚本**：58MB 正文会撑爆内存，实测 OOM 掉 api 的 uvicorn，站点约 1 分钟不可用。验证走外部 curl、`mode=ro` 单行查询、本地单测。
- 比对容器与宿主机源码先 `LC_ALL=C sort`，否则 locale 差异造假 diff；nginx 备份放 `/etc/nginx/backups/`，别放 `sites-enabled/`。

## 3 作品富化（封面/标题/简介/课件）
- 封面唯一回退 `apps/web/src/work-cover.ts:resolveWorkCover()`；产物是**相对 URL** `/generated-assets/…`（绝对 URL 被 `LEGACY_HOSTS` 判空）；导入件走 `/imported/…`。
- **`content` 为空 ≠ 打不开**：有 `preview_url` 时渲染走 iframe src，`content` 只是兜底；「查看源码」接口会原样吐 `content`，别拿打包版覆盖。
- `CreativeAssetCatalog` 常驻 API 进程，按指纹（标题/简介/封面/正文长）变化重载；worker 写库靠此生效。
- 标题规则在 `title_normalizer.py`；`title_source`=`legacy/filename_clean/fallback/ai/manual`。AI 起名只认 `fallback`（随 summary job 跑）：简介已齐不入队，须直接调 `service._maybe_generate_title()`；**切勿 force 重排 summary**，降级会覆盖成模板句。
- 简介材料：课件走 `_outline_text`；网页走 `page_digest(html)`→`_page_digest_for()`→`summary_prompt(page_digest=)`，同作 `summary_violations(material=)` 出处。
- `page_digest` 三条硬约束：① 取前 2MB，可见文字<20 字改取**尾部 2MB**；② 兜底抽串过 `PAGE_CJK_RUN_DENYLIST`（42 词）；③ 剥 emoji 与 `‹›▣▲●★☆♪`，**箭头保留**（校验器已移除 2190-21FF）。
- SPA（一年级数学、广西英语）正文在 `data.js`，digest 只见 `<title>` → 人工简介（`summary_locked=1`）。
- `cover_prompt` 有缓存，重出封面先 `apply_enrichment(cover_prompt="")` 再 `enqueue(...,"cover",force=True)`。封面提示词三禁令：简介不进、标题只当题材、构图限单场景；doubao 必须 `watermark: False`。

## 后台皮肤（2026-11-19 定稿）
- 视觉语言：**玻璃拟态**——森林绿 `#1F4D3A` 主色 + 天空蓝到暖米的固定渐变底 + 半透明白卡片。参考图风格，海鸥确认后落地。
- `apps/web/app/admin/admin-ui.css` 顶部 `:root` 是唯一来源，**换值不换名**：`--adm-blue` 仍是主色变量（值为森林绿），别为了"语义正确"改名，会牵动上千处选择器。
- 新增玻璃三件套 `--adm-glass / --adm-glass-stroke / --adm-glass-blur` 与 `--adm-sky`、`--adm-gutter`；圆角 `--adm-r-sm/md/lg/xl` = 8/12/18/22。
- 三条硬约束：① `.admin-shell` **不要写 `background-size: cover`**（多图层会把 radial 拉变形，上半屏被白雾洗掉）；② 表格保持接近不透明，长文本可读优先；③ 暗色里亮色写死的白色字面量（按钮底/表格底/tab 轨道/输入框）必须逐块覆盖，token 翻不到。
- 本地真实数据预览：`next dev` + 本地 API，Playwright `route.fetch` 补 CORS 头（等价线上 nginx `/api` 反代），再插 `access_sessions` 的 sha256 会话免登录。API 本身不开 CORS，"连接异常"是预期。
- 细节见 `docs/admin-refactor.md` 第 14 节。

## 后台重构基线（2026-11-19 收尾）
- 主线已 100% 收尾：5 组 10 项导航、token 单一来源、组件层、七面板重写、暗色/默认明亮、玻璃皮肤、视觉回归入库。排期细节见 `docs/admin-refactor.md` 第 13~15 节。
- **改密码 ≠ 改库**：`AuthService._users` 是进程内缓存，直接 `update platform_users` 旧密码仍可登；要么调 `POST /auth/password`（本人，会吊销全部会话），要么改库后 `docker compose restart api`。
- 平台管理员被 `staff/{u}/reset-password` 排除（不能管 platform_admin，也不能操作自己），自助通道只有 `/auth/password`。
- **覆盖层一律实底**：抽屉/确认框/toast 用 rgba 半透明，在浅色页面看不出问题，生产上顶栏白色药丸会透出重影。模糊只给贴在页面上的卡片。
- 外壳挂在 `admin/layout.tsx` 的 `AdminChrome`（`/admin/sign-in` 跳过），页面不要再各自包 `AdminShell`，否则点导航整页重建；站内跳转用 `next/link`。
- 视觉回归 `apps/web/e2e/admin-visual-regression.spec.ts`：11 路由 × 3 档零溢出 + 皮肤几何 + 亮暗刷新保持。

## 作品三态（2026-11-20 补 M8）
- 迁移表原只有 M1–M7，**缺「已发布→已下架」**；`machine.reject()`（M5）要求 `pending`，已发布作品点「下架」必 409。已补 `AssetStateMachine.takedown()`（M8，`approved→rejected`，不动 `featured`），路由在 `state=rejected` 时按起点分流。恢复走 M6→M2→M4（重新送审→发布），无新端点。
- **`asset_payload` 必须带 `reviewNote`**（列表也带）：学生/老师要知道作品为什么被退。批量审核也接受同一句理由。展厅下架是必填理由抽屉；老师审核页、学生「我的作品」、管理端作品库三处都要显示。`resubmit` 会清空旧理由。
- 教训：全载荷等比对的旧断言撞了新字段，正确做法是补期望值，不是删字段。

## 整包作品（2026-11-21）
- `POST /works/upload-folder`（逐文件 `files`+`paths`）→ `PublicWorkStore` 解包到 `PUBLIC_WORK_STORAGE_PATH/<asset_id>/` → `GET /public-works/<asset_id>/<path>` 只读托管；purge 连目录删。
- **预览令牌必须在路径里**：`/public-works/<id>/<sig>/<entry>`，HMAC 现算不落库。放查询串时 `css/`、`js/` 全是 404 —— 相对引用解析保留目录、丢掉查询串。`?t=` 只留作 curl 调试。
- 前端 `publicWorkPreviewUrl()` 只补 API 基址，别再拼 token；库里 `previewUrl` 存干净地址，载荷出站才签名（`display_preview_url`）。
- 作品库行内已补「删除」（`deleteWork` 软删+确认框）；**`confirm.ask()` 必须配 `{confirm.node}`**，漏了就是「点了没反应」。
- 视觉回归 `admin-visual-regression.spec.ts` 用 `page.route` 断跨源请求：假令牌若拿到 401 会被 `session-expiry.ts` 踢回登录页。

## 在途任务处置（2026-11-22）
- 账号停用/到期后，**排队中的生成任务由 worker 取消并退回预留**（`apps/api/app/media/account_gate.py` → `worker._cancel_unusable_owners`）；已在供应商那边跑的（有 `external_task_id`）不掐，跑完照常入库结算。取舍：钱已花出去，掐断是双输。
- 判定必须放 worker，不能挂后台停用入口：停用有三条路（staff/provisioning/交接）加「到期」这条不操作的，挂 hook 必漏。`MediaOwnerGate` 每次现查 `platform_users`，**不要复用 AuthService 的进程内缓存**（缓存里还是旧副本，正是要防的 bug）。
- 查不到账号 → 不动任务（库清空/迁移中间态不能当全网封号）；gate 抛异常 → 本轮照常执行，绝不清空队列。
- `POST /media/jobs/{id}/operations/retry` 在主人停用/到期时直接 409，别让老师看到「排队中→秒失败」。
- **worker 容器默认日志是空的**：`main()` 里没 `configure_structured_logging()` 时 INFO 全丢，`docker logs` 0 行 —— 取消任务、失败原因都没痕迹。已在 `main()` 开头接上（与 API 同一套 JSON 格式）。

## 提交幂等（2026-11-22）
- `POST /media/jobs` 已接 `Idempotency-Key`（`usage/idempotency.py`，与 `agents/dispatch` 同一套）：键 → 24 位哈希 → 任务号 `job-<哈希>` 确定，同键重放查得到原任务、账本预留复用同一 id；缓存（10min）未命中再查库，多副本/重启兜得住。`/media/jobs/batch` 刻意不带键（要 N 张独立候选）。
- 前端 `createMediaJob` 每次调用生成新键（`crypto.randomUUID`，降级时间戳+随机）。**将来做自动重试必须复用同一个键**，否则幂等白做。
- `api_route(methods=["GET","HEAD"])` 会撞出重复 operationId（Starlette 自动补 HEAD）；只写 GET 又不补 HEAD（FastAPI APIRoute 与 Starlette Route 行为不同）→ HEAD 用 `add_api_route(..., include_in_schema=False)` 单挂。`public_works.py`、`files.py` 两处已改。

## 班级归属两个真相源（2026-11-22）
- 学生属哪个班有两处：`classroom_memberships`（带时间范围的历史）与 `platform_users.class_id`（账号当前值）。`TeachingAccess` 取值是「活动成员关系优先、账号班级兜底」。**任何改班级的动作必须两处一起走**，只改一边都会骗人：只断关系 → 兜底把旧班捡回来；只清账号 → 历史里仍是「在读」。
- 退班 `POST /classrooms/{id}/members/{sid}/withdraw`：关关系 → `set_class(None)`，失败用 `reopen_membership` 补回来（joined_at 不变）。两处各开各的 sqlite 连接，跨不了真事务，是「顺序 + 补偿」。退班 ≠ 停用（账号能登、作品积分不动）。
- 存量回填 `classrooms/backfill.py` 只在生产构造时跑（注入 manager 的测试夹具不动）。只补「班级存在 + 无活动关系」；**班级不存在的只 warning 不补**，也不自动清悬空 `class_id`、不自动建课堂 —— 与「查不到账号不动任务」同一条理由：库只恢复一半时自动修等于把全校变未分班。
- 遗留：线上 `xttest-001` 挂在不存在的 `xt-e2e-class`，本地 30 人挂不存在的 `class-001`，都要人工决定（清班号 or 建真实课堂后入班）。

## 4 环境与验证
- 本地：`PLATFORM_DB_PATH=var/platform.db python -m uvicorn apps.api.app.main:app --host 127.0.0.1 --port 8000`。
- 后端 `PYTHONPATH=<repo> uv run --project apps/api --with pytest python -m pytest apps/api/tests -q`，基线 **1111 passed**；前端 `corepack pnpm --dir apps/web test`（207）/ `exec tsc --noEmit`。
- 后端测试里管理员走 `/auth/admin/login`，学生/老师走 `/auth/login`，两个入口互拒对方角色（写用例时最容易踩）。
- Py3.11 禁 f-string 内反斜杠，`ast.parse` 拦不住，须用 `python:3.11-slim` 跑 `compileall`；查路由走 `create_app().openapi()["paths"]`。
- 供应商：`PROVIDER_ENCRYPTION_KEY` 本机与线上同一把，跨环境只传密文；compose 读 `PUBLIC_APP_BASE_URL=/api`（不是 `PUBLIC_API_BASE_URL`）；生成物 401 是设计，前端 `useWorkMediaUrl` 取 blob。线上仅 deepseek-chat + doubao-seedream，音视频与音乐空（`volc_music` 未部署）。真实供应商、收费音视频与外网压测一律单列，不能模拟代替。

## 创作端视觉轨道（2026-11-15）
- 统一变量 `--creation-rail: 1400px` / `--creation-pad: clamp(14px,3vw,36px)` 定义在 `.creation-surface`（`apps/web/app/components/creation-surface.css`）。页头、`.workspace-grid`、`.student-agent-layout` 一律 `width:100% + max-width:var(--creation-rail) + margin-inline:auto`；创作端与智能体端宽屏用 `padding-inline: max(pad, (100% - rail)/2)` 居中。
- **不要在 flex/grid 容器里只写 `max-width` + `margin:auto`**：auto 外边距会让元素放弃 stretch、按内容收缩（页头曾只有 838px，网页创作页预览区在 1440 视口被挤到 306px）。新容器必须显式 `width:100%`。
- 内边距约定：页头内部左右 22px、面板内部左右 16px、页头到内容 14px、页面底部 16px。改完用 `getBoundingClientRect()` 核对页头与内容的 left/right 是否相等。

## C 端样式基线（2026-11-22 第二轮收尾）
- **`globals.css` 只有一套 token**：12 个 `--island-*`（ink/copy/blue/blue-deep/shade/pink/success/warning/card/line/line-soft/shadow）。`--admin-*`（冷蓝旧后台）已整体删除。`--adm-*` 只在 `admin-ui.css`，**随 `/admin/*` 才加载**，globals 里别引用。
- 全站焦点环统一 `var(--island-blue)`；`#fff` 保留字面量（102 处，既当底又当反白字，抽变量会错位）。
- **删 CSS 必须用指纹验证**：`tools/style-fingerprint.mjs`（`before`/`after`/`diff`）对 44 路由全元素取 23 属性，差异若只出现在 `<script>` 索引与 `nextjs-portal` 即为零回归。截图看不出这类回归。
- **判死 class 要双源**：DOM 实采 ∩ 源码字面量，且必须保护「BEM 块名在源码出现」与「模板 `${` 前拼接前缀」——`chat-bubble--${role}` 这类 grep 不到字面量，空态页面也看不见，只靠单一来源必误杀。
- 状态类不能单独当宿主：`.dead-host.is-active` 的宿主死了，规则也该删；但只有状态类的选择器（`.is-active`）不动。
- **交互态是审计盲区**：`hover-audit.mjs` 补扫。装饰用的亮度色（亮青、粉红）绝不能当 hover 文字色，浅底上必然 1.4~2.9:1。
