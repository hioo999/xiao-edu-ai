# 范围冻结与后续排期（2026-11-05）

> **状态**：生效
> **最后核对**：2026-11-06
> **说明**：本文档是 2026-11-05 范围收敛后的交付基线。已完成项不再排期；待办项按优先级给方案与工期，未经验证的条目标注「需核实」，不得当作结论直接排产。（2026-11-06 复核：本文是当前交付基线。）

## 一、本次收敛的目标

把三条真实主线打通成一个闭环，其余一律让位：

1. **学生**创作能出成品（图 / 音 / 视频 / 网页 / 文字），成品可看、可分享、可展示。
2. **教师**能管理学生、管理学生作品、看课件讲课、批量审核。
3. **管理员**能在后台把所有功能配置起来。

凡不服务于这三条的能力，能删则删；删不掉的降级隐藏，不进主导航。

## 二、已执行：下线的能力

| 能力 | 处置 | 说明 |
|---|---|---|
| 专家团 | 整体删除 | 前端 `/expert-team`、后端 `expert_teams` 与 `POST /expert-teams/run` 全部移除 |
| Skill 管理界面 | 删除界面，保留运行时 | `/admin/skills` 移除；`tool_policy.py` 等适配层保留，供智能体内部调用 |
| MCP 管理界面 | 删除界面，保留运行时 | `/admin/mcp` 移除；无真实 MCP 服务接入 |
| 知识库管理界面 | 删除界面，保留运行时 | `/admin/knowledge`、`/teacher/knowledge` 移除；`knowledge/catalog.py` 保留，文案生成仍用 |
| 家长端 | 整体删除 | 前端 `/parent`、`/admin/parents`、`/teacher/parents`；后端 `parents` 模块；角色模型去掉 `parent` |
| 3D 首页组件 | 删除 | `creative-book-3d.tsx` 及沙箱预览策略一并清理 |

角色模型收敛为四种：`platform_admin` / `organization_admin` / `teacher` / `student`。
后台导航从 8 项扩到 19 项（每项配置能力都可进入），再随上述下架收敛到 16 项。

## 三、已保留并确认可用

| 能力 | 证据 |
|---|---|
| **小游戏**（6 款） | `apps/web/app/play/page.tsx` + `apps/web/src/games.ts`；`/games/*` 静态资源在位 |
| **示例作品展示** | 本地库 `creative_assets` 有 34 件 `is_example=1` 且 `approved`，`/showcase` 正常读取 |
| **灵感库** | 新增 16 条平台级种子（`apps/api/app/inspiration/seeds.py`），幂等写入，本地库已生效 |
| **积分与计费** | `apps/api/app/usage/credits.py`（预付费 credits + 媒体费率）、`charging.py` |

## 四、本次修复的两个「页面是空的」根因

| 现象 | 根因 | 修复 |
|---|---|---|
| 学习报告页全空 | `recordLearningEvent()` 已实现但**零调用点**，`learning_events` 表恒为 0 行 | 在 `apps/web/app/courses/page.tsx` 的 `markCourseComplete` 与 `sendHomework` 中接入 `lesson.completed` / `homework.submitted` |
| 灵感货架为空 | `inspiration_cases` 表 0 行，无任何种子 | 新增 `inspiration/seeds.py`，16 条平台级（`PLATFORM_SCOPE="*"`）种子，按批次标记幂等写入 |

> `learning_events` 目前仍为 0 行，属正常——需要真实走完一节课才会产生数据。验收时用真实账号走一遍即可。

## 五、经复核后**判定不需要改**的两项

这两条原计划列为待办，核对代码后确认不成立，从排期中移除。

### 1. 转班授权快照（原 P0-1，撤销）

原担心：学生转班后，旧班作品仍被旧教师管理、新教师看不到。
复核结论：**授权口径本身是自洽的**。`apps/api/app/classrooms/routes.py:260` 的入班接口在写成员记录的同时调用 `auth_service.set_class()`，因此 `user.class_id` 与 `classroom_memberships` 中的活动记录始终一致，不存在两个真相源。

转班后的行为是：学生作品自动归入新班级、新教师可见可管，旧教师失去权限。这是**教学连续性的正确取舍**（接班老师需要接手学生的全部作品档案），不是缺陷。若将来要按「学期档案」严格隔离，再引入 `class_id` 快照列，届时属需求变更而非补漏。

### 2. 首页展示墙排序（原 P1，撤销）

首页固定取 8 条、固定 `popular`；`showcaseSort` 只作用于 `/showcase`。这是「首页精选」与「作品广场」的产品区分，保留原样。

## 六、待办与排期

工期按「一人 + AI 工具」口径估算。每项都必须带验收标准，验收说不清的不排。

> **2026-11-05 晚修订**：核对代码底账后修正了工期估算。原估算偏高的原因是把「接口没实现」和「接口有了但界面没接」混为一谈。

### 已发现的一类共性问题：后端接口写好了，前端根本没入口

| 接口 | 状态 | 处置 |
|---|---|---|
| `GET /courses/{id}/export.html` | 零调用方，从界面到不了 | 已在 P1-1 修复 |
| `POST /usage/students/{id}/credits`（积分发放） | `/admin/quotas` 仅 43 行，无任何积分代码；`api-client.ts` 无对应函数 | 并入 P1-3 |
| `GET /usage/credits/mine`（学生查余额） | 疑似同样未接，待确认 | 并入 P1-3 |

后续每接一个新功能，都要先确认「有没有界面能进去」，否则等于没做。

### P1（建议紧接着做）

| 编号 | 事项 | 方案要点 | 工期 | 验收标准 |
|---|---|---|---|---|
| P1-1 ✅ | 课程导出 ZIP / 打印版 HTML | **已完成**。重写 `courses/exporter.py`：带内联样式的自包含 HTML、按课时分组列出课件资源、教师版/学生版两种受众；新增 `GET /courses/{id}/export.zip` 把资源一起打包（同名文件大小写不敏感去重，命名一次算好，保证 HTML 链接与 ZIP 条目必然一致）。**PDF 改走浏览器原生打印**，不引入 WeasyPrint / Chromium 这类上百 MB 依赖 | ~~2–3 人日~~ 实际 1 人日 | 已达成：Playwright 实测离线打开零外链请求、中文无豆腐块、`page.pdf()` 生成 231 KB 中文 PDF |
| P1-2 ✅ | 教学运营阶段 3：课程与课堂闭环 | **已完成**。①**发布版本冻结**：新增 `course_versions` 表，发布时按内容 sha256 冻结快照，班级绑定到具体版本；`list_for_class` 改为返回快照，学生读的一律是冻结版本，教师继续编辑不影响已开课班级；同内容重复发布复用同一版本号。②结课归档：`courses.archived`，归档后保存/发布/恢复版本全部 422、学生提交作业 409，教师仍可读历史进度与作业。③作业可关联自己的作品（三重校验，挂别人作品 403）。④教师端补「退回重做」按钮。课次与提交/退回状态机沿用既有实现 | ~~5 人日~~ 实际 3 人日 | 已达成：12 条用例覆盖版本冻结、幂等、回退、归档三拒、越权挂作品、存量数据回退 |
| P1-3 ✅ | 教学运营阶段 4：积分与预算闭环 | **已有的比预期多**：多层预算（平台/机构/班级/学生四级就近生效）、预留-结算-释放三段式、`reservation_id` 幂等且校验参数一致、超预算前置拒绝 `QuotaExceeded`、发放接口与两条审计。**真正缺**：逐笔流水明细（`usage_committed` 只有累计和，看不出哪次生成扣了多少）、退款（`release` 只能释放未结算预留）、前端发放与余额界面（2026-11-06 复核：三项全部补齐，见阶段 4 复核） | ~~6 人日~~ ~~**2.5–3 人日**~~ 已完成 | 每笔扣费有唯一流水号且不可改；重复请求不重复扣；退款后余额与流水一致；后台能发放积分、学生能看到余额与明细（2026-11-06 复核：实际达成证据——逐笔不可改流水 `apps/api/app/usage/service.py:41-68,242-259`、退款 `apps/api/app/usage/service.py:543-624`、后台发放与余额 `apps/web/app/admin/quotas/page.tsx:249-319`、学生余额与明细 `apps/web/app/student/reports/page.tsx:48-57`、期初结转 `POST /usage/entries/opening-balance`） |

### P2（后续）

| 编号 | 事项 | 方案要点 | 工期 | 验收标准 |
|---|---|---|---|---|
| P2-1 | 教学运营阶段 5：作品运营闭环 | **7 条中已完成 5 条**：两个顺手挖出来的缺陷（分享越权、下载串版本）、分享撤销入口、回收站、外部作品分类。**剩三态分离与版本审核**，单独立项 | ~~5 人日~~ 已交付约 8.6 人日，余下 **9–14 人日**（见下方 P2-1 分解） | 学生删除的作品进回收站可恢复；撤销分享后原链接立即 403；教师上传不再被标成「同学作品」 |
| P2-2 | 教学运营阶段 6：运营与综合验收 | **六段全部收口，P2-2 完成**。①成本归因报表：北京日界、PG 侧两个 500/静默 0、`entry_filters` 的 `until`/`before` 互斥、`basis` 最弱依据与口径说明均已落地；②备份恢复：前缀匹配、7 个存储根、`.env` 密钥与 `.alt.*` 归档、密钥环、manifest 校验、`rekey_providers.py` 全部落地；首轮演练暴露 3 个完整性缺口，已加固为 `platform-backup/3`（`members`+`files` 逐成员校验、旧包默认拒绝须 `--allow-unverified`），独立 QA 从零回归 20/20 负向 + 38 单测 + 反向验证全过；**随后在真实 109 MB 库只读副本上完整预演**（7/7 根、1.2 GiB，备份 36.17 s / 恢复 18.76 s，528 条逻辑断言 0 失败，起真实 uvicorn + 16 条真实 HTTP 断言 0 失败）；③附件路径可移植；④`asset_routes.py` 404 + `inline` RFC 5987；⑤预留启动清扫（按下方四条决策）；⑥worker 单点兜底、`/usage/report` 参数契约统一；⑦**全角色 E2E 一条链**（`tests/e2e/test_full_classroom_loop.py`，单函数单库六段：管理员配置 → 教师备课讲课 → 学生出成品 → 下载展示 → 教师管作品 → 管理员看用量，真实 `ModelGateway` + MockTransport 让计费走业务代码，两次反向验证均红）。全量：**654 passed / 4 skipped / 0 failed**，前端 **90/90**，tsc **0 错误**，`-uall` 内容哈希跑前跑后同为 `2563303aa119a050`。**边界**：真实 `var/` 本身从未被写入（演练全在副本）、真实供应商/PG/真实账号、`rekey --apply`、`--keep` 剪枝触发、并发快照、展示媒体 inline 仍未验；示例/小游戏静态素材仍待人工核实。逐条证据见 `docs/audits/2026-11-06-p2-2-findings.md` 第四～六节 | 4 人日，实投约 2.5 人日 | ✅ 备份文件能在空库上完整恢复（合成数据 + 真实库副本）；✅ 全角色 E2E 一次跑通；✅ 成本可按机构/班级/学生归因 |
| P2-3 ✅ | 死代码清理 | **已完成**。`packages/contracts`（7 个 TS 文件、无 `package.json`、pnpm 不认它是 workspace 包、业务引用为 0）已删除；`docs/operations/agentscope-runtime.md` 加状态头标注「实验性可选适配器，生产环境未单独验收前勿启用」 | ~~0.5 人日~~ 实际 0.2 人日 | 已达成：残留引用 grep 为空 |
| P2-4 ✅ | 文档治理 | **已完成**。9 份需求文档加统一状态头（已被取代 / 已废弃 / 生效 / 待评审 + 代际 + 最后核对），`docs/index.md` 重写为真实索引 | ~~0.5 人日~~ 实际 0.2 人日 | 已达成：`architecture.md` 死链与脚手架残留清零 |

### P2-1 分解（2026-11-05 调研后的真实底账）

五个子项成熟度差异极大，且里面藏着两个现成缺陷。

| 子项 | 现状 | 工作量 | 风险 |
|---|---|---|---|
| **分享链路越权**（缺陷）✅ | **已修**。`sharing/routes.py` 增加 `share_is_publishable()`（必须 `approved` 且 `visibility=="organization"`），创建分享返回 422，公开页与媒体端点二次校验也改用它，一律 404 不泄露状态。注意：有一条既有集成测试原本就拿 `private` 作品去分享并期望成功，**等于把缺陷当契约**，已订正 | ~~0.5 人日~~ 0.7 人日 | 已解决 |
| **下载串版本**（缺陷）✅ | **已修**。`CreativeAsset` 新增 `version_id`，生成网页作品时记下版本；下载兜底改为按 `version_id` 精确匹配，匹配不到返回 404「作品文件缺失且版本已不存在」，不再拿别的版本冒充。存量 `version_id` 为空时仍按标题兜底 | ~~0.5 人日~~ 0.7 人日 | 已解决 |
| 分享撤销 | ✅ **已补齐**。后端原本就完整（创建/撤销/公开读取/media 代理，撤销实时生效且响应 `no-store`，有效期 1–720h）。本次新增 `GET /works/{id}/shares` 列表端点、前端 `/works/[id]` 的「已分享链接」区块（撤销按钮 + `window.confirm`）、创建与撤销各一条审计（`work.share_created` / `work.share_revoked`） | ~~1.5–2.5 人日~~ 1.5 人日 | 已完成 |
| 回收站 | ✅ **已完成**。`CreativeAsset` 加 `deleted_at/deleted_by/deleted_reason`，软删除后 `get()` 一处拦截即让下游全部自动 404；新增 `GET /works/trash`、`POST /works/{id}/restore`、`DELETE /works/{id}/purge`。软删只打时间戳、保留文件与互动数据，并**自动撤销该作品的所有分享链接**；`purge`（仅平台管理员）才做真正级联，补齐了原本缺失的 `showcase_media` / `deployments` / `interactions` / `share_links` 四处删除方法。备份脚本从 2 个目录补到 6 个 | ~~3–4 人日~~ 3 人日 | 已完成 |
| 外部作品分类 | ✅ **已完成**。`CreativeAsset` 加 `origin`（`student` / `teacher_upload` / `platform`）与 `origin_ref`（教师上传记原始文件名），SQLite 与 Postgres 双份建表 + `add column` 迁移 + 前缀启发式回填（幂等，带 `origin='student'` 条件）。`/works/showcase`、`/works/review` 加 `origin` 过滤；`/admin/assets` 加「来源」列与来源筛选。顺带修掉两个缺陷：教师上传原先全塞进同一个 `upload-{owner}` 项目（改为 `upload-{uuid}`），展示墙原先一律标「同学作品」（改为来源标签优先）。六个写入点显式标 origin 并写成源码守卫测试 | ~~2–3 人日~~ 2.5 人日 | 已完成（11 条用例 + 列对齐守卫 25 列） |
| 三态分离 | **部分**。有 `review_state`(3 值) + `visibility`(2 值) + `featured` + `is_example` 四字段各管一段，**没有草稿/已提交维度**；作品生成即进审核队列，老师看到的是学生还在改的东西 | 4–6 人日 | 三个可写审核入口语义不一致（上传时自动上架 / 单条 review / 批量 review），不先统一就会改出绕过路径 |
| 版本审核 | **完全没有**。`HtmlVersion` 无审核字段，`CreativeAsset` 原本连 `version_id` 都没有（本次修下载缺陷时补上）；审核挂在 asset 快照上，出新版本旧版不下架，审核队列会堆同一作品的多个副本 | 5–8 人日 | 存量 asset 无版本可对；`html_service._persist` 是全删全插，版本主键不稳 |

**执行顺序**：先修两个缺陷（安全与审核失效，半天见效），再补分享撤销入口（后端已好只差界面），然后回收站，最后三态分离与版本审核。

**前五项已交付（2026-11-06）**，剩下只有三态分离与版本审核。

三态分离与版本审核**不跟前五项混在一批做**。它们要改动 10+ 个读取点和 3 个语义不一致的写入入口，仓促改会把一个正在正常工作的产品改坏。这两项单独出设计、单独验收。

### 外部作品分类的两个口径（已定，别再来回改）

**1. `?origin=` 传未知值 = 不过滤，不报 422。**

理由：这是只读筛选，非法值返回空列表会让老师以为作品丢了；前端也不会发任意值（下拉只有三项）。`origin=`（空串）、`origin=all` 同样等价于不传。要收紧成 422 随时可改，但当前不收紧。

**2. 被精选的教师上传作品仍会出现在展示墙「老师精选」区块，卡片标签写「教师上传」。**

语义上是对的：老师确实精选了它，但它不是同学做的。区块归属看 `featured`（排序/分区概念），卡片标签看 `origin`（来源概念），两个维度没合并。若要「教师上传一律不进精选区块」，属于三态/来源彻底分离那一批，不在本次范围。

### 明确不做

- 不重建 PostgreSQL / Redis / 腾讯云 COS：SQLite 单机 + 本地文件已满足当前规模（本地库 114 MB，真实数据在跑）。
- 不重新设计学生端视觉。
- 不恢复专家团、Skill / MCP / 知识库管理界面、家长端。
- 不做实时协作、多端同步、离线优先。

### 已知缺口（不是遗漏，是取舍，要记住）

**1. 作业关联作品只记 `assetId`，不记作品版本。（2026-11-06 复核：已补齐）**

`CreativeAsset` 本身没有版本概念：网页作品的历史在 `HtmlGeneration.currentVersion` 与部署记录里，媒体作品就是一份文件，不存在「asset 的某个版本」这个可引用实体。

后果：学生提交作业后又修改了同一件作品，老师点进去看到的是**当前**状态，而不是提交那一刻的样子。在教学场景里这意味着可能按错误的成品打分。

最小补齐方案（不做大改）：给 `homework_submissions` 再加一列 `asset_version`——网页作品存 `HtmlGeneration.currentVersion` 的版本标识，媒体作品存空串并在批改界面标注「该作品提交后已更新」。不引入新表，不新建 `asset_versions` 体系。

（2026-11-06 复核：最小补齐方案已按原样落地。`homework_submissions.asset_version` 列 + SQLite/PG 双份迁移见 `apps/api/app/courses/learning.py:36-38,52-55`；提交时 `version_at_submission()` 快照定义在 `apps/api/app/courses/learning_routes.py:87`、调用在 `:139`（`:74-113` 为 `live_asset_version` / `version_at_submission` / `current_versions_for` 三个辅助函数）；`submission_payload` 在 `apps/api/app/courses/learning.py:213-222` 返回 `assetVersion`/`assetOutdated`（`:222`）；前端批改页「该作品提交后已更新」提示见 `apps/web/app/teacher/courses/[id]/page.tsx:319`。上方「后果」段保留为历史问题陈述。）

**2. 课程归档后学生侧进度上报返回 404 而不是 409。**

归档会删除班级绑定（严格落实「从所有班级下架」），所以 `PUT /learning/progress/{course_id}` 查到的是「课程不存在」而非「课程已结课」。学生提交作业的 409 走的是另一条判定（先查 live course 的 `archived`），行为正确。这个不一致只在学生停留在已打开页面时才会遇到，暂不单独造文案。

**3. Postgres 路径无自动化覆盖。**

`PostgresCourseCatalog` / `PostgresLearningStore` / `PostgresCreativeAssetCatalog` / `PostgresUsageLedger` 的代码与 SQLite 版本保持同步，但测试在无 `POSTGRES_INTEGRATION_URL` 时全部 skip。**若将来真要切 Postgres，必须先补这套集成测试**，不能假设「代码写了就是对的」。

**4. 启动时给学生兜底默认额度，不写账本。（2026-11-06 复核：期初缺口实测为 0，原判断不成立；详见下方订正）**

`main.py:124-129` 对「尚未配置额度」的学生写 100 积分额度（`set_limit`，覆盖式、不写流水）。实证：一次空库恢复启动后 `usage_limits` 从 3 行变 63 行，`usage_entries` 仍是 0 行。后果是「发放了 100 积分」这件事在账本里查无此事，`ledger_invariant()` 的期初缺口因此长期非 0。

两种补法，选一种：① 启动兜底改走 `record_initial_grant()`（会写 `grant` 分录），② 保留现状，靠 `POST /usage/entries/opening-balance` 人工补期初。**注意 `record_initial_grant()` 现有的去重条件是「该作用域只要有任何分录就跳过」，学生只要有过一次扣费就再也不会补上，这个条件本身也要改成「已有 grant 分录才跳过」。** 改之前必须先想清楚存量学生怎么处理。

**改这一段之前必须知道的两件事**（否则会连锁炸）：

- 这段代码包在 `if usage_ledger is None:` 里，而 `tests/conftest.py:11-21` 的夹具和各测试都是显式传 `usage_ledger=`，所以**测试永远跑不到它**。要验证改动，必须在用例里显式 `create_app(usage_ledger=None)` 并预置学生。
- **绝对不要为了让测试覆盖它而把 `if usage_ledger is None` 去掉**：那会让所有测试在 `tmp_path` 里凭空多出一批 100 积分额度，把现有 500+ 用例里所有 `usage_limits` 断言一次性打翻。

**验收口径**：「启动时 `usage_limits` 3→63」这条**只在「不注入 `usage_ledger`」的启动下判定**。用注入账本的方式起服务时播种不会发生、行数不增长，那是正确行为，不是「已修复」。两种启动方式会得出相反结论，验收记录里必须写明用的是哪一种，否则两个人会各报一个数。

**2026-11-06 订正**：本节「后果」段写的「`ledger_invariant()` 的期初缺口因此长期非 0」与下一段「保留现状，靠 `POST /usage/entries/opening-balance` 人工补期初」是 2026-11-05 的推演，2026-11-06 13:30 CST 对 `var/platform.db` 只读实测（wal/shm 均为 0）不成立，原文保留作为历史记录。四点依据：

- `apps/api/app/main.py:109-112` 启动兜底调 `set_limit()`，只写 `usage_limits`（额度上限），不碰 `usage_committed`（已消耗）。
- `apps/api/app/usage/service.py:715-732` 的 `ledger_invariant()` 算的是 `committed − entries_net`，`OPENING_KINDS = ("charge", "refund", "opening")`（`apps/api/app/usage/service.py:69`，SQLite 与 PG 两份 SQL 一致，PG 侧 `apps/api/app/usage/service.py:1146-1155`），`grant` 不参与统计。
- 真实库 `usage_committed` 0 行、`usage_entries` 0 行；抽样 `student-001/002/003` 全部 `limit=100, committed=0, entries_net=0 → opening_gap=0, balance=100, 流水行数=0`，全库缺口恒为 0。
- `apps/api/app/usage/routes.py:424-426` 的 `POST /usage/entries/opening-balance` 在 `gap == 0` 时直接返回 409「无需结转：账目与流水已经一致」，所以「保留现状，靠人工补期初」在当前真实库上走不通。

真正存在的问题是同屏两套数据源：`apps/api/app/usage/routes.py:112-117` 的 `credit_record()` 里 `granted = record["limit"]` 从额度表读、流水明细从 `usage_entries` 读，同一屏「已发放」与「流水明细」是两套数据源；60 个学生每人有 100 额度但流水全空。

D2 / F7 的完整决策选项与真实供应商预算清单见 `docs/plans/2026-11-06-open-decisions-and-budget.md`（本轮新建，待拍板）。

**5. 备份恢复链路的缺陷（2026-11-06 实证，修复中）。**

详见下面「部署链路」一节。

### 部署链路（2026-11-06 实证挖出，不是推演）

一次真实演练：备份 32 秒 → 1.21 GiB → 六个目录全在 → `integrity_check` ok → 表行数与线上一致。**备份本身是好的，恢复链路是断的。**

| 缺陷 | 实证结果 | 修法 |
|---|---|---|
| **恢复脚本从来跑不通** | `restore_platform.py:10` 白名单带尾斜杠，tar 目录成员无尾斜杠 → 判定恒为假 → `ValueError: backup contains an unexpected file`，一个字节都没恢复。新旧格式包都失败。既有测试只测「仅 platform.db」的包，正好绕开目录条目 | 按顶层目录段判成员；显式拒绝 symlink/hardlink/设备文件；加 manifest + sha256 校验；目标非空默认拒绝（要 `--force`） |
| **两把密钥，备份只保一把** | 备份里那把解 deepseek，`.env` 里那把解 doubao，`.env` 不在备份也不在 git。对照实验：只给文件钥匙 → 只加载 deepseek；只给 env 钥匙 → 只加载 doubao。**线上同一时刻只有一半供应商可用**，Docker 走 `env_file: .env`，文本生成很可能全局不可用 | `SecretVault` 改多钥匙（都能解、只用第一把加密）；钥匙候选按 env → env 文件 → `*.provider-key` 去重排序；解密失败改成 error 级日志并把 provider_id 写进消息正文 |
| **找不到钥匙就新建一把** | `main.py:98-104` 钥匙文件缺失时 `generate_key()` 并写盘，把「缺钥匙」升级成「磁盘上多了一把错的钥匙」，正确的再也回不来 | 库中已有供应商加密 Key 时**绝不写盘**，用进程内临时钥匙启动并打 error，宁可本次不可用 |
| **恢复出来的钥匙文件名不对** | 落成 `provider-encryption.key`，应用读的是 `{PLATFORM_DB_PATH}.provider-key` | 恢复时改名落盘 |
| **作品附件存绝对路径** | 169 条里 31 条是绝对路径，`read()` 完全不用配置的 root。实证：恢复副本挪走、删掉文件、从 `/tmp` 启动，下载仍 200 / 67141 字节 | 只存文件名，读取走 root 解析 + 越界防护，存量做幂等迁移 |
| **Docker 下 1.2 GB 作品等于没备份** | `docker-compose.yml:8-11`/`:31-34` 只注入 3 个存储路径，其余 5 个落到容器层 `/app/var/...`，备份容器挂 `/data:ro` 看不到 | api 与 worker 各补 5 个 `*_STORAGE_PATH`；备份目录清单补 `learning` |
| **中文文件名下载 500** | `asset_routes.py:367` 把中文塞进 `Content-Disposition`，Starlette 用 latin-1 编码抛 `UnicodeEncodeError` | 改 RFC 5987（ASCII 兜底名 + `filename*=UTF-8''`） |

**未修、但要知道的**：`model_calls` 表只记 org + provider + capability + outcome，**没有 userId、没有 token 数、没有和 charge 关联的 ID**。所以「哪笔扣费对应哪个模型」目前无法回溯，要等账本加 `provider_id/model_id/input_tokens/output_tokens` 那一步。

### 未释放预留永久占额度（2026-11-06 实证，~~待修~~ 已修复）

（2026-11-06 复核：`sweep_orphan_reservations()` 已在 `apps/api/app/usage/service.py:752-830` 落地并由 `apps/api/app/main.py:113-129` 每次启动调用，判据按第 250-258 行海鸥拍板的四条决策；以下保留原始的缺陷分析与推演过程，作为设计依据留档。）

**这是「学生积分凭空少了」的根因，比账本缺分录严重得多。**

`usage_reservations` 表只有 `reservation_id / scope / scope_id / metric / amount` 五列（`usage/service.py:115`，Postgres `:636` 同构）：

- **没有 `created_at`** → 无法判断任何一条预留是新的还是三个月前的，**要做过期清理必须先加列**。
- **`reserve()` 不写流水，`release()` 也不写**（只 `delete`）。所以预留泄漏了连审计都查不到：学生账上少了积分，流水里干干净净。
- **唯一的兜底在 `media/worker.py:41-46` 的 `recover_stale_running()`**，三个盲区：
  1. 只捞 `RUNNING`，不捞 `QUEUED`。worker 没起/崩了/没部署时，任务永远 QUEUED，`-credits` 预留永久挂着。
  2. worker 整个不在时，这个函数一次都不执行 —— 恰恰是最容易漏的场景。
  3. 文本与 agent 路径零兜底（`models/routes.py:102-129`、`agents/routes.py:171-194` 只有同步 try/except 里的 `release`），进程被 SIGKILL 或部署重启就永久泄漏。

**实证最小复现**（扫 260 个 pytest 临时库）：一条学生额度 100，被 `job-112798cfb8be-credits`(30) 与 `job-9eb22c0e5a42-credits`(60) 两条泄漏锁掉 90，**只剩 10 可用**，而账本里一条流水都没有。泄漏集中在「造了 job 但没有 worker 消费」的用例，正好命中盲区 1。
**注意口径**：这条观察来自**测试临时库**，不是生产库。2026-11-06 只读核查 `var/platform.db`：`usage_reservations` **0 行**，`usage_entries` **0 行**，`usage_committed` **0 行**，而 `media_jobs` 有 6 条 `succeeded`、`creative_assets` 50 件——**账本与业务表对不上，且 `media_jobs` 没有 `created_at` 可以判断先后，无法归因**。所以准确定性是：**机制缺陷已可复现，但在本库尚未咬到人**；不能对外说「学生正在丢积分」。

**reservation_id 前缀可直接反推调用路径**：`text-<32hex>` 文本生成（`models/routes.py:91`）、`agent-<32hex>` Agent 对话（`agents/routes.py:160`）、`job-<12hex>` 媒体任务本体（`media/jobs.py:116`）、`job-<12hex>-credits` 媒体积分预留（`usage/credits.py:71`）。

**修法（已定，待 `usage/service.py` 空出来）**：

1. 加 `created_at`，照 `media/jobs.py:76-96` 的 `pragma table_info` + `ALTER TABLE` 写法，SQLite 与 Postgres 双份。`create table if not exists` 不会给老库补列，必须显式 alter。
2. `release()` 落一条 `kind="release"` 流水，**`amount` 必须为 0**（账本不变式按金额算，给金额会把 `ledger_invariant()` 打歪），`reference=reservation_id`，`note` 写原因。作用是留痕不是记账。
3. **清扫判据不用 TTL，用「job 状态 + worker 心跳」。** 原先想过「TTL 2 小时 + 每次 reserve 之前清扫」，**这个方案是错的**：`reserve()` 是**别的请求**调用的，第 6 个任务入队时会顺手清掉前面还在正常排队的任务。而且预留存活时长 = 排队等待 + 所有重试总时长，排队无上限（并发 1 时第 N 位要等 (N−1)×15 min），单任务最坏执行 3×900 + 2×300 ≈ 55 min，6 个视频排一起合法存活就超过 2 小时。**队列越忙越容易误杀，是设计层面的错，不是参数调不好。**

   正确判据：

   | job 状态 | worker 心跳 | 处置 |
   |---|---|---|
   | job 行不存在 | — | 孤儿预留，清 |
   | **FAILED** 但预留还在 | — | **释放**（学生没拿到东西，退钱正确） |
   | **SUCCEEDED** 但预留还在 | — | **补跑 finalize 扣费，不要 release**（东西已交付，钱要收） |
   | QUEUED / RUNNING | 新鲜（< 90s，用现成 `worker_status()`） | **绝不碰** |
   | QUEUED / RUNNING | 停了 > 5–10 min | 先标 job FAILED，再释放积分 |

   **FAILED 与 SUCCEEDED 必须分开判，合并处理会白送一次生成。** 原因在写库顺序（`media/worker.py:127-130`）：先 `succeed(job_id, asset_id=...)` 把任务置 SUCCEEDED，再**另起事务** `finalize(job_id)` 扣费。两次独立写入。进程若在中间被杀，状态是「任务 SUCCEEDED、产物已落库、积分没扣、预留还挂着」——此时按「终态残留 → 释放」去清，学生拿到作品还全额退积分。

   而 `finalize_amount` 在**一个事务**里完成「加 committed + 删预留 + 写 charge 流水」（`service.py:333-344`），要么全成要么全不成，不存在扣一半。所以 SUCCEEDED 残留只可能是扣费完全没跑，**补跑 finalize 就是正确结果**。

   三种残留各有归宿：孤儿清、FAILED 退、SUCCEEDED 补扣。

   **多 worker 时「心跳停了」要判所有 worker 心跳都停**，不是任一 worker。现在只有 `worker_id="default"` 一行，暂时无影响，但实现时别按单行写死。

   `text-*` / `agent-*` 生命周期绑在 HTTP 请求上，用 TTL 15–30 min 安全。

4. **顺序必须是「先让 job 进终态，成功后再释放积分」。** 反过来会出现「积分退了、任务还挂着，worker 后脚跑完等于白送一次生成」。**宁可漏（下次清扫幂等再清一次），不可白送。**

5. **用钩子，不要按 `-credits` 后缀特判。** `-credits` 是 media 侧的 id 命名约定，渗进账本层以后一改格式就静默失效，而且 `text-*`/`agent-*` 没有 job 要终结，后缀特判会让 usage 里长出一段「只有某类 id 才做额外动作」的分支。做法：usage 扫出过期 id 后调注册的回调 `on_expire(ids)`，media 启动时注册 `mark_jobs_failed(ids)`。

6. **热路径成本**：`reserve()` 在每次生成请求上，全表扫预留会变成新的并发瓶颈。`reserve()` 之前只做按 scope 过滤的轻量查（`where scope=? and scope_id=?`），全量清扫只在启动时跑。

**2026-11-06 只读审计补充（`reservation-audit` 与 `verify-pass` 两份独立核对，结论一致）**

根因定性：不是某个 `except` 漏了，而是**「落终态」与「释放/结算」是两次独立事务，且事后没有任何进程回头收敛**。已确认的四条永久泄漏路径：

| 编号 | 路径 | 证据 |
|---|---|---|
| P0-1 | 失败路径四步独立（落 FAILED → 写死信 → release 配额 → release 积分），中间失败即残留；`release` 在 `:152` 抛错而 `:153` 未执行，会精确产生「`job-*` 没了、只剩 `job-*-credits`」 | `media/worker.py:137/139/149-153` |
| P0-2 | 成功路径不原子：`succeed()` 先落库，两笔 `finalize` 各自独立事务；`_fail` 撞到 SUCCEEDED 直接 `return`，永不收敛 | `media/worker.py:128/130/131/140-141` |
| P0-3 | API 侧同类，且 `call_log.record` 夹在落终态与释放之间；`except` 只映射 404/409，不做补偿 | `media/routes.py:320-325`、`:329-334`、`:337-340` |
| P0-4 | 无 `created_at`、无 `list_reservations`、无按状态清理、`usage/routes.py` 不暴露预留；`recover_stale_running` 只捞 RUNNING（`jobs.py:181`/`:344`），QUEUED 卡死无解；`media_jobs` 也没有 `created_at`，连「排了多久」都查不出 | `usage/service.py:169`、`:659`、`media/jobs.py:65-72` |
| P0-5 | worker 单点：`process_once` 只捕 4 类异常，`main()` 的 `while True` 无 try，一个异常即永久停机，此后所有 QUEUED 预留只进不出 | `media/worker.py:66`、`:183-185` |
| P1-3 | 死信重排在释放之后才产生，重排不重新预扣 → 生成成功时 `finalize` 一个不存在的 id 静默通过 = **白送一次生成** | `media/routes.py:189-199`、`jobs.py:212-218`、`usage/service.py:390-392` |

另外两条属于「经不起改动」而非当前泄漏：`except QuotaExceeded` 只释放配额不释放 `-credits`（`media/routes.py:129/230/280`，当前 `queue.enqueue` 不会抛该异常）；`release`/`finalize` 只按 id 不校验 scope（`service.py:430`、`:795-804`，靠 uuid 唯一性保平安）。

**决策（2026-11-06，海鸥拍板）**：
1. **先跑端到端验证积分链路是否真的在扣，再动加固。** 理由：真实库账本全空，无法判断是「链路没跑过」还是「库被恢复过」；在链路未验证前先造清扫器，可能是在修一个还没开始运转的系统。
2. **SUCCEEDED 残留一律补扣，不释放。** 学生已拿到作品，钱要收；`finalize_amount` 本身是单事务，补跑即正确结果。

**端到端验证结果（2026-11-06，`credit-e2e`）**：链路是通的——`POST /projects/{id}/html/generate` → 余额 100→99 → 账本多一条 `-1` charge（带 reservation_id）→ `usage_committed` 0→1 → 不变式 `committed == entries_net` 成立；老师端 `GET /organizations/{org}/students` 能看到学生的 `creditBalance`，管理员 `GET /usage/report` 能看到归因（`basis: current_class`）。失败路径不漏：人为把预留窗口拉到 20s，窗口内 `reserved=9`、库里有行，请求失败后归零、表空。**崩溃必漏**：请求飞行中 `kill -9` → 残留行跨重启存活（`_load_storage` 读回）→ 余额 100→89 永久。**成功路径用本地假供应商验证，真实厂商仍未验证。**

**加固决策（2026-11-06，海鸥拍板）**：
3. **在 API 进程启动时清理一次**（不做定时扫描）。判据：预留背后没有任务的（`text-*`/`agent-*`/`generation-*`）→ 直接释放，因为进程重启过、那个请求必定不存在了；背后有任务的 → 只看任务状态。
4. **媒体任务卡在 QUEUED/RUNNING 时绝不碰，不设时长上限。** 这是明知取舍：worker 彻底不跑时这些预留永远清不掉，换取「不误杀正常排队任务」（早先「TTL 2 小时」的方案就是错在会误杀，见上方第 3 条）。

### 积分账本口径约定（写死，别改）

**1. 成本核算看流水，不看 `used`。**

`usage_committed` 是「当前剩余额度用来扣减的那个数」，退款会让它回升。所以它**不能**当「本月已消耗」用。要核成本或对账，一律看 `usage_entries` 里 `kind="charge"` 的合计。运营报表如果拿 `used` 当消耗口径，退款就会污染报表。

**2. 退款是补偿入口，不是发放入口。**

给学生的积分一律走 `grant`（后台「积分发放」），退款只用于「扣错了」或「任务失败该退」的场景。退款必须写清原因（`reason` 必填），并留 `actor_id` + `reference` 指向原扣费，可追溯。

技术上退款受 `已退金额 + 本次 ≤ 原扣费金额` 约束，且不退 `granted` 总量，所以不会凭空超发。但它会把已消耗的额度放回学生钱包，效果上接近一次发放——所以只能用于真实需要退的场景，不能当成第二条发放通道。没有加审批流，靠审计追责。

**3. 账本完整性靠「期初结转」显式补齐。**

`usage_entries` 只记录上线之后发生的动作。上线前已有的 `usage_committed` 没有对应流水，所以 `committed ≠ 流水净额` 在存量环境是正常的，差额叫「期初结转缺口」。

不要试图自动 backfill（改生产账目风险太大）。用 `POST /usage/entries/opening-balance`（仅平台管理员）把当前缺口写成一条 `kind="opening"` 期初流水，人工触发、可审计。写完 `committed == 流水净额`。

**4. 两本账口径不同，绝不能相加。**

`metric="credits"`（积分钱包）**永远**落 `scope="student"`：`student_credit_context` 只对 `role=="student"` 起效（`usage/credits.py:57`），`StudentCreditMeter` 里 `("student", self.student_id)` 是硬编码的（`credits.py:35`、`:71`）。所以「查某个学生花了多少积分」只看 `scope="student"` 是完整的。

`metric ∈ {text,image,video,music,storage}`（能力配额，每次调用固定记 1）走另一条路：`reserve_with_fallback` 按 `student → class → organization` 取第一个已配置的作用域（`usage/charging.py:14-18`），所以它**可能落在班级或机构上、不带学生 ID**。它的 `amount` 是「调用次数」，不是钱。

两者混在一起加会把成本算成两倍。**成本报表一律只取 `metric="credits"`。** 这条是 2026-11-06 核对代码后订正的——此前本文档把「文字扣费会落到班/机构」写成了积分的性质，那是能力配额的行为，不是积分的。

## 七、验收口径

自动化验证三件套必须同时绿：

```sh
/opt/anaconda3/bin/pytest -q --basetemp=/tmp/pytest-bt
pnpm --dir apps/web test
pnpm --dir apps/web exec tsc --noEmit
```

> `--basetemp` **必须落在 `/tmp`**。写进 `$PWD/var/` 时 pytest 清理会触发批量删除保护 `SAFE_DELETE_BULK_CONFIRM_REQUIRED`（临时目录超过 50 个删除项），制造一批假的 failed/error，曾据此得出过一个作废的 607/12 结论。

2026-11-05 基线：**456 passed / 4 skipped / 0 failed**，前端单测 **71/71**，tsc **exit 0**（含 P1-1 的 16+3 条与 P1-2 的 12+6 条）。

P2-1 五项完成后（2026-11-06 01:00 复核）：**524 passed / 4 skipped / 0 failed**，前端单测 **82/82**，tsc **exit 0**。增量 +68 后端用例、+11 前端用例。

P2-2 收尾（2026-11-06 上午复核）：**633 passed / 4 skipped / 0 failed**，前端单测 **90/90**，tsc **exit 0**。命令为 `/opt/anaconda3/bin/pytest -q apps/api/tests tests --basetemp=/tmp/verify-final-log`。相对 P2-1 基线增量 +109 后端用例、+8 前端用例。跑前、跑后做过内容 sha256 比对（`2b0c7fcc1f1b1218`）。**但这枚哈希方法有漏洞，见下方勘误**：它漏掉了折叠显示的未跟踪目录里的新建文件，只能证明「已跟踪文件没被改动」，不能证明整棵树静止。

> **哈希方法勘误（2026-11-06 收尾复核）**：`git status --porcelain` 对未跟踪目录是折叠显示的（`?? docs/audits/`），`awk '{print $2}'` 拿到目录名后被 `[ -f ]` 跳过，所有新建在未跟踪目录里的文件都不进哈希。实证：连改三处文档后旧方法哈希纹丝不动，换 `git status --porcelain -uall | cut -c4-` 后哈希立刻变化。**此后判定树静止一律用 `-uall` 展开版本**；上面 `2b0c7fcc…` 以及更早记录的 `793b5934…` 都按「覆盖范围不全」理解，详见 `docs/audits/2026-11-06-p2-2-findings.md` 的 ERR-16。

P2-2 最终（2026-11-06 上午，含两项小修 + 备份加固）：**653 passed / 4 skipped / 0 failed**，前端单测 **90/90**，tsc **exit 0**，命令 `/opt/anaconda3/bin/pytest -q apps/api/tests tests --basetemp=/tmp/verify-final-3`。+13 为新增的 13 条备份用例。用修正后的 `git status --porcelain -uall | cut -c4-` 内容哈希钉住，跑前跑后同为 `41ed3e74ada57481`。备份加固另有一轮独立 QA 回归（合成数据 /tmp、不复用实现方脚本）：20/20 负向、38/38 单测、反向验证 PASS，详见 `docs/audits/2026-11-06-p2-2-findings.md` 第五节。

P2-2 验收闭环（2026-11-06 中午，真实库副本生产预演 + 全角色 E2E）：**654 passed / 4 skipped / 0 failed**（相对 653 的 +1 就是 `tests/e2e/test_full_classroom_loop.py`），前端 **90/90**，tsc **exit 0**，命令 `/opt/anaconda3/bin/pytest -q apps/api/tests tests --basetemp=/tmp/verify-final-4`；`-uall` 内容哈希跑前跑后同为 `2563303aa119a050`。两条硬验收各有独立实证：生产预演见 `docs/operations/backup-and-keys.md` 第六节与 `/tmp/prod-drill-prod/evidence.txt`，全角色 E2E 见 `docs/audits/2026-11-06-p2-2-findings.md` 第六节。P2-2 至此无未达成的验收项，仅剩边界与人工决策。

> 跳过项均为需要外部环境的集成测试（`POSTGRES_INTEGRATION_URL` / `REDIS_INTEGRATION_URL` / `SMOKE_MODEL_ID`），不计入完成度。**PG 侧代码有实现、有 fake-psycopg 单测，但从未连过真实 PostgreSQL**：`list_entries` 的参数集、`entries_in_period` 的 override、date-only 展开与 `entry_id` tiebreaker 都只在桩上验过，实际能否跑通仍未知。

**真实供应商验收必须单列**：模型调用、收费音视频生成、外部云资源、压测，一律不能用模拟测试代替，需单独排期与预算，未验前不得对外承诺能力。

## 八、2026-11-06 复核：真正未完成的事项

以下 10 项按核实结论列出，原排期表、P2-2 一大段与第七节验证数字均保留不改。工期未经核算的一律标「待估」，不作排产结论。

| 事项 | 判定 | 证据路径 / 关键符号 | 粗估人日 | 前置决策 |
|---|---|---|---|---|
| 三态分离 | **已落地（2026-11-26 核实）**：`projects/state_machine.py` + `work_state` / `review_state` 已在生产代码里，分享页也按草稿态拦公开链接 | `apps/api/app/projects/state_machine.py`、`sharing/routes.py:29,51`、`projects/catalog.py:487` | — | 已定；本表旧结论已过期 |
| 版本审核 | **已落地（2026-11-26 核实）**：`approve(reviewed_version_id=...)` 与 `reviewed_version_id` 字段已在代码里 | `apps/api/app/projects/state_machine.py:96,109`、`projects/catalog.py` | — | 已定；本表旧结论已过期 |
| HTTP 幂等键 | **已落地（2026-11-22）**：`agents/dispatch` 与 `POST /media/jobs` 都接了 `Idempotency-Key`，重复请求不再重复预留积分；前端每次 `crypto.randomUUID()`，重试必须复用同一个键 | `apps/api/app/usage/idempotency.py`、`agents/routes.py`、`media/routes.py` | — | 已定 |
| 期初账本缺口 / 存量学生决策 | **待拍板（原定性不成立）** | 本文「已知缺口 4」的「2026-11-06 订正」段（实测缺口恒为 0、「期初缺口长期非 0」原判断不成立）；`docs/plans/2026-11-06-open-decisions-and-budget.md`（D2 / F7 决策选项）；`apps/api/app/usage/service.py:293`（`record_initial_grant` 去重条件）、`POST /usage/entries/opening-balance`（`apps/api/app/usage/routes.py:415`） | 待估 | 改之前先定存量学生怎么处理，见第 156 行 |
| 调用级成本归因字段 | **已落地（2026-11-24）**：`model_calls` 由 5 列扩到 9 列，新增 `model_id` / `input_tokens` / `output_tokens` / `reference`；`reference` 与 `usage_entries.reference` 同值，两张日志这才对得上。见 8.5 | `apps/api/app/models/calls.py`、`apps/api/app/usage/credits.py:tokens_from_usage`、`apps/api/app/models/gateway.py`、`apps/api/app/media/{worker,cover_generator}.py`、`apps/api/app/models/routes.py`（`/models/calls?reference=`） | 待估 | 已定：字段口径与账本迁移方式见 8.5 |
| 退班事务 + class_id 回填 | **已落地（2026-11-22）**：`POST /classrooms/{id}/members/{sid}/withdraw` 一处关成员关系、清账号班级，失败回滚；启动时给「账号有班、无成员关系」的存量学生补记录 | `apps/api/app/classrooms/routes.py`（withdraw）、`assistance.py:withdraw_student/reopen_membership/append_memberships/forget_presence`、`classrooms/backfill.py`、`main.py` 启动回填、`apps/web/app/admin/classrooms/members-panel.tsx` | 待估 | 已定：退班只清班级归属，作品与积分不动；班级不存在的学生只报不补（见 8.3） |
| 成员任教后台入口 | **已落地**：`staff-lifecycle-panel.tsx` + E2E；入班/退班端点也齐（`classrooms/routes.py:252,266`） | `apps/web/app/admin/users/staff-lifecycle-panel.tsx`、`apps/web/e2e/staff-lifecycle.spec.ts` | — | 已定 |
| 在途生成任务处置 | **已落地（保守版，2026-11-22）**：排队中的任务在账号停用/到期后取消并退回积分；已提交供应商的任务放它跑完 | `apps/api/app/media/account_gate.py`、`worker.py:_cancel_unusable_owners`、`routes.py:owner_unavailable_reason`、`tests/media/test_worker_account_guard.py` | 待估 | 已定：排队退费、在途跑完（钱已花出去，掐断是双输）；详见下方订正 |
| 个人自助改密 / 改资料 | **已落地（2026-11-30）**：改密走 `/settings` + `POST /auth/password`；资料（昵称 + 内置头像）走 `PATCH /auth/profile`，`platform_users` 加 `display_name` / `avatar` 两列 | `apps/api/app/auth/service.py`（update_profile）、`apps/api/app/auth/routes.py`、`apps/web/app/settings/page.tsx`；详见 8.14 | — | 已定：头像只给 8 个内置图案，不做上传（未成年人照片要过内容审核且占存储） |
| 五类意图路由接线 | **已接线（2026-11-30）**：`POST /agents/dispatch` 的 `agentId` 可空，留空则用 `infer_capability(prompt)` 选能力、在同机构已发布智能体里按 `sort_order` 稳定挑选，匹配不到回落 TEXT；响应带 `routedBy` / `capability` | `apps/api/app/agents/routes.py:resolve_dispatch_agent`、`packages/agent_runtime/src/intent.py`；详见 8.14 | — | 已定：显式 `agentId` 永远优先，老调用方零变化 |

11-03 智能体能力对齐 PRD 仍「待评审、不得作为依据」（见 `docs/index.md` 第二节）。`infer_capability` 已在提示词润色端点与 `POST /agents/dispatch` 生产调用；`JobState` 已于 2026-11-30 补齐 `retrying` / `cancelled` 六态（见 8.14）。

### 8.1 「在途生成任务处置」订正（2026-11-22 落地）

原判定只写到「停用/到期时在途任务退费还是跑完，需定」。实际场景比这更难看：停用一个学生改的只是
`platform_users` 的一行，媒体队列完全不知道 —— worker 照常跑完、照常扣积分，而人已经登不进来。
学生花了积分，拿到一件自己打不开的作品，老师那边也查不出钱去哪了。

**取舍已定（保守版，可回退）**

| 任务状态 | 处置 | 理由 |
| --- | --- | --- |
| `queued`（还没提交给供应商） | 直接置失败 + 释放两个预留（能力配额 + 积分） | 零成本发生，退得干干净净 |
| `running` 且已有 `external_task_id` | 不打断，跑完照常入库、照常结算 | 供应商那边已经在计费，掐断等于白花钱又不给作品；账号恢复/续期/交接后作品还在 |
| 查不到该账号 | 不动 | 库被清空或迁移中间态不能当成「全网封号」 |

**为什么判定放在 worker**：后台停用的入口有三个（`staff_routes`、`provisioning_routes`、交接
`staff_lifecycle.handover`，外加到期是「不操作也会发生」），在每个入口挂 hook 一定会漏一个。
worker 是唯一真正执行任务的进程，也是唯一在「提交之前」拦得住的地方，不管从哪条路停用，下一轮心跳一定看到。
`MediaOwnerGate` 因此每次现查 `platform_users`，刻意不复用 `AuthService` 的进程内用户缓存 ——
后台刚停用、worker 手里还是旧副本，正是要防的那个 bug。

**接口侧配套**：`POST /media/jobs/{id}/operations/retry` 在主人已停用/到期时直接 409
（`该账号已停用，任务不再重排；如需继续，请先恢复该账号。`）。否则老师点「重新排队」，
看到的是「排队中 → 十几秒后失败」，而失败理由要等 worker 写回来才看得见。

**验收**：`apps/api/tests/media/test_worker_account_guard.py` 8 条（停用/到期各自取消并清空预留、
正常账号照常出图、查不到不误杀、已在跑的不掐、gate 抛异常时不清空队列）+ `test_media_routes.py`
1 条（停用/到期两次 409、恢复后 202）。后端全量 **1098 passed**。

**生产验收（真库、真 worker）**：在 worker 容器里插一个停用的测试学生 + 一条 music 排队任务
（线上没有音乐供应商，即使守卫失效也不会产生费用），下一轮（3 秒）看到
`state=failed / attempts=0 / external=None / error=账号已停用，任务已取消，积分已退回`，
`usage_reservations` 归零；随后删掉测试账号与任务，复核 0 残留。（第一轮验收还撞出一个
运维盲区：worker 容器 `docker logs` 是 0 行 —— `main()` 没配日志，INFO 全丢。已在 `main()`
开头接 `configure_structured_logging()`，第二轮验收日志里就能看到
`账号不可用，已取消排队任务 job-…：账号已停用…`。）

### 8.2 顺手补上「提交创作任务的幂等键」（2026-11-22）

同一批核对里发现 `POST /media/jobs` 没有接 `Idempotency-Key`（`agents/dispatch` 早就接了，
两处口径不一致）。它的后果和 8.1 是同一类：学生被扣两次积分。没有键时每次请求都新造
`job-<uuid12>` 并预留一次积分，浏览器重放、代理超时重试、用户没看到结果又点一次，都会
变成两件一模一样的作品。按钮上的 `pending` 只挡得住连点，挡不住网络层。

| 层 | 做法 |
| --- | --- |
| 键 | `derive_idempotency_suffix(user, "/media/jobs", key)` → 24 位哈希，与 dispatch 同一套实现 |
| 编号 | 任务号直接由键派生：`job-<哈希>`。同键重放查得到原任务，账本预留也复用同一个 id |
| 快路径 | 进程内结果缓存（10 分钟 TTL）；缓存不共享也不怕，编号确定，下一层兜得住 |
| 慢路径 | 缓存未命中就查一次库：`ledger.get("job-<哈希>")` 命中即回放，不新建、不再预留 |
| 不带键 | 保持原行为（每次新任务）——幂等是可选能力，不能悄悄改掉老客户端的语义 |
| 批量 | 刻意不带键：`/media/jobs/batch` 是要 N 张独立候选，同一个键会把第 2 张起全回放成第 1 张 |

前端 `createMediaJob()` 每次提交生成一个键（`crypto.randomUUID()`，无该 API 时降级为
时间戳 + 随机串），经 `platformRequest(..., extraHeaders)` 送出。**将来若做前端自动重试，
重试必须复用同一个键**，否则每次重试都是新任务，幂等等于没做（注释里已写）。

**真机验证**：本地起真 API + 真库，同一个键连发两次
`POST /media/jobs` → 两次都回 `job-2d6165a5052dbdb62ce7ec4d`（编号本身就是
`job-<24 位哈希>`），换键才得到 `job-c6e7b527…`；另用 Node 直接调用
`createMediaJob()` 并拦 fetch，确认发出的 `Idempotency-Key` 是 UUID
（`34b33cfc-…` / `5542a87b-…`，每次调用一个新键），不是漏传。

**验收**：`test_media_routes.py` 新增 1 条（同键两次同一 jobId 且只有 1 条任务、清空进程内
缓存后仍回放、换键才是新任务、无键保持每次新建）；前端新增 3 条（extraHeaders 透传、
键生成与降级、批量刻意不带键）。后端 **1100 passed**、前端 **205/205**。

**顺手修掉的告警**：全量跑出两条 `Duplicate Operation ID`（`public_works.py` 与 `files.py`），
根因是 `api_route(methods=["GET", "HEAD"])` —— Starlette 的 Route 会自动给 GET 补 HEAD，
于是 HEAD 被算两次；而只写 GET 时 FastAPI 的 APIRoute 又**不**补 HEAD（实测 HEAD 直接 405）。
最终写法：GET 进 schema，HEAD 单独 `add_api_route(..., include_in_schema=False)`，并在
`test_public_works.py` 加一条守卫用例（GET/HEAD 都 200、schema 里只有 get、无重复 ID 告警）。

### 8.3 「退班事务 + class_id 回填」落地（2026-11-22）

原判定只写到「入班/转班已做、独立退班未做」。真实缺口比这句话大一层：**退班这条路根本不存在**，
而后台界面只能入班，不能把学生移出去。班主任看错人、学生转学、分班调错，都只能改库。

#### 为什么不能只加一个「删成员」接口

班级归属有两个真相源：`classroom_memberships`（带时间范围的历史）与 `platform_users.class_id`（账号上那一刻的班）。
`TeachingAccess` 的取值顺序是「活动成员关系优先，账号班级兜底」：

```
class_id = active_class_for_student(student_id) or user.class_id
```

只关成员关系不清账号字段 → 学生页面还挂着旧班（兜底把它捡回来）；
只清账号字段不关成员关系 → 成员历史里他还是「在读」，按班统计仍然算他一个。
两种半截状态都会骗人，所以退班必须**两处一起走**，走不完就回滚。

| 步骤 | 动作 | 失败时 |
| --- | --- | --- |
| 1 | 校验：学生存在、属于本机构、当前班确实是 `{class_id}` | 404 / 409，一个字都不改 |
| 2 | 关活动成员关系（`left_at` = now、写入原因） | 未落盘则整体失败 |
| 3 | `auth_service.set_class(..., None)` 清账号班级 | 抛错就把第 2 步补回来（`reopen_membership`，`joined_at` 不变、不留第二条历史），回 409 |
| 4 | 清该生在课堂里的在线状态与协助授权 | 不影响归属，丢了也就丢了 |

`auth_service` 与 `classroom_memberships` 各开各的 sqlite 连接，跨不了真事务 —— 所以是
「顺序 + 补偿」，不是分布式事务。第 3 步的失败路径有单测专门钉住（`test_withdraw_rolls_back_membership_when_account_update_fails`）。

**退班不是停用**：账号照常能登、作品和积分一分不动，只是不再属于这个班。学生端课程页本来就有
「老师还没有为你分配班级。」的空态，退班后落到那里，不需要新文案。

#### 存量 class_id 回填

现状（2026-11-22 实测）：本地库 30 个学生只在 `platform_users.class_id` 写着 `class-001`，
`classroom_memberships` **一条都没有**；线上库 2 个学生、0 个课堂、0 条成员关系，其中一个学生的
`class_id` 是 `xt-e2e-class`（E2E 残留）。也就是说 `or student.class_id` 这个兜底一直是唯一依据，
成员历史页对他们永远是空的。

启动时补一次（`apps/api/app/classrooms/backfill.py`，与 `sweep_orphan_reservations` 同一处置风格：
失败只记 error，不阻断启动），三条克制原则：

| 情况 | 处置 | 理由 |
| --- | --- | --- |
| 账号有班、班级存在、没有活动关系 | 补一条成员记录，`reason` 写「存量回填：账号上有班级，缺成员关系记录」 | 纯增益，历史页终于有东西；`joined_at` 只能记回填时刻，如实写成回填 |
| 已有活动关系 | 跳过；若与账号班级不一致，只记 warning 报冲突 | 成员关系是权威，不能为对齐账号去改历史 |
| 账号上的班级**不存在** | 跳过 + warning 点名 | 补一条指向空气的记录等于把问题藏起来。这类学生要的是「重新入班到真实课堂」或「清掉班号」，属于人的决定，不该在启动时替人拍 |

**刻意没做的两件事**：① 不自动清掉悬空的 `class_id`（课堂上一次被误删/库只恢复了一半时，
自动清空等于把全校学生变成未分班，与「查不到账号不动任务」同一条理由）；② 不自动补建缺失的课堂
（谁是这个班的老师无从推断）。线上那条 `xt-e2e-class` 就按这条口径留着报 warning，
处理方式是后台建真实课堂后把学生入班，`set_class` 会覆盖掉旧值。

#### 验收

- 后端新增 11 条（`apps/api/tests/classrooms/test_classroom_withdrawal.py`）：退班后两处都清、
  学生进不去课堂但账号可用、跨班退班 409 且不动数据、存量学生 `membershipClosed=false` 也能退、
  非管理员 403、第 3 步失败回滚、在线状态与协助授权被清、重启后仍持久（sqlite 落盘）、
  回填补录 / 跳过已有关系 / 报冲突 / 跳过不存在的班。
- 前端新增 2 条（`apps/web/tests/classroom-membership.test.ts`）：withdraw 的 URL 与请求体、
  409 的 detail 透传；同时把原来那条「不假装做了退班」的断言反过来，改成断言入口、二次确认与
  `membershipClosed` 两种说法。
- 全量：后端 **1111 passed**（基线 1100）、前端 **207/207**、`tsc` 干净。
- 真机（本地副本库，非生产）：入班 → 退班 → 再退一次 409
  （`该学生当前不在 class-demo（现在 未分班），不需要退班`）；落盘核对
  `platform_users.class_id = None`、`classroom_memberships` 一条带 `left_at` 与原因、
  `audit_records` 有 `classroom.member_withdrawn`。重启后回填幂等（仍是「补录 0 / 班级不存在 30」）。

### 8.4 「个人自助改密」落地（2026-11-23）

`POST /auth/password` 早就存在且测得很全，缺的不是接口，是**入口**：全站没有任何地方能让本人改密码，
改密只能由管理员在后台替别人重置。学生与老师真正需要的是三件事 —— 确认「现在是谁」、改密码、退出登录。

#### 为什么单独一页，而不是塞进顶栏弹层

- 教室共用设备是常态：换人之前必须先看清「这是谁的账号」。弹层放不下身份卡，一屏塞不下三块内容。
- 改密成功会**吊销该账号全部会话**（含当前这个），页面必须能把「你被登出了，请用新密码登录」说清楚并送人回登录页 ——
  这种带结局的流程适合独立页，不适合弹层。
- `/settings` 不属于任何角色的工作台，三个人（学生 / 老师 / 管理员）都落到同一页：只按角色换外壳
  （学生挂 `StudentTopBar`，其余给「← 返回工作台」），不复制三份。

#### 两处「账号」口径

| 位置 | 改动 | 理由 |
| --- | --- | --- |
| `GET /auth/me` | 增 `username` | 页头要显示登录名（`userId` 是内部 id，学生看不懂）；`UserRecord` 里没有这个字段，`_users` 的键才是，故新增 `username_for_id()`，Postgres 版回库查（多副本下进程内缓存不全） |
| 退出登录 | 复用 `signOut()` + 清本地会话 | 「退出」和「过期」走同一条清理路径，不新造状态 |

#### 刻意没做的

- **不做账号删除**：删人涉及作品、积分、成员历史、审计，属于后台的停用/交接流程，不放进个人设置页。
- **不做改资料（昵称/头像）**：`platform_users` 里没有对应字段，加字段要连带动出作品署名与展厅展示口径，
  是需要单独定的事，不在「补一个入口」的范围里。
- **不在页面里回显密码强度评分**：规则只有一条「至少 8 位」（前后端同一口径），多一条评分就是多一套要维护的话术。

#### 验收

- 后端 `/auth/me` 断言补 `username`（`apps/api/tests/auth/test_security_endpoints.py`）。
- 前端新增 4 条（`apps/web/tests/account-settings.test.ts`）：三条校验文案、成功后的文案与跳转、
  学生顶栏导航「设置」项、老师侧栏「账号设置」项。
- 全量：后端 **1111 passed**、前端 **211/211**（基线 207）、`tsc` 干净。
- 真 API（本地副本库 + 独立账号）：旧密码登录 → `/auth/me` 带 `username` → 错当前密码 400 →
  新密码过短 422 → 正确改密 200 → 旧 token 401 → 旧密码登录 401 → 新密码登录 200。
- 线上只做渲染与布局验证（1440 / 390 两档、无横向滚动、无控制台报错、空提交能出三条校验文案）：
  线上没有删除账号的接口，跑一次真改密会留下一个删不掉的测试账号，因此写路径留在本地副本库验证。
- 首版上线后真浏览器量出来的三个问题（已在 `ec4ec2b` 修）：顶栏被塞进 720 内容栏导致品牌名与导航折行；
  多出来的「⚙ 设置」胶囊把 390 顶栏挤成三行（改为导航第 5 项）；`useState(() => currentSession())`
  让首帧 HTML 与客户端首帧不一致，React 报 #418 水合错误。

### 8.5 「调用级成本归因」落地（2026-11-24）

原判定只写到「`model_calls` 只有 5 列，缺 provider/model/token/关联 ID，字段口径与账本迁移方式需定」。
真正的问题比这句话更具体：**两张日志各答一半，谁也拼不出全貌。**

- `model_calls` 知道「哪家供应商、什么能力、成没成」，但不知道用了哪个模型、烧了多少 token；
- `usage_entries` 知道「扣了谁多少积分、关联号是什么」，但不知道这笔钱花在哪个模型上。

#### 字段口径（三列 + 一列关联）

| 列 | 取值 | 为什么要有 |
| --- | --- | --- |
| `model_id` | `provider.model_id`（真正发给供应商的那个名字） | 同一个 provider 换模型，只记 provider 在报表里看不出来；供应商侧对账靠的是模型名 |
| `input_tokens` / `output_tokens` | 供应商 `usage.prompt_tokens` / `completion_tokens`，缺失时按 UTF-8 字节估 | 文本按 token 计费、媒体按次计费，只数调用次数分不出 200 token 和 4000 token |
| `reference` | 媒体任务号 / 作品号 / 封面任务号，**与 `usage_entries.reference` 同值** | 这是两表唯一的对接口。没有它，「这笔扣费对应哪个模型」永远答不了 |

#### 迁移方式（无停机、可回滚）

- SQLite：启动时 `pragma table_info` 查列，缺哪列 `alter table add column`，默认值写在列上
  （`text not null default ''` / `integer not null default 0`），**老行拿默认值而不是 null**，读侧不用判空。
- PostgreSQL：`alter table model_calls add column if not exists ...`，同样带默认值；
  另加 `model_calls_reference_idx` 支撑按关联号反查。
- 写入端全部用关键字参数，旧调用点（只传 4 个位置参数）继续工作，不必一次改完。

#### 一个必须一起改的地方：token 不能再只算「学生付过钱的那次」

原实现里 token 只在 `StudentCreditMeter` 存在时才有值（`meter.settle_text(...)`），
其余路径直接写死 `(0, 0)` —— 也就是说**老师、管理员发起的生成在报表里全是 0 token**，
而那部分流量恰恰没人盯着看。现在把「从 usage 取 token、缺失时按字节估」抽成
`usage/credits.py:tokens_from_usage()`，计费与记账**共用同一个函数**：两边各算一套迟早会漂移，
而「账本和成本报表对不上同一个调用」正是这次要消灭的问题。

#### 接口

- `GET /models/calls/summary`：按 provider + model + 能力 + 结果分组，返回 `count` /
  `inputTokens` / `outputTokens` 合计（原来只有 `count`）。
- `GET /models/calls?reference=job-xxx`：按关联号反查，把「这笔扣费 → 哪个模型跑的」接上。
- `GET /models/calls`：返回体自动带新字段（dataclass 序列化，无需改路由结构）。

#### 验收

- 新增 `apps/api/tests/models/test_model_call_cost_attribution.py` 6 条：老 5 列表结构与老行可读、
  按 model 分组求和、`reference` 过滤（sqlite 与内存两套后端都跑）、无 meter 时仍取供应商 usage、
  无 usage 时按字节估、失败调用保留 model 与 reference 但 token 为 0。
- 既有断言同步：封面测试的 summary 期望补 `modelId`/`inputTokens`/`outputTokens`，并新增一条
  「封面花费记到作品号」；媒体 worker 测试补 `model_id` 与 `reference == job.job_id`。
- 后端 **1118 passed**（基线 1111，+7）。

### 8.6 「封面四级回退失效」修复（2026-11-24）

老账里记的是「`coverMediaUrl` 无条件返回导致封面四级回退失效」。查下来这句结论对，
但**失效的表现不是破图，而是白白丢掉三级回退**——这点值得写清楚，否则容易修错地方。

#### 真实链路

`asset_payload()` 对每件作品都返回 `coverMediaUrl = /works/{id}/media/cover`。
前端 `resolveWorkCover()` 的第一级是 `coverMediaUrl || coverUrl`，于是：

1. 无封面的作品也命中第一级，`layer = "cover"`；
2. `useWorkMediaUrl()` 去取图，媒体端点因为没有封面而 **404**；
3. 取图失败 → `source` 为空 → 直接落到占位块。

第 3 步不会「再试下一级」——四级回退是**静态判定**（先定 layer 再取图），不是加载失败重试。
所以图片作品拿不到本体当封面、视频拿不到首帧、网页拿不到 iframe 预览、占位块也拿不到色相微调。

#### 修法：只在「确实读得到图」时给地址

`_cover_media_url(asset)` 三种形态分开处理：

| `cover_url` 形态 | 返回 | 理由 |
| --- | --- | --- |
| 空 | `""` | 没封面，让前端走二三四级 |
| `/works/{id}/media/cover` | 原值 | 老师上传，在展示媒体库里，端点读得到 |
| 含 `/generated-assets/` | `/works/{id}/media/cover` | 自动生成的封面，媒体端点有白名单回退 |
| 外链、`/imported/...` 等其他 | `""` | 本身就能直接访问，硬派 media 地址只会 404 |

前端**一行都不用改**：`resolveWorkCover()` 本来就是「前者为空才看后者」，
后端给空串它就正确回退。改前端反而是重复防御。

#### 两条把 bug 当契约的旧断言

| 断言 | 问题 |
| --- | --- |
| `test_enrichment_routes.py`：`coverSource == "none"` 却断言 `coverMediaUrl` 有值 | 自相矛盾：没有封面却给出取图地址 |
| `test_media_routes.py`：图片作品 `coverUrl` 空、只有 `previewUrl`，断言 `coverMediaUrl` 有值 | 正是「本该用本体当封面」的场景被写成了「应该有封面地址」 |

两条均反转为 `== ""`，并加注释说明为什么。

#### 影响面（用数据说话）

- 生产库 61 件作品 `cover_url` 全部是 `generated-assets` 形态 → 改后**全部仍拿到地址，零回归**。
- 本地开发库 50 件作品**全部无封面**，其中 4 件图片、3 件视频、8 件网页有可用预览
  → 这 15 件在修复前一律显示灰底占位块，修复后按各自类型出图。
- 线上触发条件：新上传作品在自动生成封面之前（几十秒到几分钟）、生图失败的作品（长期）。

#### 验收

- 新增 `apps/api/tests/projects/test_cover_media_url.py` 4 条（空 / 自动生成 / 上传 / 外链与其他）。
- 前端补 1 条「空 `coverMediaUrl` + 有 `previewUrl` 必须落到 image-preview」。
- 后端 **1122 passed**（基线 1118，+4）；前端 **212 passed**（+1）。
- 生产只读核验：61 件全部非空、0 件为空；探针记录（无封面图片作品）`coverMediaUrl == ""`。

### 8.7 上传入口打通：单个 html / 单个 zip 传完即能打开（2026-11-24）

起因是问「后台有没有上传入口，html 的、zip 压缩包能不能传」。入口一直有，
`accept` 里也一直写着 `.zip`，但**传上去用不了**——这才要修。

#### 实测的三种上传（修复前）

| 上传方式 | uploadMode | previewUrl | 登录态展厅 | 匿名展厅 |
| --- | --- | --- | --- | --- |
| 单个 `.html` | `static_html` | 空 | 显示 | **不显示** |
| 单个 `.zip` | `deployment_package` | 空 | 显示但打不开 | **不显示** |
| 整个文件夹 | `folder` | `/public-works/…/index.html` | 显示且可打开 | 显示 |

单个 zip 只建一条部署清单，从来没有被解包；单个 html 的正文只躺在 artifact 里，
详情页靠 `srcDoc` 能看，但 `/gallery`（匿名展厅）的可见性要求 `preview_url` 或 `content`，
两者都空，于是「后台传成功了、展厅里找不到」。

#### 修法

三条路径在 `_register_upload` 里汇合：

- **文件夹上传**：照旧必须解包，解不开直接 422；
- **单个 zip**：先 `analyzer.analyze()` 判 `projectType`，`node` / `python` 只建部署清单
  （工程包拿去静态托管跑不起来，还会把源码目录摊到公开静态目录里，等于开源）；
  其余一律尝试解包，解出入口页即挂预览，解不出自动降级回部署包；
- **单个 html**：`build_archive()` 包成单文件 zip 走同一条解包路径，于是同样进
  `public-works`，匿名展厅可见。`uploadMode` 仍保留 `static_html`，前端提示语不受影响。

判定用「排除 node/python」而不是「等于 static」：入口叫 `page.html` / `game.html`
的包会被 `_project_type` 判成 `unknown`，那也是纯静态站，不该被误伤。

#### 边界用例（实测）

| 包内容 | 结果 |
| --- | --- |
| 纯静态（index.html + css） | `folder`，有预览，无部署清单 |
| 含 `package.json` + `.py` | `deployment_package`，有部署清单，不解包 |
| 入口叫 `page.html` | `folder`，入口就是 page.html |
| 只有 css / png，没有 html | `deployment_package` |
| 坏 zip 字节 | 200，降级为部署包且无清单，**不报错** |
| 带顶层目录 `我的作品/index.html` | `folder`，入口在 `我的作品/index.html` |

解包后的相对资源（`css/a.css`）实测 200 可读，子资源继承预览令牌。

#### 验收

- 新增 `apps/api/tests/projects/test_zip_upload_preview.py` 8 条（静态包解包、相对资源可读、
  非 index 入口、工程包分流、无 html、坏包降级、单 html 进 public-works、三种路径都进匿名展厅）。
- 后端 **1130 passed**（基线 1122，+8）；前端 **212 passed**。
- 后台文案同步纠正：原来写「ZIP 保存 Web 工程」「ZIP 包只做安全保存和解析」，
  对纯静态包已经不成立，改为按「静态包传完即开 / 工程包留预览登记」区分。

### 8.8 「文字作品打不开 / 没内容的作品印英文」修复（2026-11-24）

8.7 收尾时记下一条观察：「生产 60 件未删除作品里 38 件没有 `preview_url`」。
这轮把它拆开看，发现根本不是一种问题。

#### 38 件其实是两类

| 类别 | 件数 | 真相 |
| --- | --- | --- |
| 有正文、只是没 `preview_url` | 24 | 全是网页作品，正文 2.7KB ~ **58MB**，本来走 `contentUrl` 渲染，能打开 |
| 正文与预览都空 | 14 | 3 件共享 project 的草稿网页（正文在 `html_versions` 里但没挂到 asset）、6 件 `project-001` 老种子、1 件图片、**4 篇学生作文** |

关键发现：**4 篇作文挂在匿名展厅上**（`_displayable` 对 text 判 `content or prompt`，
作文的 `prompt` 是孩子的提问，非空即上墙），而 `content` 是 0 —— 正文从来没落库。

#### 三个真实缺陷（都在详情页）

| 缺陷 | 表现 |
| --- | --- |
| `WorkPreview` 没有 `text` 分支 | 文字作品一路掉到最后那张渐变兜底块 |
| 兜底块把 `{work.kind}` 原样印出来 | 孩子看到的是 `webpage`、`text` 这种英文 slug |
| 正文取数 effect 只认 `webpage` | 文字作品的正文永远不会被取回，即使 `contentUrl` 有值 |

另外顺手查出一处同源问题：侧栏简介段落直接渲染 `work.content`，而**网页作品的
`content` 是整页 HTML** —— 24 件作品点开会在「作品简介」里看到 `<!DOCTYPE html>` 源码。

#### 改法

- 新增 `WorkTextPreview`：正文复用 `FormattedCreativeText`（与创作工作区**同一套**
  16px / 行高 2 / 首行缩进 2em，不另起一套排版），外面套稿纸表面。
  手机端 `max-height: none`，整篇跟着页面滚 —— 520px 处截断会让句子像「文章到这儿就结束了」。
  历史数据里 `kind=text` 却是整页 HTML 的，自动改走 iframe。
- 新增 `WorkPreviewFallback`：中文类型名 + 一句实话（「可能是内容还没保存好，或者还在处理中。」），
  详情页与分享页共用。刻意用安静的虚线卡片，不用高饱和渐变 —— 这是内容缺失，不是庆祝。
- 正文取数覆盖 `text`，并区分 `loading` / `error`，不会一直停在「正在打开作品正文…」。
- 类型中文名收进 `src/work-kind.ts`：分享页页眉原先输出「text 作品 · 来自星芽」，
  现在是「文字作品 · 来自星芽」。

前端一行媒体分支没动：图 / 视频 / 音乐 / 课件 / 网页各自的渲染与 sandbox 保持原样。

#### 验收

- 前端 **219 passed**（基线 212，+7：新文件 7 条）；两条旧断言盯的是 `srcDoc={html}` 的
  sandbox 安全性，变量改名后同步改为 `srcDoc={body}`，安全意图不变。
- `tsc --noEmit` 干净；`next build` 通过（这是本地唯一能验证 CSS module 解析的关卡）。
- 真浏览器 1440 / 390 两档 × 四种状态：正文走端点取回（4 段、缩进 32px、行高 32px）、
  正文内联、无正文（诚实空态）、网页 `srcDoc` 回归（iframe 470px）。
  零控制台报错、零横向溢出；分享页两档同样正确（页眉中文、正文成稿纸、空态共用）。

### 8.9 P0/P1 功能可用性欠账清账（2026-11-26）

按 `docs/audits/2026-11-20-functional-gap-audit.md` 的清单全推，能自主交付的 7 项一次做完；
需要拍板或花钱的（真实供应商 V1–V8、11-03 PRD 接线、视频音乐供应商配置、数据考古）保持不动。

| 项 | 修法 | 证据 |
| --- | --- | --- |
| 学生课件下载 401 | 裸 `<a href>` 改为带令牌的 `downloadCourseMaterial()` → blob 存盘 | `apps/web/app/courses/page.tsx`、`src/api-client.ts:842` |
| 灵感卡素材下载 401 | 新增 `downloadInspirationAttachment()`，同样带 Bearer；按钮沿用 `.case-actions button` 样式 | `apps/web/app/inspiration/page.tsx`、`src/api-client.ts` |
| 课程审核可绕过 | `approve` 增加 `pending_review` 状态校验与内容校验（与 `submit-review` 同口径）；reject 不动（保留审核后再驳回的既有路径） | `apps/api/app/courses/routes.py:144-155` |
| 批注静默清空 | `feedback` 改必填 + `extra="forbid"`，漏传/错字段直接 422；前端本来就传 feedback | `apps/api/app/courses/learning_routes.py:30-36` |
| 静默吞错 | 学习事件、项目列表、积分余额、互动数失败都给可读降级提示；成功路径语义不变 | `courses/page.tsx`、`workspace/html/page.tsx`、`works/[id]/page.tsx`、`creative-workspace.tsx` |
| 单个建学生账号 | 新增 `POST /organizations/{id}/students`（指定用户名，不走 prefix-NNN）；`create_student_user` 原语；账号 + 成员关系 + 积分流水三处一起写；后台「账号管理 → 批量创建」加表单 | `apps/api/app/auth/service.py`、`provisioning_routes.py`、`apps/web/app/admin/users/page.tsx` |
| `/courses` 水合 #418 | 根因是渲染期 `currentSession()`：服务端 null、客户端首帧真实登录态。改为 state 初值 null + effect 里补 | `apps/web/app/courses/page.tsx`、`tests/courses-hydration.test.ts` |

#### 验收

- 后端 **1134 passed**（基线 1130，+4：审核绕过 1、批注 1、单个开户 2）；前端 **226 passed**
  （基线 219，+7：下载契约 3、降级提示 2、开户入口 1、水合 1）。
- `tsc --noEmit` 干净；`next build` 通过（44 路由）。
- 真浏览器 1440 / 390：课程页、灵感页、后台开户页全部 200、零控制台报错、零横向溢出；
  后台「添加学生账号（插班生）」表单确认渲染。
- `/courses` 水合告警从根因处消除（会话不再在渲染期读），静态测试锁定该契约。

#### 生产部署（2026-11-27）

- rsync `apps/web/app/`(--delete)、`apps/web/src/`、`apps/api/app/` → 生产；预演无删除项。
- `docker compose -p shaoerseaaicomcn build api enrichment web` 54 秒完成（node:22-slim 实际已缓存，无需重拉），
  `up -d api web` 重建两容器；caddy 未启；磁盘 79% → 80%。
- 外网验收：课程页（1440/390）、灵感页、后台开户页全部 200；零控制台报错、零横向溢出；
  后台「添加学生账号（插班生）」表单在生产确认渲染；两个新 API 路由非 404（401 = 假令牌预期）。
- 验收脚本踩坑：后台走独立会话过期机制（`session-expiry.ts`），只伪造 `/auth/me` 不够，
  任何未伪造的 `/api/**` 返回真 401 都会被踢到 `?expired=1` 登录页 → 需通配伪造全部 `/api/**`。
  这是验证脚本问题，非代码回归。

### 8.10 遗留清单全量核销（2026-11-27）

海鸥「继续，全部做完」→ 对上轮列的 7 项遗留逐项考古，能自主交付的做完，需外部资源的标注。

| 项 | 结论 | 证据 |
| --- | --- | --- |
| 6.3MB 水浒单页 | **已修并上生产**。25 张内联 base64 JPEG 拆成 `images/p01~p25.jpg`，HTML 6.0MB→15KB；首屏实测 6MB/26s → 155KB/0.6s，翻页与图片解码正常 | 目录被 gitignore（不进 git），直接 rsync 到生产 bind mount；重启 web 容器后外网 200 |
| 悬空班号 + 孤儿额度 | **已治理**（海鸥选「建班级+清孤儿」）。建 `class-001` 实体（org-001）、补 30 人成员关系、删 2 条测试残留额度（`student-u001`/`u-001`） | 备份 `var/backups/platform-before-governance-20261127T221924.db`；复核班级1/成员30/孤儿0 |
| 4 篇作文正文 | **数据已丢失，不可恢复**。生产与本地库 `student_agent_sessions` 均 0 行，无历史库备份，git/zip 无残留。不编造正文，维持诚实空状态 | 只读考古 |
| 3 件草稿网页正文 | **数据已丢失，不可恢复**。`html_versions`/`html_projects` 两库均 0 行，无残留 | 只读考古 |
| 11-03 PRD 五类意图接线 | **待评审，未动**。PRD 明标「待评审、不得作为依据」，按项目规矩不照它开发；JobState 仍 4 值 | `docs/index.md` 第二节、`apps/api/app/media/jobs.py:60` |
| 真实供应商 V1–V8 + 预算 | **做不了，需外部资源**。生产只配 text(DeepSeek)/image(豆包) 两个 provider，音乐/视频无 key；单价表明确「待海鸥按采购价填，不编造」 | `model_providers` 表、`open-decisions` 第五节 |
| 视频/音乐供应商配置 | **做不了，缺 key**。同上，属钱与资源硬缺口 | 同上 |

### 8.11 后台端到端冒烟（2026-11-27）

**背景**：此前所有「验证」只有三类——单元/契约测试、伪造接口（`page.route`）的页面渲染检查、生产域名 200 探活。
**没有任何一次**跑过「真实登录 → 真实 API → 真实读写」的完整链路。现有 `apps/web/e2e/*.spec.ts` 全部用
`page.route` 伪造响应，验证的是前端渲染契约，不是真链路。本轮补齐。

#### 环境（隔离，不碰生产、不碰原库）

- 复制 `var/platform.db` → `/tmp/smoke/platform.db`，只在副本上重置管理员密码（argon2），原库零改动。
- 真实后端：`uvicorn apps.api.app.main:create_app --factory`，`PLATFORM_DB_PATH` 指向副本库。
- 真实前端：`next build` + `next start`，`NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000`。
- 真实浏览器：Playwright + Chrome，无任何 `route.fulfill` 伪造。

#### 结果

| 层 | 用例数 | 结果 |
| --- | --- | --- |
| 后端真实 API 链路 | 21 | **21/21 通过**：建班→激活→入班→教师建课→送审→审核→发布→学生提交→批注→退班→报表/设置/列表 |
| 后台页面遍历（真实登录后） | 17 页 | **17/17 HTTP 200、零控制台报错、零 5xx** |
| 真实写操作（UI 触发） | 3 | 建学生账号（→ 库内账号 + 70 积分 + 审计 `student.created`）、建班级（→ 库内 `ui-class-*` + 审计 `classroom.created`）、保存内容安全策略 |

#### 验证脚本自身踩的坑（均非产品缺陷）

1. `getByLabel('初始密码')` 在「教师」和「学生」两个表单里都命中，`.last()` 填错框 → 浏览器原生校验拦住提交，
   表现为「点按钮没反应」。改为 `form.locator('input[type=password]')` 精确限定表单后通过。
2. 路径猜错：批注是 `/learning/submissions/{id}/annotate`（前缀 `/learning`）、审核队列是 `/courses/admin/review`、
   设置是 `/settings`（无子路径）。
3. 权限设计正确但测试没对齐：课程由管理员创建时教师不是作者，不能发布；任教要传 `teacher-<hash>` 的 userId 而非用户名；
   新建班级默认 `paused`，发布前需 `open`。

#### 结论

后台主链路（账号/班级/课程/审核/学习提交/批注/退班/报表/设置）在真实数据上闭环成立。
**仍未验证**：需要外部资源的图片/音乐/视频真实供应商出图、支付、以及生产库上的同等轮次（本轮用副本库，避免污染生产）。

### 8.12 智能体栏目：提示词驱动 + 双来源工作台（2026-11-28）

**背景**：原「智能体中心」只有标识/名称/能力/年级四个字段，**没有提示词**，后台决定不了智能体行为；
`/agents` 是让学生自己写指令的编辑器，`/admin/agents` 配出来的只是个空壳。需求是两种来源并存：
管理员在后台配好（如写作文智能体、算术智能体），学生在前面自己建。

**数据**：`managed_agents` 增 `instructions / description / icon / sort_order`（SQLite 用 pragma 补列、
Postgres 用 `add column if not exists`）。老库同 id 的旧记录没有提示词 → 自动继承内置默认提示词，不会升级后变空壳。

**提示词怎么决定行为**：`compose_agent_prompt()` 拼「老师提示词 → 输出形式要求 → 平台儿童安全底线 →
历史对话 → 本次问题」。输出形式五档（文字/网页/画面描述/视频脚本/歌词），后三档产出可直接使用的文本，
不触发媒体任务，避免多花一份媒体成本。

**形态**（`/agents` 单页工作台）：

| 区域 | 内容 |
| --- | --- |
| 左栏 | 「全部 / 我的」分段 + 滚动列表 + 底部「创建智能体」；「我的」为空时给空状态插图与文案 |
| 右栏 | 选中即对话（历史对话下拉、新对话、示例问题、逐轮追问）；点创建切换为就地表单 |
| 创建表单 | 名称、提示词（3000 字计数）、类别、输出形式、模型，附四个模板 |

`/agents/<id>` 收敛为 302 到 `/agents?agent=<id>`，避免两套对话界面；`/agents/my` 保留为完整编辑页
（模板/工具/删除），从头部的「完整设置」进入。

**验证**：后端全量 1146 passed；前端 tsc 干净、192 单测、`next build` 44 路由；本地真实链路
（副本库 + uvicorn + next start + Playwright，零伪造）11/11：全部列表 9 条、默认选中并展示对话头、
「我的」空状态、模板填充、创建后面板自动切到新智能体、老链接重定向、390px 无横向溢出。
学生自建智能体发消息 `POST /student-agents/sessions/{id}/messages` 打真实网关，假 key 返回中文 502（预期）。

**部署（2026-11-28 12:13）**：`rsync` 三处（`apps/web/app`、`apps/web/src`、`apps/api/app`）→
`build api enrichment web` → `up -d api web`，未启 caddy。外网验收：`/` 200、`/agents` 200、
`/agents/my` 200、`/api/health/ready` 200、`/agents/essay-coach` → **307** → `/agents?agent=essay-coach`；
线上 CSS chunk 已含 `agent-hub`；只读 `pragma` 确认 `managed_agents` 10 列齐全（`instructions/description/icon/sort_order` 已补），
当前 0 条记录，前台显示内置智能体；api 启动日志无异常。

**未完成**：图片/视频/音乐三档目前只出文本（分镜、描述、歌词），不出图不出片。线上真实登录的
「后台建 → 学生见 → 对话」还缺一次人工点击（本地已用副本库跑通全链路，线上未持有管理员/学生凭据）。
站点 `favicon.ico` 404 是既存问题，与本次无关。

### 8.13 后台整体盘点：五项缺口补齐（2026-11-30）

**背景**：海鸥问「后台是不是全部按需求完善了」。按 10 个导航模块逐页比对 `admin-prd-v1.md`、
`admin-v1-progress.md` 与实际代码，发现的问题不是「没做」，而是**接口做完了、界面上够不到**。

| 模块 | 盘点结论 | 缺口 | 处置 |
| --- | --- | --- | --- |
| 工作台 | 只有规模指标 + AI 能力 + 最近作品 | 没有待办：待审课程/作品、失败任务、将到期账号要自己一页页翻 | 新增「需要处理」四卡，各带跳转；补「常用入口」 |
| 账号管理 | 批量开户、目录维护、积分、有效期齐全 | 生成完就没了：刷新页面查不到「昨天开了几个、为什么少了」；老师只能一个个建 | 新增分发记录（批次号/请求/成功/账号）；新增教师批量创建 |
| 课堂与排课 | 创建、状态、成员任教、多时段排课、监看 | 无 | — |
| 作品库 | 上架/下架/重送审/编辑/删除/导入 | **回收站只在「批量导入」页底部**，作品库删完找不到恢复入口 | 回收站抽成独立面板，作品库新增第三个 tab |
| 课件与课程 | 建课→送审→通过→发布→版本回滚→导出→归档 | 课件不能替换，改版只能删了重传（课时绑定一起丢） | 新增 `PUT /courses/materials/{id}` + 行内「替换」 |
| 灵感卡 | **只有发布表单** | 库内 16 条已发布卡在后台完全不可见、不可改、不可删 | 新增 `GET /inspiration/manage`、`PUT /inspiration/{id}`，页面改双 tab |
| AI 能力中心 | 供应商/额度/任务/运维四 tab | 无 | — |
| 智能体 | 提示词驱动 + 双来源 | 图片/视频/音乐三档只出文本（业务已定） | 保持 |
| 内容安全 | 策略 + 检测 + 审计 | 无 | — |
| 系统 | 基础设置 + 提示词模板 + 会话安全 | 无 | — |

#### 五项的落地口径

1. **灵感卡管理**：管理列表对平台管理员给全量（含平台种子卡）、对机构管理员按可见范围过滤；
   编辑走 `PUT`，**不动附件**（避免一次改标题把素材弄丢），归属只允许平台管理员改。
2. **回收站入口**：`work-trash-panel.tsx` 独立组件，作品库第三个 tab 渲染；恢复后回调刷新作品列表。
   `assets-panel.tsx` 里同步移除回收站，避免两处入口和两套轮询。
3. **工作台待办**：四条来源各取一次，任一失败只回落 0，不阻断整页；`?state=pending` 让作品库
   跳过去直接筛出待处理。
4. **分发记录**：新表 `account_provision_batches`（SQLite 建表 / PG `runtime_` 前缀），
   记录请求数、实际写入数、班级、操作者、初始积分、有效期与实际账号名；
   `GET /organizations/{id}/provision-batches` 按时间倒序。
   同前缀重跑由生成器自动续号，「跳过数」恒为 0，页面仍分三列展示，一旦出现差异立刻可见。
5. **课件替换**：先写新文件再删旧记录，中途失败最多留一份多余文件，不会出现「旧删了新没写成」；
   保留 `lessonId`，学生端不会先看到课件消失再看到出现。
6. **顺手补齐**：教师批量创建（前缀 + 序号 + 统一密码 + CSV 凭据）；
   全站 `favicon.ico` 404 改为 `app/icon.svg`（Next 自动注入 `<link rel="icon">`）。

#### 验证

| 层 | 结果 |
| --- | --- |
| 后端 | **1157 passed**（基线 1146，+11：灵感卡管理 4、分发记录 3、课件替换 2、教师批量 2） |
| 前端 | **232 passed / 0 fail**（基线 227，+5 契约测试锁定五项入口；`npm test` 全量实跑）；`tsc` 干净；`next build` 通过 |
| 真链路（副本库 + 真 uvicorn + next start + Playwright，零伪造） | **33/33**：13 条路由全 200、工作台待办 4 卡、灵感卡 17 行并可编辑保存、回收站 tab、分发记录写入、课件「替换」真上传 v1→v2 且行数不变、灵感卡删除二次确认后行数 -1、零 JS 错误、零 5xx |
| 视觉 | 工作台/灵感卡/回收站/分发记录四张实拍逐张核对，无错位与溢出 |

#### 部署与外网验收（2026-11-30）

代码同步（`apps/web/app`、`apps/web/src`、`apps/api/app` 三处 rsync，web 侧 `--delete`）→
`docker compose -p shaoerseaaicomcn build api enrichment web`（52s，命中缓存）→ `up -d api web`。
**未启 caddy proxy**（会抢 80/443）；`enrichment` 只重建镜像未重启，避免打断在跑任务。

| 外网项 | 结果 |
| --- | --- |
| `/`、`/admin/sign-in`、`/api/health/ready`、`/icon.svg` | 全 200（icon 为 `image/svg+xml`，`favicon.ico` 404 已消失） |
| 后台 13 条路由 | 全 200 |
| 新后端路由 | `GET /organizations/{id}/provision-batches` 401、`POST .../staff/batch` 405、`GET /inspiration/manage` 401、`PUT /courses/materials/{id}` 405 —— 均为「已注册、需鉴权」，非 404 |
| 新表 | `account_provision_batches` 已建，11 列齐全，线上 0 行（尚未真开过批量） |
| 前端产物 | 三个页面 chunk 内含本轮文案（回收站/加载更多已删除作品/30 天内都能恢复、灵感卡列表/学生端预览、需要处理/常用入口/待审作品/生成失败） |
| 静态资源 | 5 个后台页面共 13–14 个 chunk/CSS 全部 200，零 404 |
| 容器日志 | 重启后 6 分钟内 api / web 零 error、零 traceback；`api healthy` |

**注意**：后台是纯客户端渲染，SSR 只有 9.4KB 骨架，**用 curl 抓 HTML 里搜文案必然搜不到**——
线上校验前端改动要看 `/_next/static/chunks/app/<route>/page-*.js` 的内容，或用浏览器实跑。

**仍缺人工观感**：生产管理员账号只有海鸥本人持有，本轮未在生产造临时管理员，
四张实拍来自副本库真链路（同一份源码 + 同一 Next 配置）。建议海鸥登录后看四眼：
工作台「需要处理」、作品库「回收站」tab、灵感卡「列表/发布」双 tab、账号管理「分发记录」。

### 8.14 遗留三项收口：账号资料、意图路由、任务六态（2026-11-30）

**背景**：海鸥「全部完成」。第八节表里还剩三项纯代码欠账（其余要 key / 预算 / 真实 PG，做不了），
一次做完。另有一个真链路里才暴露的 CORS 漏配，顺手修掉。

| 事项 | 之前 | 现在 |
| --- | --- | --- |
| 个人资料（昵称 / 头像） | 无字段、无接口，`/settings` 只能改密码 | `platform_users` 加 `display_name` / `avatar`（SQLite pragma 迁移、PG `add column if not exists`）；`PATCH /auth/profile`；设置页新增「个人资料」卡片，8 个内置图案 |
| 五类意图路由接线 | `dispatch` 只认显式 `agentId` | `agentId` 可空 → `infer_capability(prompt)` → 同能力已发布智能体（按 `sort_order` 稳定）→ 无同能力回落 TEXT；响应带 `routedBy` / `capability` |
| `JobState` 四值 | queued / running / succeeded / failed | 补 `retrying`（失败后等重试，**仍可认领**）与 `cancelled`（主人不可用/人工取消，积分已退）；`CLAIMABLE_STATES` / `LIVE_STATES` 作单一来源 |

#### 落地口径

1. **头像刻意不做上传**。未成年人的真人照片要过内容审核、还占存储，这一版只给 8 个内置图案
   （sprout / star / cloud / wave / flame / leaf / moon / mountain），库里只存 key，前端按 key 画 SVG。
   以后要做上传，加的是「存 URL」而不是换这套 key。
2. **改资料不吊销会话**。改个名字把人踢下线是过度反应；改密码才吊销全部会话。
3. **昵称 24 字上限、内部连续空白压成一个空格**；空串表示没设过，各处回落到登录名/首字。
4. **显式 `agentId` 永远优先**。老调用方（含测试）行为一字不变，`routedBy: "explicit"` 可验证。
5. **取消 ≠ 失败**。取消是主动止损，页面用灰字「已取消」，不标红；`job_verdict` 里归到 failed，
   让孤儿预留清扫照退不误（`release_orphan_reservation` 对不存在的预留幂等，重复扫不会多退）。
6. **取消的任务也能重新排队**。老师把账号恢复后要救得回来，所以 `retry` 接受 `FAILED` 与 `CANCELLED`。

#### 顺手修的两处

- **CORS 漏了 PATCH**：`allow_methods` 里只有 GET/HEAD/POST/PUT/DELETE/OPTIONS。生产走同源
  `/api` 反代（浏览器不预检）所以线上正常，本地 next + uvicorn 分端口时预检直接 400 —— 真链路里
  第一次就撞上了。已补 `PATCH` 并加 `tests/auth/test_cors_preflight.py` 锁住四种写方法。
- **六张指标卡按 4 列排会剩两张孤零零在第二行**：新增 `.admin-metrics--triple` 走 3×2，
  规则放在 1180px 媒体查询之前，窄屏照常降成 2 列 / 1 列。

#### 验证

| 层 | 结果 |
| --- | --- |
| 后端 | **1174 passed / 0 failed**（基线 1157，+17：资料 6、意图路由 5、六态 5、CORS 预检 1） |
| 前端 | **235 passed / 0 fail**（+3 契约：资料表单、`agentId` 可空、六态标签与筛选）；`tsc` 干净；`next build` 通过 |
| 真链路（生产库副本 = 旧 schema + 真 uvicorn + next start + Playwright，零伪造） | **19/19**：启动自动补两列、`PATCH` 写库、`/auth/me` 回读、非法头像 422、设置页保存后刷新仍在、身份块显示昵称与图案、后台六卡与「已取消」筛选、零 JS 错误、零 5xx |
| 视觉 | 资料卡（8 图案选中态、44px 触控下限、窄屏 4×2）与任务六卡逐张核对；六卡由 4 列孤行改 3×2 后重拍确认 |

**仍未完成（需外部资源，非代码）**：视频/音乐供应商 key、真实供应商 V1–V8 与单价预算、
真实 PostgreSQL 验收、备份演练四项边界、压测，以及海鸥本人对真实设备观感的人工复核。
