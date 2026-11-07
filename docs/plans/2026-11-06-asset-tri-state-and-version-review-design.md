# 作品三态分离与版本审核 · 立项设计

> **状态**：已评审·已拍板（2026-11-06 海鸥确认按建议全选 A，回填人工触发）— 可作为开发依据
> **最后核对**：2026-11-07
> **说明**：设计提案 + 落地进度追踪。S0–S5 全部完成，另含 gateway 历史遗留修复、发版门禁复核与 E2E 历史欠账修复。事实判断基线 HEAD `aaac669`，落地后行号以当前工作区为准。

---

## 〇·壹、开发进度追踪（2026-11-07 起）

| 阶段 | 状态 | 落地提交 | 验收门禁 | 备注 |
|---|---|---|---|---|
| S0 决策前置 | ✅ 完成 | `97dcc29`（拍板锁定） | 8 项 D1–D8 + 底账口径 | 不写代码 |
| S1 写入口统一 + 状态机内核 | ✅ 完成 | `2c20c15`（内核+双份存储地基）+ `14467bf`（写入口统一） | U1/U2/U6/U9 + 新 U2 路由守卫；projects 98 passed、API 408 passed | `catalog.review` 收私有 `_review`；新增 submit/withdraw 端点；W07 publishAsExample 单次事务 |
| S2 数据层 + 双份迁移 + 回填 | ✅ 完成 | `2c20c15`（creative_assets 30 列双份存储 + 状态机内核）；`56ea6ac`（html_versions/html_projects 加列双份迁移 + HtmlProject.active_version_id + migrate 元组补齐）；`c418f80`（存量 50 件回填脚本 + 守卫测试 U5/U7/U8，CLI dry-run 默认） | U5/U6/U7/U8、V15–V18 | 回填脚本按 D3 全 submitted，纯 UPDATE 幂等、不造版本行；真实库触发需人工 `--confirm` |
| S3 三态分离读取点改造 | ✅ 完成 | `f20b027`（后端闸门）+ `465bf10`（前端契约/统计/标签）+ `8cc0c54`（R63 详情页提交撤回按钮） | I1/I2/I6、V6/V7 全绿；projects+sharing+media 136 passed；tsc 全量 0 错 | 后端外泄闸门 R01/R05/R06/R11/R15/R18/R20/R24/R25/R27/R28/R29 全部改用 `is_published`/`is_in_review_queue` 复合判定；R09/R10 经复核由既有 `require_role(teacher/admin)` manager-only 角色闸满足（学生本就调不到元数据/媒体编辑端点），设计原标「待拍板」维持；前端 R68 契约 + R61 四态统计 + R60 素材标签 + R63 详情页创作态标签与提交/撤回按钮已落地；R55/R56/R57 经核查服务端口径已正确无需改。R66 工作台「保存草稿/提交」W01 创建期动作未专门验证（创建流路径独立），列为 S3 收尾观察项 |
| S4 版本审核 | ✅ 完成 | `cdad603`（uuid + 增量 upsert + 三通道指向）+ `f09dab7`（回归补丁：课程测试适配 uuid）+ 本批次（问题 B 根治） | I3/I7/I8 已守卫；projects 109 passed；API 419 passed（当时 6 个预存 gateway 序列化失败，已由下方收尾行修复） | **第一批**：versioning uuid 主键；html_service._persist 增量 upsert 保留审核态（根治「重新生成抹掉已审版本」）；`reviewed_version` 三通道优先指向 `reviewed_version_id`（已审版本）。**问题 B 根治**：`catalog.upsert_student_webpage` 按 `(project_id, owner_user_id, organization)` 复用单条作品，不再每次新建 asset；`routes.py:90-154` 由 `asset_catalog.create` 改为 `upsert_student_webpage`（W03 根因消除）；新增 `test_regenerating_a_webpage_reuses_the_same_asset` 守卫 I3，重写 `test_download_returns_the_reviewed_version_even_when_a_newer_version_exists` 走真实 submit→approve 流程验证 I7/I8（被审版本锁定后即使生成 v2、丢失制品也只重建 v1）；`test_work_origin` 静态守卫同步（routes.py 改查 `upsert_student_webpage(`，catalog.py 查 `origin="student"`）。前端无契约变更：`workspace/html/page.tsx` 以 `project_id` 为稳定键，assetId 稳定复用更契合 |
| S5 集成、E2E 与回归 | ✅ 集成与回归（API 级）；浏览器 E2E 已全绿（见下方收尾行） | 本批次（test_tri_state_version_integration.py） | E1/E2/E5、I3/I7/I8、V6/V7、R05/R06/R15 全绿；projects 110 passed；API 420 passed（当时 6 个预存 gateway 序列化失败，已由下方收尾行修复） | 新增端到端集成测试覆盖「生成 v1→提交→审核通过锁定 v1→生成 v2→审核队列仅 1 条 + 对外下载锁 v1」全链路；反向验证 R05/R06/R15 草稿不外泄；浏览器级 E2E 不在此 API 测试环境范围 |
| 收尾｜gateway 历史遗留 | ✅ 完成 | 本批次（独立 BugFix） | `test_gateway.py` 18/18；全量 API **426 passed / 0 failed**（首次全绿） | 根因：httpx 0.26.0 用 stdlib `json.dumps` 默认参数（键值后有空格、中文转 `\uXXXX`），存量测试却硬编码紧凑 JSON `'"max_tokens":1'` 与 UTF-8 中文字节；源码 `gateway.py:129-133` 用标准 `json=payload`，行为正确。修复只在 `apps/api/tests/models/test_gateway.py`：加 `json_body()` 统一把请求体解析成 dict，断言改为 `body["max_tokens"] == 1` / `body["messages"] == [...]`（比原子串匹配更严），首例新增「明文 Key 不进请求体」断言；生产源码零改动。QA 反向敏感性实验（去掉 max_tokens / 改成 10 / 篡改 prompt）证明断言真实报红，非假绿 |
| 收尾｜发版门禁复核（2026-11-07） | ✅ API/前端门禁全绿；浏览器 E2E 欠账已由下方收尾行修复 | 无代码改动（仅文档/日志） | `tsc --noEmit` 0 错；`apps/web` 单测 109/109；`next build` 成功；全量 API **426 passed / 0 failed**（串行独立跑） | 环境适配：`pnpm` 不在非交互 shell 的 PATH，改用 `npm --prefix apps/web` + 本地 `node_modules/.bin`；E2E 用 `PLAYWRIGHT_BASE_URL` 绕开 `playwright.config.ts` 里写死的 `pnpm dev`，`unset` 代理变量并以生产构建 `next start` 承载。**并发坑**：全量 pytest 与 `next build` 并行时出现 426 errors（`apps/api/tests/conftest.py` 的 autouse fixture 依赖 `tmp_path`，`--basetemp` 竞争导致每条用例 setup 失败），串行独立重跑 426/426 绿；制度化：全量回归串行执行、使用独立 basetemp。**E2E 现状**：生产模式 36 passed / 11 failed，dev 模式 37/10；11 个失败均为 UI 改版后 E2E 未同步的历史欠账（E2E 文件最后改动 `f5d186d` 远早于本批起点 `2c20c15`；失败页除 `admin/assets` 外本批零改动，且该改动仅为上传参数 `publishAsExample`），表现为首页/登录/后台表单/HTML 工作台的文案与 label 失配、下载事件超时，与本批三态/版本审核无关，已由下方收尾行修复 |
| 收尾｜E2E 历史欠账修复（2026-11-07） | ✅ 完成，浏览器 E2E 首次全绿 | 本批次（独立 BugFix，software-company 团队：工程师修复 → QA 独立回归） | Playwright **47 passed / 0 failed**（生产构建，连跑 2~3 轮稳定）；`tsc --noEmit` 0 错；前端单测 109/109；`next build` 成功；QA 路由判定 `NoOne` | 11 条失败中 **9 条为测试断言过时**（`/admin/users` H1 改「账号目录」用 `level:1` 精确锁定；`/admin/showcase` label 改「作品说明（每行一步）」「设为示例作品」；首页品牌 ✦ 被 aria-hidden 改 `exact:true`；3 条 HTML 工作台用例补 `loginAsStudent` 以适配 `StudentAccessGate`；未登录用例由「存在去登录链接」升级为 `toHaveURL` 实际重定向断言；`staff-lifecycle` 补 `staff/expiring` 路由 mock），**2 条为真实产品缺陷**：`no-downloads.css` 首条规则用 `a[download]` + `button:nth-of-type(4)/(5)` 把「下载作品」控件 `display:none`，导致 download 事件永不触发。删除该隐藏规则，并删掉 `works/[id]/page.tsx` 的空实现 `downloadUpload()` 与「下载上传文件」死按钮，两条下载 spec 零改动通过。**产品行为变更（需海鸥确认）**：「下载作品」入口重新可见。依据：`f5d186d` 同一提交说明写「作品下载补 404 与中文名 RFC 5987」「修复下载串版本、中文名下载 500」，`docs/generated-file-access.md:51` 把「预览、下载」列为浏览器验收项，且该 `nth-of-type` 选择器会随 S3 新增的条件按钮漂移、误隐藏「分享作品」。QA 逐条核查权限：下载与预览共用 `fetchWorkMedia` 鉴权通道，后端 R15/R20/R29 闸门 + 机构隔离完整，草稿/未审核、非作者、跨机构四类场景均无越权向量，未新增网络入口。断言保护力未削弱（4 个 spec 的 `expect()` 数 28/6/13 不变、63→64，无 skip/xfail/删断言），工程师与 QA 各自做反向敏感性实验（3/3、4/4 报红）证明非假绿 |

> 进度追踪为开发辅助，不改设计内容（设计决策以 8.1 实施计划为准）。

---

## 评审结论（2026-11-06 已拍板，海鸥确认按建议全选 A）

> 本文由「待评审」转为「已拍板」，可作为开发依据。S0 决策前置已于 2026-11-06 一次性拍完，未边做边定。开发须独立成批，不与 D2 / F7 / 其他功能混批。

### 已拍板项（D1–D8 + 口径 + 回填）

| 项 | 结论 | 关键理由 |
|---|---|---|
| D1 字段命名 | A：新增 `work_state`，保留 `review_state` 原名 | 12 处 approved 判定不动，改动面最小 |
| D2 旧版本下架 | A：新版本通过旧版标 `superseded` 下架，内容保留 | 解决审核队列堆副本，同项目只 1 张卡 |
| D3 存量默认态 | **A：50 件全回填 `submitted`，可见性不变** | 决定展示墙不空；B/C 会线上回退 |
| D4 自动上架 | A：改服务端 `publishAsExample` 一次事务，删前端二次调用 | 保运营效率，消 pending 孤儿 |
| D5 草稿扣费 | A：照常扣，不改扣费链路 | 生成即耗真实成本；真实库账本空无法验时机 |
| D6 草稿外泄 | A：分享/作业/互动一律禁止（409/403/过滤） | 先堵所有外泄路径 |
| D7 恢复态 | A：恢复保原态；已发布可删（删即撤分享） | 与现有 restore 语义一致 |
| D8 学期维度 | A：本次不引入班级/学期维度 | 真实库班级三表 0 行、无 teacher，无法验收 |
| 底账口径 | 确认「上传自动上架」= 前端 `admin/assets/page.tsx:115` 二次审核调用 | 附录 C2 已核实 |
| 回填触发 | **人工触发，不随启动自动跑** | 「启动自动改生产账目」需解禁，风险大于收益 |
| 真实账号验收 | 与 V7 合并排期，先人工开 teacher 账号建任教关系 | 真实库无 teacher，无法靠夹具验收 |

---

## 〇、证据口径与本文边界

### 0.1 本轮实际做了什么（静态核查）

| 动作 | 说明 |
|---|---|
| 读源码 | 逐行读取后端 `projects/`、`sharing/`、`courses/`、`media/`、`agents/`、`usage/` 相关文件与前端相关页面 |
| 阴性判断复核 | 所有「文件里没有 X」的结论一律用 Grep 工具（`output_mode=content`）复核，未使用 shell grep 的阴性结果下结论 |
| 版本状态 | `git rev-parse HEAD` = `aaac669d7d215db46056f728db8551f6ebe3b445`；`git branch --show-current` = `main`；`git status --short` 为空 |
| 文件改动 | **本轮只创建本文件，未修改任何现有文件**，未 `git add` / `commit` / `checkout`，未启动服务，未写 `var/platform.db` |

### 0.2 本轮没有做什么

- 未运行任何 pytest / pnpm test / tsc，**未启动服务、未产生任何实测数据**。本文不把任何结论写成「已验证」「测试已通过」；3.4 状态表里的「已通过」是 `review_state==approved` 的**审核态枚举标签**，不是测试结论。
- **未对 `var/platform.db` 建立任何连接（连只读连接也未建立）**。本文 0.4.1 的真实库数字由主理人于本轮转交，口径为 2026-11-06 13:30 CST 的 `file:var/platform.db?mode=ro` 只读查询（wal/shm 均为 0）；**本轮未复跑、未复核**，与本文自己的静态推断严格分列，不写成「本轮实测」。
- 未写实现代码。文中的 DDL、状态迁移表、字段清单是**设计说明**，不是可粘贴的实现。
- **阴性判断的方法论**：本文所有「文件里没有 X」的结论，检索范围与结论范围严格一致——单文件结论只扫单文件，目录级结论扫该目录，全仓级结论用 Grep 覆盖仓库根及所有 `apps/api/app/` 子目录，不按模块名主观缩小范围（主理人 2026-11-06 提示：`infer_capability` 的「零生产调用」结论曾因只扫 `agents/`、`media/` 而漏掉 `apps/api/app/polishing/routes.py:12,91` 与 `apps/api/app/main.py:197`）。**本文未引用 `intent.py` / `infer_capability` / 「零生产调用」等表述**（Grep 复核本文仅两处「零调用」均指 `list_expired`），故该纠错不涉及本文；`list_expired` 的零调用结论已按全仓 Grep 重新复核，当前仍成立。

### 0.3 标记约定

| 标记 | 含义 |
|---|---|
| 【静态核查】 | 结论来自 HEAD `aaac669` 源码阅读 + Grep 复核，带具体路径与行号 |
| 【真实库只读实测·2026-11-06】 | 主理人转交的只读实测数字（本轮未连库、未复跑），与静态推断分列，见 0.4.1 |
| 【上游记录·需人工核实】 | 结论抄自既有文档，本轮未复跑、未复查，不作为设计硬前提 |
| 【设计推断】 | 基于静态事实的推演，尚未经运行验证，落地前须以测试确认 |
| 【待拍板】 | 需要海鸥决策，本文只给选项与推荐，**不替他决定** |

### 0.4 引用的事实：实测与静态分列

#### 0.4.1 真实库只读实测（2026-11-06 13:30 CST，主理人转交，本轮未复跑）

> 口径：`file:var/platform.db?mode=ro`，全程只读，查询后 `var/platform.db-wal` / `-shm` 均为 0。**本轮本人未连库、未复跑**；以下数字仅用于第五章回填、第七章验收、第九章风险的设计约束，不得写成「本轮已验证」。

| 表 / 项 | 实测值 | 对本次设计的直接影响 |
|---|---|---|
| `creative_assets` | **50 件** | 存量回填对象；B2 必须覆盖全部 50 件 |
| `html_versions` | **0 行** | **存量作品 100% 没有版本记录**；5.3「极端情况」按此设计，B4 在真实库上是空操作 |
| `html_projects` | **0 行** | 同上；`reviewed_version()` 的 title 兜底在真实库上必然找不到版本 |
| `classrooms` / `classroom_memberships` / `classroom_teacher_assignments` | **均 0 行** | 任何「按任教班级过滤审核列表」在真实库上无从验证 |
| `platform_users` 角色分布 | `platform_admin` 2 + `student` 60；**无 `teacher` / `organization_admin`** | 「教师审核队列」在真实数据上**从未跑过**；7.5 列为不可验证路径 |
| 悬挂引用 | 30 个学生带 `class_id='class-001'`，该班级不存在 | D8 不引入班级维度的实证理由 |
| `share_links` | **0 行** | 迁移期无存量链接需撤销/迁移；但 V7 反向验证仍须保留（防未来） |
| `media_jobs` | 6 行，全部 `succeeded` | 与账本 0 行对不上，无法归因（K1、7.5） |
| `model_calls` | 15 行（2026-10-03 / 10-08 真实供应商调用） | 账本 0 行，无法把生成与扣费关联（K1、7.5） |

补充（同一份只读实测口径，`docs/plans/2026-11-06-open-decisions-and-budget.md:17-19`）：`usage_entries` / `usage_committed` / `usage_reservations` 均 0 行。

#### 0.4.2 上游文档记录（需人工核实）

| 事实 | 出处 | 本轮处置 |
|---|---|---|
| 展示墙有 34 件 `is_example=1 且 approved` | `docs/plans/2026-11-05-scope-freeze-and-rollout.md:36` | 【上游记录·需人工核实】本轮未复查；D3 推荐选项据此，但主理人给的真实库实测只提供 `creative_assets` 50 件总数，**未给 `review_state` 分布** |
| `html_versions` 只有 6 列、无审核字段 | `apps/api/app/projects/html_service.py:44`、`:148` 建表语句 | 【静态核查】本轮已逐行确认，不依赖上游 |
| 本地库约 114 MB，SQLite 单机 | `docs/plans/2026-11-05-scope-freeze-and-rollout.md:129` | 【上游记录·需人工核实】仅作为「不引入新存储」的约束背景 |
| 全量测试基线 654 passed / 4 skipped / 0 failed，前端 90/90 | `docs/plans/2026-11-05-scope-freeze-and-rollout.md:308` | 【上游记录·需人工核实】仅作为验收口径背景 |
| PG 路径无自动化覆盖（无真实 PG 集成测试） | `docs/plans/2026-11-05-scope-freeze-and-rollout.md:150`、`:310` | 【静态核查】`tests/unit/test_postgres_html_workspace.py:19` 为 fake-psycopg 桩测；【上游记录】真实 PG 未连过 |

> 路径基准：下文所有相对路径均相对仓库根 `/Users/apple/文件存储/AI 教育/星芽 AI 创作岛`。

### 0.5 本文与既有文档的关系

- `docs/plans/2026-11-05-scope-freeze-and-rollout.md:108-115`：三态分离估 4–6 人日、版本审核估 5–8 人日，并明确「**不跟前五项混批，单独出设计、单独验收**」。本文即该要求下的单独立项设计。
- `docs/plans/2026-11-06-open-decisions-and-budget.md:168`：「三态分离与版本审核另见 `docs/plans/2026-11-06-asset-tri-state-and-version-review-design.md`，不在本文范围」。【静态核查】该链接在本文件创建前为死链；本文件创建后即补上，未修改被引用文档。
- 本文**不重开**范围冻结已下线的能力（见 1.3）。

### 0.6 行号基准与并行改动提示（收尾复核时补记）

**本文所有行号以 HEAD `aaac669` 的干净工作区为准**——这是任务指定的核查基线，也是 0.1 节记录的 `git status --short` 为空时的树。评审时若需逐行对照，请用 `git show aaac669:<path>`。

本轮收尾复核（`git status --porcelain -uall`）发现工作区**已不再干净**，出现一批**非本轮产生**的改动（其它并行任务：班级成员/任教关系后台入口、文档订正）。其中：

- `apps/api/app/**` 后端源码**未在改动清单内**，本文全部后端证据的行号在当前工作区仍然准确；
- `apps/web/src/api-client.ts` 的改动是文件末尾追加，`:248 / :267 / :269 / :272 / :502` 经 Grep 复核**未漂移**；
- 以下 3 个文件被插入/追加了代码，本文引用的是 **HEAD 版本行号**，当前工作区对应行号经 Grep 复核如下：

| 文件 | 本文引用（HEAD `aaac669`） | 当前工作区对应行 | 备注 |
|---|---|---|---|
| `apps/web/app/admin/assets/page.tsx` | `:115` W07 自动 `reviewWork(..., "approved", true)` | `:121` | `:42`/`:50` → `:44`/`:52`；`:147` 勾选框 → `:154`；作品库表格行整体下移 |
| `apps/web/app/admin/showcase/page.tsx` | `:21` / `:43` / `:52` | `:28` / `:64` / `:73` | 该页被追加了资料编辑相关代码 |
| `docs/plans/2026-11-05-scope-freeze-and-rollout.md` | `:108-115`、`:127-132`、`:136-142` | **未漂移**（Grep 复核命中 `:108/109/111/113/115/127/129/134`） | 该文件 `:164` 之后追加了「2026-11-06 复核」段落，本文对 `:150`、`:199`、`:290-296`、`:304-306`、`:308`、`:310` 等引用整体约 **+13～15**（例：原 `:310`「PG 侧代码有实现」→ 当前 `:325`） |

另外，被并行订正后的 `scope-freeze-and-rollout.md:335-336` 已新增两行指向本文（「未完成，已单独立项」），并在 `:136` 将「已知缺口 1（作业版本快照）」标注为「已补齐」——**这与附录 C1 的核查结论一致**，本轮未修改该文档。

`docs/plans/2026-11-06-open-decisions-and-budget.md` 在本轮为未跟踪新文件（`??`），本文读到的版本行号以其当前内容为准。

**本轮未修改上述任何文件**；0.1 节「只创建本文件、未改任何现有文件」的结论不变。工作区变动清单请以 `git status --porcelain -uall` 为准，并与并行任务负责人核对。

---

## 一、目标与非目标

### 1.1 要解决的两个教学场景问题

**问题 A：学生还在改的东西被老师看到。**

【静态核查】`CreativeAsset` 只有 `review_state` 一个状态维度（`apps/api/app/projects/catalog.py:59`，默认 `"pending"`），没有「草稿 / 已提交」维度。Grep 复核：`apps/api/app/projects` 全目录检索 `draft|草稿|submit|提交|work_state|authoring|lifecycle|submitted_at|review_status` → **No matches found**。所有 6 处创建入口（见 2.2 W01–W06）都调用 `catalog.create(...)` 且不传 `review_state`，因此**作品一生成就是 `pending`，直接进审核队列**。

- 学生侧生成网页：`apps/api/app/projects/routes.py:128-141`，`asset_catalog.create(...)` 后返回 `assetId`。
- 教师审核列表 `GET /works/review`（`apps/api/app/projects/asset_routes.py:182-191`）→ `list_for_review`（`catalog.py:231-249`）**只按 `review_state` / `featured` / `origin` 过滤，不看创作态**。
- 教师首页待办 `apps/web/app/teacher/page.tsx:23` 直接 `listReviewWorks({ reviewState: "pending" })`。

结果：学生点一次「生成」、还在迭代的半成品，就出现在老师的待审列表里；老师不知道这是「还没交的」还是「交了等审的」。

**问题 B：出新版本后审核队列堆同一作品多个副本。**

【静态核查】`apps/api/app/projects/routes.py:90-154` 的 `POST /{project_id}/html/generate` 每次调用都做两件事：

1. `html_service.generate(...)`（`:100`）→ `_generate`（`html_service.py:80-112`）→ `create_version(...)`（`versioning.py:26-35`）**追加一个新 `HtmlVersion`**，并把 `project.current_version_id` 指向它（`:34`）；
2. `asset_catalog.create(..., version_id=version.version_id)`（`:128-141`）**再新建一个 `CreativeAsset`**，默认 `pending`。

因此同一 `project_id` 每生成一次，审核队列里就多一条 asset 副本，彼此 `version_id` 不同但标题/作者相同。【静态核查】`catalog.py:231-249` 的 `list_for_review` 没有任何按 `project_id` 去重或「只取最新已提交版本」的逻辑，`asset_routes.py:191` 也未做去重。这正是上游「审核队列会堆同一作品的多个副本」（`scope-freeze-and-rollout.md:109`）的代码根因。

### 1.2 本次明确要达成的目标

1. 引入**创作态（草稿 / 已提交）**，让「学生还在改」与「交给老师审」成为两个不同动作，老师默认只看「已提交且待审」的作品。
2. 引入**版本审核**：一个作品只有一个「当前有效版本」进入审核与展示，出新版本不再新建 asset 副本，旧版本不重复进审核队列。
3. 统一所有写入入口，保证**不存在绕过状态机直接把草稿变成已发布**的路径。
4. 全量改造读取点，保证改状态字段后展示墙、分享、下载、媒体直链、作业快照、回收站都不出现「草稿外泄」或「旧版本冒充」。
5. 存量 50 件 asset 与历史版本**幂等、可重跑、失败可回退**地迁移，且不中断现有服务。

### 1.3 非目标（明确不做）

| 不做项 | 依据 / 理由 |
|---|---|
| 按学期 / 班级档案严格隔离作品 | `scope-freeze-and-rollout.md:53-58` 已判定「转班授权快照」撤销，属需求变更而非补漏，本次不重开 |
| 跨版本 diff 编辑 | 本次只做「版本作为审核与快照的引用实体」，不做内容比对与合并编辑 |
| 实时协作 / 多端同步 / 离线优先 | `scope-freeze-and-rollout.md:132` 明确不做 |
| 重建 PostgreSQL / Redis / 腾讯云 COS | `scope-freeze-and-rollout.md:129` 明确不做；本次沿用 SQLite 单机 + 双份 PG 代码同步的既有多态 |
| 重新设计学生端视觉 | `scope-freeze-and-rollout.md:130` 明确不做；本次只在既有页面加控件 |
| 恢复专家团 / 家长端 / Skill、MCP、知识库管理界面 / 3D 首页 | `scope-freeze-and-rollout.md:17-26`、`:131` 已下线，不得在设计里拉回 |
| 新建 `asset_versions` 独立体系 | `scope-freeze-and-rollout.md:142` 的既定口径是「不引入新表，不新建 `asset_versions` 体系」；本次沿用 `html_versions` + `asset.version_id` |
| 修复积分账本 / 预留泄漏 / 备份恢复链路 | 属 P2-2 与 `open-decisions-and-budget.md` 的独立议题，本文只在风险章标注接口，不夹带改动 |
| 替海鸥决定第十章任何一项 | 本文只列选项、推荐与理由 |

---

## 二、现状建模

### 2.1 现有数据模型（逐字段）

**【静态核查】`CreativeAsset`**（`apps/api/app/projects/catalog.py:49-85`，`frozen dataclass`）：

| 字段 | 行号 | 类型/默认 | 本次相关性 |
|---|---|---|---|
| `asset_id` / `project_id` / `organization_id` / `owner_user_id` | 51-54 | str | 身份与归属 |
| `kind` / `title` / `preview_url` / `prompt` | 55-58 | | 内容 |
| **`review_state`** | **59** | `str = "pending"` | **唯一状态维度，取值 `pending/approved/rejected`**（校验见 `asset_routes.py:36`、`:57`） |
| `featured` | 60 | `bool = False` | 展示墙精选（`catalog.py:257`） |
| `cover_url` / `process_steps` / `grade_min` / `grade_max` | 61-64 | | 元数据 |
| `visibility` | 65 | `str = "organization"` | 与 `review_state` 共同构成可见性闸门（`asset_routes.py:112`） |
| `is_example` | 66 | `bool = False` | 展示标签，不参与后端过滤（Grep 复核 `is_example` 仅出现在持久化与 `asset_payload`） |
| `lyrics` / `duration_seconds` / `content` | 67-69 | | 内容 |
| **`version_id`** | **72** | `str = ""` | 「作品创建时对应的项目版本」，**默认空串兼容存量**（`catalog.py:70-72` 注释） |
| `deleted_at` / `deleted_by` / `deleted_reason` | 75-77 | `str = ""` | 回收站软删；`get()` 一处拦截即让下游全部 404（`catalog.py:213-226`） |
| `origin` / `origin_ref` | 83/85 | `student` / `""` | 来源维度（`catalog.py:22`） |

【静态核查】`CreativeAsset` 共 25 个字段，`catalog.py:382-393` 的 `PostgresCreativeAssetCatalog._row_to_asset` 按 `row[0]..row[24]` **位置映射**；`catalog.py:175-182` 的 `_load_storage` 同样按位置构造。因此**新增字段必须放在 dataclass 尾部**并同步所有位置构造点（详见 5.6 与 9.1）。

**【静态核查】`HtmlVersion` / `HtmlProject`**（`apps/api/app/projects/versioning.py:10-23`）：

```
HtmlVersion: version_id, title, html, teaching_steps          # :10-15，仅 4 字段
HtmlProject: project_id, owner_user_id, versions, current_version_id  # :18-23
```

Grep 复核：`versioning.py` 检索 `review|approv|reject|state|status|submitted|created_at|author` → **No matches found**。`html_service.py` 检索同组关键词 → 仅 `:102` 注释里 "revised by the student" 一处，无任何审核/状态/时间戳字段。

**【静态核查】`html_versions` 表 6 列**（`html_service.py:44` SQLite、`:148` PG）：`version_id, project_id, title, html, teaching_steps, position`。无审核字段、无创建时间、无作者、无所属 asset。

**【静态核查】`homework_submissions` 已有 `asset_version`**（`apps/api/app/courses/learning.py:52-55`）：建表 9 列，随后 `pragma table_info(homework_submissions)` + 条件 `alter table ... add column asset_id` / `asset_version`。`submit_homework(... asset_version: str = "")`（`:92`）、`_load`（`:68`）、`submission_payload`（`:213-222`）与 PG 版（`:132-134, :166, :174, :180, :190-193`）全部读写该列。**这一点与 `scope-freeze-and-rollout.md:136-142`「已知缺口 1：作业关联作品只记 assetId，不记作品版本」不一致，详见附录 C。**

### 2.2 写入入口全清单

#### 2.2.1 创建入口（W01–W06）：全部默认 `pending`

【静态核查】`catalog.create(...)` 签名（`catalog.py:207`）**没有 `review_state` 参数**，内部构造 `CreativeAsset(...)`（`catalog.py:208`）沿用 `review_state="pending"` 默认值。Grep 复核 `asset_catalog.create|catalog.create|assets.create|\.review\(|review_state\s*=` 全 `apps/api/app`，得到 6 处创建点：

| 编号 | 位置 | 触发场景 | 是否带 `version_id` |
|---|---|---|---|
| W01 | `apps/api/app/projects/asset_routes.py:120` | `POST /works`（学生手动建作品，`CreateAssetRequest`） | 否 |
| W02 | `apps/api/app/projects/asset_routes.py:149-157` | `POST /works/upload`（教师上传，`origin="teacher_upload"`） | 否 |
| W03 | `apps/api/app/projects/routes.py:128-141` | `POST /projects/{id}/html/generate`（**问题 B 根因**） | **是**（`:137`） |
| W04 | `apps/api/app/media/routes.py:303-319` | `worker_update` 报 SUCCEEDED 且无 assetId 时补建 | 否 |
| W05 | `apps/api/app/media/worker.py:114-131` | media worker 成功落库 | 否 |
| W06 | `apps/api/app/agents/student_routes.py:99-105` | Agent 对话产出文本/网页 | **否**（Grep 复核该文件 `version_id|versionId|HtmlProject|create_version` → **No matches found**，网页只落 `artifacts.save`，`:103`） |

> 【静态核查】Grep 复核 `approved` 全 `apps/api/app`：`asset` 写入路径上**没有任何一处**把 `review_state` 直接置为 `"approved"`；唯一另一处 `review_status="approved"` 在 `courses/routes.py:146`，属课程发布，与作品无关。

#### 2.2.2 审核写入入口（W07–W09）：三处语义不一致

| 编号 | 位置 | 语义 | 当前约束 | 不一致点 |
|---|---|---|---|---|
| **W07「上传时自动上架」** | 前端 `apps/web/app/admin/assets/page.tsx:115`（配合 `:147` 的勾选框「作为平台作品：导入后直接精选上架到学生作品墙」与 `:120` 文案） | 上传外部作品后，若 `publishExample && !targetStudentId`，前端**立即调用** `reviewWork(..., "approved", true)` | 走 W08 的单条 review 端点；后端 `POST /works/upload`（`asset_routes.py:122-176`）自身只 `create`（`pending`），**不置 approved** | 上架动作由**前端**发起，后端无「上传即发布」概念；两次 HTTP（上传 + 审核），中间失败会留下 `pending` 孤儿 |
| **W08 单条 review** | `POST /works/{asset_id}/review`（`asset_routes.py:216-225`）；请求体 `ReviewAssetRequest`（`:35-37`） | 单条审核 | `state` 匹配 `^(pending\|approved\|rejected)$`（`:36`），**允许把已审作品打回 `pending`**；`checked_work(manage=True)` → `catalog.review()` | 接受 `pending`，与批量不一致 |
| **W09 批量 review** | `POST /works/review/batch`（`asset_routes.py:410-427`）；请求体 `BatchReviewRequest`（`:55-58`） | 批量审核 | `state` 匹配 `^(approved\|rejected)$`（`:57`），**不接受 `pending`**；先全量 `checked_work(manage=True)`（`:412-416`），再逐条 `catalog.review()`（`:420`） | 不接受 `pending`；且前端 `apps/web/src/api-client.ts:269` 的 `reviewWork` 允许三值、`:272` 的 `batchReviewWorks` 只允许两值，前端契约同样分裂 |

【静态核查】三者最终都落到 `catalog.review()`（`catalog.py:272-277`）：

```
reviewed = replace(asset, review_state=state, featured=featured)   # :274
```

即**没有任何状态机约束**：`rejected → approved`、`approved → pending`、任意态 → 任意态都允许，也不校验「是否已提交」「版本是否已定稿」。Grep 复核 `apps/api/app/projects` 无状态机/迁移矩阵相关符号。

> 【设计推断】上游底账（`:108`）所称「上传时自动上架」，在本轮静态核查下**定位为 W07 的前端自动审核调用**，而非后端 `create` 时直接置 `approved`。若底账原意是「后端上传即 approved」，则与代码不符，需人工核实原意；本文按 W07 的实际链路处理。

### 2.3 读取点清单（本文核心）

**列全原则**：不仅列「按状态过滤」的点，也列「不按状态过滤但会显示状态」「不读 asset 但易被误列为读取点」的点，以及明确**不受影响**的排除项。每条给出「当前按什么过滤」与「改状态字段后哪个会受影响」。

#### A. 后端 HTTP 端点（`apps/api/app/projects/asset_routes.py` 为主）

| 编号 | 位置（文件:行） | 端点 / 函数 | 当前过滤条件 | 改状态字段后的影响 |
|---|---|---|---|---|
| R01 | `asset_routes.py:105-114` | `can_manage_work` / **`checked_work`**（被 ~14 个端点复用） | 管理者放行；否则 `review_state=="approved" and visibility=="organization"`（`:112`）；`get()` 内部先拦 `deleted_at`（`catalog.py:224`） | **总闸门**。必须改为复合判定（已提交 + 审核通过 + 版本有效 + 机构可见），否则草稿外泄 |
| R02 | `asset_routes.py:116-120` | `POST /works` | 无（写入） | 需决定默认创作态【待拍板 D3/D4】 |
| R03 | `asset_routes.py:122-176` | `POST /works/upload` | 无（写入） | 教师上传是否仍走「自动上架」【待拍板 D6】 |
| R04 | `asset_routes.py:178-180` | `GET /works/mine` → `list_for_owner` | `catalog.py:228-229`：owner + org + `not deleted_at`，**完全不看 `review_state`** | 学生自己的草稿/已提交/已驳回都会出现；需加创作态标签与筛选，**不可在此拦草稿** |
| R05 | `asset_routes.py:182-191` | `GET /works/review` → `list_for_review` | `catalog.py:231-249`：org + `not deleted_at` + 可选 `review_state`/`featured`/`origin`/`search`；端点再叠 `can_manage_work`（`:191`） | **问题 A 的直接落点**：必须加 `work_state == "submitted"`（或等价）硬过滤，且去掉「同一项目多副本」 |
| R06 | `asset_routes.py:193-204` | `GET /works/showcase` → `list_showcase` | `catalog.py:251-258`：`not deleted_at` **且 `review_state == "approved"`**（`:253` 硬编码）+ kind + origin；端点再按 `visibility=="organization" or owner`（`:201`）；`popular` 排序用 `favorite_count`/`like_count`（`:203`） | 若 `approved` 语义改为版本级，展示墙必须按「已发布版本」取内容；旧版本不得混入 |
| R07 | `asset_routes.py:209-214` | `GET /works/trash` → `list_deleted` | `catalog.py:260-264`：`deleted_at` 非空 | 不受影响（但回收站列表可能需显示创作态） |
| R08 | `asset_routes.py:216-225` | `POST /works/{id}/review` | `checked_work(manage=True)` → `catalog.review()` | 写入入口 W08，须改走统一状态机 |
| R09 | `asset_routes.py:227-256` | `PUT /works/{id}/metadata` | `checked_work(manage=True)`；`catalog.update_metadata`（`catalog.py:279-294`）**不改 `review_state`** | 需加「草稿可编辑 / 已提交锁定内容」约束，否则提交后仍可改标题与封面绕过审核 |
| R10 | `asset_routes.py:258-292` | `POST /works/{id}/media/{slot}` | `checked_work(manage=True)`（`:263`）；末调 `update_metadata` 写 cover/preview（`:289`） | 同 R09；且媒体替换会改展示内容而不触发复审 |
| R11 | `asset_routes.py:294-309` | `GET /works/{id}/media/{slot}` | `checked_work`（`:297`）+ 学生额外判定 `review_state != "approved" or visibility == "private"` → 403（`:298`） | 受 `approved` 判定影响，须同步 |
| R12 | `asset_routes.py:311-327` | `DELETE /works/{id}`（软删） | 无状态过滤；`catalog.soft_delete` + `shares.revoke_all_for_asset`（`:324`） | 需定「草稿 / 已提交 / 已发布」各自能否删除【待拍板】 |
| R13 | `asset_routes.py:329-338` | `POST /works/{id}/restore` | `catalog.restore()`（`catalog.py:309-317`） | 恢复到哪个创作态【待拍板】 |
| R14 | `asset_routes.py:340-365` | `DELETE /works/{id}/purge` | `get(include_deleted=True)`；级联 artifacts / media / deployments / interactions / shares | 级联清单需覆盖新增的版本级数据 |
| R15 | `asset_routes.py:367-392` | `GET /works/{id}/download` | `checked_work`（`:370`）+ 学生 `approved` 判定（`:373`）；无 artifact 时走 `reviewed_version(asset, project)`（`:384`、`:536-551`）取 HTML | **版本审核核心**：按 `asset.version_id` 精确匹配（`:543-547`），空则按 `title` 倒序兜底（`:548-551`）；必须指向「被审核通过的那一版」 |
| R16 | `asset_routes.py:394-408` | `GET /works/{id}/shares` | `catalog.get` + `can_manage_work`（`:401`） | 草稿不应能列出/新建分享链接 |
| R17 | `asset_routes.py:410-427` | `POST /works/review/batch` | 见 W09 | 写入入口，须改走统一状态机 |
| R18 | `asset_routes.py:429-464` | `like` / `favorite` / `GET|POST comments` | 全部走 `checked_work`（`:432`、`:441`、`:450`、`:458`） | 草稿 / 未提交作品不应能被点赞、收藏、评论；互动数据会污染 `popular` 排序（R06） |
| R19 | `asset_routes.py:466-521` | deployments 4 端点（prepare / list / get / publish） | 全部 `checked_work(manage=True)`；`publish_deployment` 末调 `update_metadata` 改 `preview_url`（`:518`） | 草稿能否部署发布；发布后改 `preview_url` 是否触发复审 |
| R20 | `asset_routes.py:523-531` | `GET /works/{id}` | `checked_work`（`:526`）+ 学生 `approved` 判定（`:529`） | 详情页可见性闸门，须同步复合判定 |
| R21 | `asset_routes.py:554-566` | `asset_payload()` | 输出 `reviewState` / `featured` / `visibility` / `isExample` / `versionId` / `deleted*` / `origin*`（无创作态字段） | 需新增 `workState` / `reviewedVersionId` / 版本列表等；**前端 `CreativeWork` 契约同步**（见 R43） |
| R22 | `asset_routes.py:569-571` / `:574-581` | `trash_payload` / `showcase_payload` | 基于 `asset_payload` 叠加互动计数 | 随 R21 联动 |
| R23 | `asset_routes.py:536-551` | `reviewed_version()` | `asset.version_id` 精确匹配（`:543-547`），否则按 `title` 倒序兜底（`:548-551`），找不到 404 | **存量「没有版本可对」的唯一兜底范式**，第五章沿用 |

#### B. 后端其它模块的读取点

| 编号 | 位置 | 函数 / 端点 | 当前过滤条件 | 改状态字段后的影响 |
|---|---|---|---|---|
| R24 | `apps/api/app/sharing/routes.py:26-28` | **`share_is_publishable()`** | `review_state == "approved" and visibility == "organization"` | **分享发布总闸门**，必须同步复合判定；Grep 复核 `approved` 确认 `:28`、`:47` 两处 |
| R25 | `sharing/routes.py:37-56` | `POST /shares` | owner/角色校验 + `review_state != "approved"` → 409（`:47-48`）+ `visibility != "organization"` → 422（`:51-52`） | 需加创作态校验（草稿/未通过不得生成链接）；**这是「怎么证明没绕过」的关键反向验证点** |
| R26 | `sharing/routes.py:58-77` | `POST /shares/{token}/revoke` | 无状态过滤，按 token + org + owner | 不受影响（但 `:70` 用 `link.project_id` 当 asset_id，字段命名混淆，见 9.1） |
| R27 | `sharing/routes.py:79-103` | `GET /shares/public/{token}` | `links.is_accessible` + **`share_is_publishable(asset)` 每次访问二次校验**（`:89`）；网页作品从 artifact 读 `content`（`:96-102`） | 状态改造后仍须逐次校验；分享出去的是「哪个版本」须明确（4.6） |
| R28 | `sharing/routes.py:105-125` | `GET /shares/public/{token}/media/{slot}` | `share_is_publishable` **两次**（`:113`、`:118`），失败 404 | 同上 |
| R29 | `apps/api/app/media/files.py:57-78` | `GeneratedFileAccess.authorized_file()` | 非作者/非管理员时：`asset.review_state == "approved" and visibility == "organization"` 且路径 == `preview_url`（`:76`），否则 403 | **最易漏的读取点**：生成媒体文件的直链 `/generated-assets/{path}`（`:90-100`）绕过 `/works/*` 全部端点；改状态判定必须同步此处 |
| R30 | `media/routes.py:290-335` | `worker_update`（SUCCEEDED 分支） | `asset_catalog.create(...)`（`:305`） | 写入 W04；媒体产物无版本实体 |
| R31 | `media/worker.py:110-135` | worker 成功落库 | `self._assets.create(...)`（`:117`） | 写入 W05 |
| R32 | `apps/api/app/agents/student_routes.py:99-105` | Agent 产出 | `assets.create(...)`（`:101`），无 `version_id`（Grep 阴性复核） | 写入 W06；**该类网页作品根本没有 `HtmlVersion` 记录**，版本审核不能只覆盖 `HtmlWorkspaceService` 路径 |
| R33 | `apps/api/app/projects/routes.py:45-51` | `GET /projects/html` | `html_service.list_for_owner` + `current_version(project)`（`:49`） | 项目列表标题取「当前版本」；版本审核后需区分 current / 已审核版本 |
| R34 | `projects/routes.py:53-62` | `GET /projects/{id}/html` | `current_version(project)`（`:56`）+ 全量 `versions`（`:61`） | 版本列表需带审核状态；已下架旧版本是否仍可读【待拍板 D2】 |
| R35 | `projects/routes.py:64-80` | `versions/{version_id}/restore` / `get_html_version` | 按 `version_id` 在 `project.versions` 查找（`:77`） | `html_service.restore`（`html_service.py:125-135`）会改 `current_version_id`；恢复旧版本是否触发重新审核 |
| R36 | `projects/routes.py:82-88` | `html/download` / `download.zip` | `download_html` / `download_zip` → `current_version`（`versioning.py:44-60`） | 学生下载当前版本；版本审核后须区分「工作副本」与「已提交版本」 |
| R37 | `projects/routes.py:90-154` | `POST /{id}/html/generate` | `generation_charge`（`:99`）→ `html_service.generate` → `asset_catalog.create(version_id=...)`（`:128-141`） | **问题 B 根因**；且积分在生成时已扣（见 9.1 账本风险） |
| R38 | `apps/api/app/courses/learning_routes.py:60-72` | `checked_asset()` | `creative_assets.get` + owner 校验（`:67-71`） | 作业关联：草稿能否被挂到作业【待拍板】 |
| R39 | `learning_routes.py:74-89` | `live_asset_version` / `version_at_submission` | 仅 `kind=="webpage"` 时取 `current_version(html_service.get(...)).version_id`（`:80-85`），其余返回 `None` | 作业快照取「当前版本」；若引入「已审核版本」，快照语义会变（4.6） |
| R40 | `learning_routes.py:91-113` | `current_versions_for()` | 仅对有 `submission.asset_version` 的行解析当前版本，映射到 `assetOutdated` | 旧版本下架 / `current_version_id` 变化会影响 outdated 判定 |
| R41 | `learning_routes.py:132-140` | `POST /courses/{id}/submissions` | `version_at_submission(asset)` 写入 `asset_version`（`:139`） | 提交时快照，见 4.6 |
| R42 | `apps/api/app/courses/learning.py:213-222` | `submission_payload()` | `assetOutdated = bool(asset_version) and current_asset_version is not None and current != snapshot`（`:221`）；输出 `assetVersion` / `assetOutdated`（`:222`） | 输出契约；PG 版 `learning.py:166/174/180/198` 同构 |

#### C. Catalog 内部方法（被上面端点共用，单列以便逐一核对）

| 编号 | 位置 | 方法 | 当前过滤 | 影响 |
|---|---|---|---|---|
| R43 | `projects/catalog.py:213-226` | `get()` | `asset_id` + org + `deleted_at` 拦截（`:224`） | **所有下游总闸门**；注意若在此拦「草稿」，作者自己也会看不到草稿，故创作态过滤不能放这里 |
| R44 | `catalog.py:228-229` | `list_for_owner()` | owner + org + `not deleted_at` | 见 R04 |
| R45 | `catalog.py:231-249` | `list_for_review()` | org + `not deleted_at` + 可选 `review_state`/`featured`/`origin`/`search` | 见 R05，须加创作态硬过滤与按项目去重 |
| R46 | `catalog.py:251-258` | `list_showcase()` | `not deleted_at` + **`review_state == "approved"`**（`:253`） | 见 R06 |
| R47 | `catalog.py:260-264` / `:266-270` | `list_deleted()` / `list_expired()` | `deleted_at` | `list_expired` **代码侧全仓 Grep（覆盖所有 `apps/api/app/` 子目录）命中 3 处，均为定义/覆写（`catalog.py:266`、`:429`、`:431`），零调用点**（本文自身提及不计；收尾已按全仓范围重新复核）；改状态字段时仍须检查，但当前是死方法 |
| R48 | `catalog.py:272-277` | `review()` | 无状态机，`replace(review_state=state, featured=featured)` | 写入，须重构为唯一 transition 入口 |
| R49 | `catalog.py:279-294` | `update_metadata()` | 不触碰 `review_state` | 见 R09 |
| R50 | `catalog.py:296-317` / `:319-325` | `soft_delete` / `restore` / `delete` | `deleted_at` | 见 R12–R14 |
| R51 | `catalog.py:167-182` / `:184-205` | `_load_storage` / `_persist` | 按位置构造 / 全列 upsert | 加列必改（5.6） |
| R52 | `catalog.py:376-393` / `:395-407` | PG `_refresh` / `_row_to_asset` / `_persist` | 25 列位置映射（`:384` 注释） | 加列必改 + 列对齐守卫测试（R56） |

#### D. 前端读取点

| 编号 | 位置 | 页面 / 调用 | 当前行为 | 需要的变更 |
|---|---|---|---|---|
| R53 | `apps/web/app/components/student-showcase.tsx:30` | 首页展示墙 | `listShowcaseWorks(..., 8, "popular")` 固定 8 条（`scope-freeze-and-rollout.md:62` 确认首页固定 popular） | 按「已发布版本」展示；不受状态改造直接影响但须回归 |
| R54 | `apps/web/app/showcase/page.tsx:106` | 作品广场 | `listShowcaseWorks(token, undefined, 100, sort)`；`workOriginLabel`（`:46-53`）按 origin/featured/isExample | 同上；来源标签逻辑不动 |
| R55 | `apps/web/app/teacher/review/page.tsx:16,24-35,41,44` | 教师审核 | `listReviewWorks(token, {})` 拉**全状态**（`:16`）；3 个按钮全走 `batchReviewWorks`（`:28`）；状态列按 `reviewState` 三值渲染（`:44`） | 加「只看已提交」筛选、单条审核控件、版本列、旧版本折叠 |
| R56 | `apps/web/app/teacher/page.tsx:23` | 教师首页待办 | `listReviewWorks({ reviewState: "pending" })` 计数 | `pending` 拆分后须改为「已提交且待审」 |
| R57 | `apps/web/app/admin/page.tsx:24,28,92` | 后台首页 | `listReviewWorks(token)`；`pendingWorks` 按 `reviewState==="pending"` 计数（`:28`）；三态文案（`:92`） | 统计与文案需按新维度重写 |
| R58 | `apps/web/app/admin/assets/page.tsx:42,50,115,147,149` | 添加作品 / 作品库 / 回收站 | `listTrashedWorks`（`:42`）、`listReviewWorks`（`:50`）、**W07 自动上架**（`:115`）、勾选框（`:147`）、发布状态列 `reviewState` 三值（`:149`） | 自动上架入口须与统一状态机对齐【待拍板 D6】 |
| R59 | `apps/web/app/admin/showcase/page.tsx:21,43,52` | 作品管理 | `listReviewWorks`（`:21`）；`reviewWork`（`:43`）、`batchReviewWorks`（`:52`） | 单条/批量入口须走统一状态机 |
| R60 | `apps/web/app/assets/page.tsx:30,36` | 我的素材 | `listMyWorks` 全部，按 `kind` 过滤（`:22`、`:36`） | 加创作态标签 + 「提交审核」按钮 |
| R61 | `apps/web/app/projects/page.tsx:8` | 我的作品 | `listMyWorks`；统计条「审核通过」= `reviewState==="approved"`、「审核中」= `!== "approved"`（**把 rejected 也算进审核中**） | 统计口径必须按三态重写；加草稿/已提交分区 |
| R62 | `apps/web/app/courses/page.tsx:42,84` | 我的课程 / 作业提交 | `listMyWorks` → `myWorks`（`:42`）；`submitHomework(..., assetDrafts[courseId])`（`:84`），下拉**不按状态过滤** | 草稿能否交作业【待拍板】；下拉应过滤 |
| R63 | `apps/web/app/works/[id]/page.tsx:80,85,127` | 作品详情 | `listWorkShares`（`:80`）、`getWork`（`:85`）、分享/审核控件 | 加创作态展示、版本选择、提交/撤回提交按钮 |
| R64 | `apps/web/app/share/[token]/page.tsx:30,33` | 公开分享页 | `getPublicShare`（`:30`）；文案硬编码「已审核通过 · 学生作品」（`:33`） | 文案与状态同步；分享指向版本须明确 |
| R65 | `apps/web/app/teacher/courses/[id]/page.tsx:319` | 作业批改 | `submission.assetId` → `/works/{assetId}` 链接（指向**当前** asset）；`submission.assetOutdated` → 仅文字提示「该作品提交后已更新，当前看到的是最新版本」 | 需支持「查看提交时版本」，否则批改仍看错成品（4.6） |
| R66 | `apps/web/app/workspace/[kind]/page.tsx`、`apps/web/app/components/creative-workspace.tsx:175` | 创作工作台 | `createWork`（`:175`） | 需加「保存草稿 / 提交审核」动作（W01 路径） |
| R67 | `apps/web/app/workspace/html/page.tsx`、`projects/routes.py:90` | 网页工作台 | 每次 generate 触发 W03 | 需改成「生成只产生版本，不重复造 asset」 |
| R68 | `apps/web/src/api-client.ts:248,254,267-272,502` | 契约层 | `CreativeWork`（`:248`）有 `reviewState/visibility/featured/isExample/origin/originRef/deleted*`，**无 `versionId`/`workState`**；`reviewWork`（`:269`）允许三值、`batchReviewWorks`（`:272`）只允许两值；`HomeworkSubmission`（`:502`）有 `assetVersion`/`assetOutdated` | Grep 复核 `versionId|version_id|version` 于该文件：只命中 `HtmlGeneration.currentVersion.versionId`（`:18`）与课程版本（`:487-491`），**`CreativeWork` 确无版本字段**。后端 `asset_payload` 已有 `versionId`（`asset_routes.py:562`），前后端契约不同步，须补齐 |

#### E. 明确排除项（列出来是为了证明「已核查，不受影响」）

| 编号 | 位置 | 说明 |
|---|---|---|
| X01 | `apps/web/app/works/examples/[id]/page.tsx:5,12` | 数据是 `src/showcase-projects.ts` 的静态灵感卡（`showcaseProjectById`），**不读 asset catalog**，页面自称「非真实学生作品」（`:26`）。状态改造不影响 |
| X02 | `apps/api/app/courses/routes.py:146` | `review_status="approved"` 属**课程**发布状态，与作品 `review_state` 无关（Grep 复核 `approved` 时确认） |
| X03 | `apps/api/app/media/routes.py:173`、`provisioning_routes.py:118` | `list_for_owner` 是 `MediaJobLedger` / media 侧的方法，与 `CreativeAssetCatalog.list_for_owner`（`catalog.py:228`）同名但不同对象 |
| X04 | `apps/api/app/inspiration/*` 的 `approved_organization_ids` | 灵感库审批范围，与作品审核无关 |
| X05 | `apps/api/app/main.py:181,196` | `approved_mcp_servers` 为 MCP 白名单；Grep 复核 `main.py` 无 asset 状态写入或启动清扫逻辑 |
| X06 | `apps/api/app/agents/runtime.py:72-73` | `approved_servers` 同上 |

**读取点合计：R01–R68 共 68 处**（其中明确排除项 X01–X06 共 6 处另计），写入入口 W01–W09 共 9 处。

### 2.4 现状数据流（Mermaid）

```mermaid
flowchart LR
  subgraph 创建["6 处创建入口 W01–W06 · 全部 review_state=pending"]
    A1["POST /works<br/>asset_routes.py:120"]
    A2["POST /works/upload<br/>asset_routes.py:149"]
    A3["html/generate<br/>routes.py:128"]
    A4["media/routes.py:305"]
    A5["media/worker.py:117"]
    A6["agents/student_routes.py:101"]
  end
  A3 --> V["create_version<br/>versioning.py:26<br/>version_id = project-v{len+1}"]
  V --> HV[("html_versions 6 列<br/>html_service.py:44")]
  A1 --> C[("creative_assets 25 列<br/>review_state=pending")]
  A2 --> C
  A3 --> C
  A4 --> C
  A5 --> C
  A6 --> C
  C --> Q["GET /works/review<br/>list_for_review 无创作态过滤<br/>catalog.py:231"]
  Q --> T["教师审核页<br/>teacher/review/page.tsx:16"]
  C --> G["checked_work 闸门<br/>asset_routes.py:112<br/>approved + organization"]
  C --> S["share_is_publishable<br/>sharing/routes.py:28"]
  C --> M["generated-files 直链<br/>media/files.py:76"]
  C --> D["download → reviewed_version<br/>asset_routes.py:536"]
  C --> H["homework asset_version<br/>learning_routes.py:83"]
```

### 2.5 现状的两个「语义坑」（改造前必须知道）

1. **`visibility` 与 `review_state` 已经是两个正交维度，但仍混在 `checked_work` 一个布尔表达式里**（`asset_routes.py:112`）。再塞第三个维度（创作态）进同一表达式会变成三值组合爆炸，这是 3.1 主张「拆成两层判定」的直接理由。
2. **`asset.version_id` 目前只用于下载兜底**（`asset_routes.py:536-551`），`list_showcase` / `list_for_review` / `share_is_publishable` 都**不读它**。也就是说「审核通过的是哪个版本」目前根本没有记录，`asset_payload` 输出 `versionId`（`:562`）只是「创建时的版本」，不是「审核通过的版本」。这是版本审核必须新增字段的原因。

---

## 三、状态机设计

### 3.1 为什么把「创作态」与「审核态」拆成两个正交维度

【设计推断】推荐新增 `work_state`（创作态）而与既有 `review_state`（审核态）**正交**，不把状态扩成 `draft/pending/approved/rejected` 四值单字段。理由：

| 理由 | 证据 |
|---|---|
| 避免改动 12 处 `approved` 硬判定 | Grep 复核 `approved` 在 `apps/api/app` 命中 `asset_routes.py:112/298/373/529`、`catalog.py:253`、`sharing/routes.py:28/47`、`media/files.py:76` 等；若把 `approved` 换成枚举第四值，这些点全部要改语义，且 `share_is_publishable` 的 409/422 契约会变 |
| 两个问题归属不同角色 | 创作态由**学生**驱动（保存/提交/撤回），审核态由**教师/管理员**驱动（通过/驳回）；单字段无法表达「已提交但被驳回后学生又改了」这种循环 |
| 保留 `pending` 的现有语义 | `list_for_review`（`catalog.py:240`）、教师首页待办（`teacher/page.tsx:23`）、后台统计（`admin/page.tsx:28`）都依赖 `pending`；正交后 `pending` 仍表示「等老师审」，只是增加前置条件「已提交」 |
| 已有同构先例 | `courses/catalog.py:120` 的课程 `review_status default 'draft'` 与 `published` 是两个字段；`catalog.py:78-82` 的 `origin` 与 `is_example` 也是刻意拆开的两个维度，注释明确写了理由 |
| 便于「已发布后继续改」 | 正交后可以表达「审核态=approved（当前已发布版本），同时创作态=有未提交的新草稿」，正是问题 B 需要的形态 |

**推荐字段**（新增，均置于 `CreativeAsset` 尾部，见 5.2）：

| 字段 | 类型/默认 | 取值 | 含义 |
|---|---|---|---|
| `work_state` | `str = "draft"`【待拍板 D3】 | `draft` / `submitted` | 学生是否把这件作品交给老师 |
| `submitted_at` | `str = ""` | ISO-8601 UTC 或空 | 提交时刻，用于排序与审计 |
| `submitted_by` | `str = ""` | user_id | 谁提交的（教师代交场景） |
| `reviewed_version_id` | `str = ""` | `HtmlVersion.version_id` 或空 | **审核通过的那个版本**；与 `version_id`（创建时版本）分离 |
| `review_note` | `str = ""` | | 审核意见（可选，【待拍板】是否本次做） |

> 【待拍板 D1】字段命名（`work_state` / `authoring_state` / `stage`）与是否保留 `review_state` 原名，见第十章。

### 3.2 状态组合与含义

| `work_state` | `review_state` | 含义 | 谁可见 |
|---|---|---|---|
| `draft` | `pending` | 学生还在改，未交 | 仅作者 + 可管理该学生的教师/管理员（`can_manage_work`） |
| `draft` | `approved` / `rejected` | **非法组合**（迁移期存量可能临时出现，见 5.3） | — |
| `submitted` | `pending` | 已交，等老师审（**审核队列唯一入口**） | 作者 + 教师/管理员 |
| `submitted` | `approved` | 已通过，可展示/分享 | 满足 `visibility=="organization"` 时全体可见 |
| `submitted` | `rejected` | 被退回 | 作者 + 教师/管理员；可再编辑后重新提交 |

【设计推断】`deleted_at` 是**第三个独立维度**（回收站），优先级最高：`get()`（R43）已一处拦截，任何状态组合下软删都不可见，`catalog.py:213-226` 的注释明确这是设计意图，本次不动。

### 3.3 合法迁移 / 非法迁移 / 权限

| # | 迁移 | 触发动作 | 权限 | 前置条件 |
|---|---|---|---|---|
| M1 | （无）→ `draft` | 6 处创建入口 W01–W06 | 学生本人 / 教师代传 / 系统 worker | 无 |
| M2 | `draft → submitted` | 学生点「提交审核」 | 作者本人，或可管理该学生的教师（代交） | 作品未软删；至少有 1 个可提交版本（媒体类按 5.5 兜底） |
| M3 | `submitted → draft` | 学生「撤回提交」 | 作者本人 | **仅当 `review_state == "pending"`**；已开始审核/已出结果不允许撤回 |
| M4 | `submitted/pending → submitted/approved` | 教师通过 | `teacher` / `organization_admin` / `platform_admin`，且 `can_manage_work`（`asset_routes.py:105-106`） | 必须已提交；必须指定了被审核版本 |
| M5 | `submitted/pending → submitted/rejected` | 教师驳回 | 同 M4 | 同上；建议必填 `review_note` |
| M6 | `submitted/rejected → draft` | 学生按意见修改 | 作者本人 | 修改即回到草稿，需**重新提交**（M2）才再次入队；避免「驳回后偷偷改完自动回到队列」 |
| M7 | `submitted/approved → draft` | 学生基于已发布版本继续迭代 | 作者本人 | **只新建草稿版本，不改已发布版本**（见 4.5）；已发布内容保持不变 |

**非法迁移（必须 409/422 拒绝）**：

| # | 非法迁移 | 为什么必须拒绝 |
|---|---|---|
| N1 | `draft → approved/rejected` | 老师不该审没交的东西；这是问题 A 的根治点 |
| N2 | `submitted/approved → pending`（W08 当前允许，`ReviewAssetRequest:36`） | 会把已展示作品无声打回队列，展示墙/分享链接同时失效 |
| N3 | `rejected → approved`（绕过重新提交与复审） | `catalog.review`（`catalog.py:274`）当前允许；必须经 M6→M2 重新入队 |
| N4 | 任意态直接写 `review_state` 绕过 `catalog.review` | 见 3.5 绕过场景 |
| N5 | 非作者提交别人的作品 | 复用 `checked_asset`（`learning_routes.py:60-72`）的同款 owner 校验思路 |
| N6 | 已软删作品发生任何迁移 | `get()` 已拦（R43）；状态机须显式复查 |

### 3.4 三个写入入口如何统一

【设计推断】推荐**唯一 transition 服务**（例如 `AssetStateMachine`，置于 `projects/` 内，作为 `CreativeAssetCatalog` 的上层而非替换它），所有路径必须经它：

```
W01–W06 创建  → transition.create(...)        统一写 work_state="draft"
W07 上传上架  → transition.submit(...) + transition.approve(...)  （两步，且需 D6 拍板）
W08 单条审核  → transition.approve/reject(...)
W09 批量审核  → transition.approve/reject(...) 逐条复用同一函数
学生提交/撤回 → transition.submit / withdraw(...)
```

配套硬约束：

1. `catalog.review()`（`catalog.py:272-277`）**收窄为只由 transition 调用**，并在其内做迁移合法性校验；或改为私有方法，禁止路由层直接调用（Grep 复核目前只有 `asset_routes.py:220`、`:420` 两处调用）。
2. `ReviewAssetRequest.state`（`asset_routes.py:36`）与 `BatchReviewRequest.state`（`:57`）**统一为 `approved|rejected` 两值**，删掉单条入口的 `pending` 能力（对应 N2）；前端 `api-client.ts:269` 同步。
3. 批量端点 `batch_review`（`:410-427`）保留「先全量校验、再逐条执行」的两段式，但第二段必须调同一个 transition 函数，避免复制出第二套规则。
4. W07 的「上传后前端自动审核」改为**后端单端点的显式参数**（如 `POST /works/upload` 带 `publishAsExample`），由服务端在一次事务内完成 create→submit→approve；避免「上传成功但审核请求失败」留下 `pending` 孤儿（`admin/assets/page.tsx:113-118` 的 for 循环目前无补偿）。
5. 所有 transition 写审计（现有 `work.reviewed` / `work.uploaded` 等审计在 `asset_routes.py:224`、`:160`），新增 `work.submitted` / `work.withdrawn` / `work.version_approved` 动作。

### 3.5 「不先统一就会改出绕过路径」的具体场景

| 场景 | 具体绕过链 | 证据 |
|---|---|---|
| **B1 上传绕过** | 只给 `catalog.review` 加「必须已提交」校验 → W07 上传后前端仍调 `reviewWork("approved", true)`；后端如果同时把「教师上传」视为「天然已提交」白名单放行，则**任何上传文件不经学生确认就 approved + featured 进展示墙** | `admin/assets/page.tsx:115,147,120`；`asset_routes.py:149-157` |
| **B2 单条打回 pending 绕过** | 只改批量入口的枚举 → W08 单条入口仍允许 `state="pending"`（`asset_routes.py:36`），老师或旧前端可把 `approved` 作品打回 `pending`；若新逻辑把 `pending` 解释为「草稿」，则已发布作品瞬间从展示墙消失但分享链接还在 | `asset_routes.py:36` vs `:57`；`catalog.py:274` 无约束 |
| **B3 改元数据绕过复审** | 只约束 `review_state` 写入 → `PUT /works/{id}/metadata`（`:227-256`）与 `upload_showcase_media`（`:258-292`）、`publish_deployment`（`:505-521`）都能改 `title/cover_url/preview_url/previewUrl` 而**不触发复审**，审核通过的封面/预览被换成未审内容 | `catalog.py:279-294` 不触碰 `review_state`；`asset_routes.py:289`、`:518` |
| **B4 直链绕过** | 只在 `/works/*` 端点加「已提交」过滤 → 生成媒体直链 `GET /generated-assets/{path}` 走 `media/files.py:57-78`，其 `approved` 判定独立于 `checked_work`；漏改就是草稿图片对外可读 | `media/files.py:76`、`:90-100` |
| **B5 分享链接绕过** | 只在列表页过滤 → 已生成的分享 token 仍可访问 `GET /shares/public/{token}`（`sharing/routes.py:79-103`），其唯一闸门是 `share_is_publishable`（`:28`）；若只改了 `list_showcase` 没改它，草稿链接继续有效 | `sharing/routes.py:28,89,113,118` |
| **B6 版本绕过** | 只按 asset 状态审核 → 学生 `html/generate` 再造一个新 asset（W03），新 asset 是 `draft`，但旧 asset 仍 `approved` 且 `version_id` 指向旧版；展示墙/下载/分享各取一份，出现「同一作品两个已发布版本」 | `projects/routes.py:128-141`；`asset_routes.py:536-551` |

> 【设计推断】这 6 条是第七章「怎么证明没绕过」反向验证的最小用例集，每条都要有对应红色负向测试。

### 3.6 读取点改造总表（复合判定）

【设计推断】把散落的 `approved` 判定收敛为两个可复用谓词，避免 12 处各写一遍：

| 谓词 | 判定 | 用在哪 |
|---|---|---|
| `is_published(asset)` | `not deleted_at` **且** `work_state == "submitted"` **且** `review_state == "approved"` **且** `visibility == "organization"` **且** 有有效 `reviewed_version_id`（或按 5.5 兜底） | `checked_work`（R01）、`list_showcase`（R06/R46）、`share_is_publishable`（R24）、`authorized_file`（R29）、媒体读取（R11）、详情（R20）、下载（R15）的学生分支 |
| `is_in_review_queue(asset)` | `not deleted_at` **且** `work_state == "submitted"` **且** `review_state == "pending"` **且** 是该项目当前待审版本 | `list_for_review`（R05/R45）、教师首页待办（R56）、后台统计（R57） |

`list_for_owner`（R04/R44）**只用 `not deleted_at`**，返回全部创作态供学生自己管理；`get()`（R43）**只拦软删**，不拦创作态。这两条是刻意保留，防止作者自己看不到草稿。

---

## 四、版本审核设计

### 4.1 现状关键事实（改造前必须钉死）

| 事实 | 证据 |
|---|---|
| `HtmlVersion` 只有 4 个字段，无审核字段 / 时间戳 / 作者 / 所属 asset | `versioning.py:10-15`；Grep 阴性复核 |
| `html_versions` 表 6 列，SQLite/PG 各一份 | `html_service.py:44`、`:148` |
| `version_id = f"{project.project_id}-v{len(project.versions)+1}"`，**由列表长度决定** | `versioning.py:28` |
| `_persist` **全删全插**：先 `delete from html_versions where project_id=?`，再按 `enumerate(project.versions)` 重插，`position` 就是下标 | `html_service.py:63-64`（SQLite）、`:170-172`（PG） |
| `insert into html_versions values (?,?,?,?,?,?)` 用**隐式列顺序、不写列名** | `html_service.py:64`、`:172` |
| `_load_storage` / `_refresh` 用 `HtmlVersion(row0,row1,row2,json.loads(row3))` 按位置构造，`select *` 或显式 6 列 | `html_service.py:49,56`、`:158,165` |
| `generate` 每次 append 一个新版本并更新 `current_version_id` | `html_service.py:103-110`、`versioning.py:33-34` |
| `projects/routes.py:128-141` 每次生成**同时**新建 asset | 见 2.2 W03 |
| Agent 路径的网页作品**没有 `HtmlVersion` 实体**（只落 artifact 文件） | `agents/student_routes.py:101-103`；Grep 阴性复核 |

### 4.2 审核挂在「版本」还是「asset」

【设计推断】推荐：**审核对象是版本，asset 是展示/归属的壳**。

- `HtmlVersion` 增加 `review_state` / `submitted_at` / `reviewed_at` / `reviewed_by` / `position`（已有）/ `created_at`；
- `CreativeAsset.reviewed_version_id` 记录「**当前生效的已审核版本**」；
- `CreativeAsset.version_id`（创建时版本，`:72`）保留原义不改，避免破坏 `reviewed_version()`（`asset_routes.py:536-551`）的下载兜底。

理由：

1. 问题 B 的本质是「一个作品有多个内容版本，队列里堆的是 asset 副本」。把审核挂到版本上，`list_for_review` 按「每个 project 只取一个待审版本」聚合，副本自然消失。
2. `html_versions` 已有 `version_id` 主键且 `reviewed_version()` 已按它精确取内容（`asset_routes.py:543-547`），链路现成。
3. `courses/catalog.py:128-138` 的 `course_versions` 已有成熟范式：`version_id` uuid 主键 + `version_number` + `content_hash` + `created_at` + `created_by`，发布时冻结快照、学生读冻结版本（`:363-378`）。可直接对齐，不引入新概念。
4. 但**不能只做版本级**：`creative_assets` 是分享、作业、互动、回收站、部署、媒体的外键锚点（见第二章 68 处读取点），asset 层仍须保留 `review_state` 作为「当前是否已发布」的冗余投影，否则 12 处 `approved` 判定全要改成联表查版本，改动面失控。

> 【设计推断】因此是「双写、以版本为准」：版本表是真相源，asset 的 `review_state`/`reviewed_version_id` 是投影，由 transition 在事务内同步。**必须在验收里证明「两处不一致时以版本为准」不会导致外泄**（见 7.4）。

### 4.3 `HtmlVersion` 新增字段清单

| 字段 | 类型（SQLite / PG） | 默认 | 用途 |
|---|---|---|---|
| `review_state` | `text not null default 'draft'` / 同 | `draft` | 版本级审核态：`draft / pending / approved / rejected` |
| `created_at` | `text not null default ''` / `text` | `''` | 版本生成时刻；存量留空（照 `usage/service.py:210-213` 的教训：清扫逻辑不得依赖它判任何事） |
| `created_by` | `text not null default ''` | `''` | 生成者 |
| `submitted_at` | `text not null default ''` | `''` | 提交时刻 |
| `reviewed_at` / `reviewed_by` / `review_note` | `text not null default ''` | `''` | 审核留痕 |
| `content_hash` | `text not null default ''` | `''` | 可选；照 `courses/catalog.py:133,290` 做内容去重（同内容重复生成复用同一版本）【待拍板】 |
| `version_number` | `integer not null default 0` | `0` | 稳定序号，**不再用 `len(versions)+1` 当主键**（4.4） |

`html_projects` / `runtime_html_projects` 建议加 `active_version_id`（当前生效的已审核版本），与 `current_version_id`（学生工作副本）区分；**是否本次做需拍板**（D2）。

### 4.4 `_persist` 全删全插怎么改才不炸主键

【设计推断】这是本次最容易被低估的技术点，分四步：

**Step 1：主键与内容解耦。** `versioning.py:28` 的 `f"{project_id}-v{len(project.versions)+1}"` 必须换成**不依赖列表长度的稳定 id**（推荐 `f"{project_id}-v{uuid.uuid4().hex[:12]}"`，与 `courses/catalog.py:290` 的 `cv-{uuid}`、`catalog.py:208` 的 `asset-{uuid}` 一致）。原因：全删全插 + 按 `position` 重排下，一旦将来支持「旧版本下架/删除/裁剪」，`len(versions)` 变小后新生成的 `version_id` 会与残留行**撞主键**，`insert` 直接失败或静默覆盖。

**Step 2：`insert` 改显式列名。** `html_service.py:64` 与 `:172` 的 `insert into html_versions values (?,?,?,?,?,?)` 是**位置参数、不写列名**；加任何一列都会立刻因列数不匹配报错。必须改成
`insert into html_versions (version_id, project_id, title, html, teaching_steps, position, review_state, created_at, ...) values (...)`，
PG 侧同理（`%s` 个数同步）。同时 `select *`（`html_service.py:49`）改显式列，避免 `_load_storage` 的位置构造被打乱。

**Step 3：全删全插改为「按 `version_id` 增量 upsert」。** 推荐：
```
delete from html_versions where project_id = ? and version_id not in (现存 id 列表)
insert ... on conflict(version_id) do update set <仅允许变的列>
```
理由：审核字段（`review_state` / `reviewed_by` / `review_note`）由**教师审核动作**写入，而 `_persist` 由**学生生成动作**调用；继续全删全插会用内存里可能过期的 `HtmlVersion` 对象**覆盖掉审核结果**。Grep 复核 `html_service.py:58-64` 目前每次 `_persist` 都重写整表，这是「审核态丢失」的直接风险。若本期不做增量 upsert，则必须在 `_persist` 里显式保留审核列（`on conflict do update` 时排除这些列），二者至少做一条。

**Step 4：`position` 只作排序，不作身份。** `_load_storage`（`html_service.py:49`）按 `order by project_id, position` 重建顺序，`version_id` 稳定后 position 变化不再影响身份；`reviewed_version()`（`asset_routes.py:544`）按 `version_id` 精确匹配，不受影响。

> 【静态核查】PG 侧 `PostgresHtmlWorkspaceService._persist`（`html_service.py:167-172`）是逐行 `insert`，与 SQLite 的 `executemany` 写法不同，两处都要改；`tests/unit/test_postgres_html_workspace.py:19` 只断言建表语句包含 `runtime_html_versions`，**不覆盖 `_persist` 的列数**，新增列不会被该测试发现。

### 4.5 出新版本时旧版本如何处置

【设计推断】推荐「**一个项目同时只有一个待审/已发布版本**」：

| 动作 | 推荐处置 | 需拍板 |
|---|---|---|
| 学生基于草稿继续生成 | 新版本 `review_state=draft`，**不进审核队列**；`current_version_id` 指向它供学生编辑 | — |
| 学生提交新版本 | 新版本 → `pending`；同项目其它 `pending` 版本自动置 `superseded`（或复用 `draft`），审核队列只保留一条 | D2 |
| 教师通过新版本 | 新版本 → `approved`，写 `asset.reviewed_version_id`；**旧 `approved` 版本默认下架**（`review_state` 置 `archived`/`superseded`），但内容保留可回溯 | **D2：旧版本默认下架还是保留可见** |
| 教师驳回 | 版本 `rejected`；已发布版本**保持不变**（不能因为一次驳回把已展示作品撤掉） | — |
| `restore` 旧版本（`projects/routes.py:64-72`、`html_service.py:125-135`） | 只改学生工作副本，**不改已发布版本**；若要把旧版重新发布，必须走一次新的提交+审核 | — |

【设计推断】`superseded` 是否作为第 5 个枚举值，或复用 `draft` + 一个 `is_active` 布尔，属实现细节，但**必须在设计评审时定死**，否则 `list_showcase`（R06）会出现同项目两条 `approved`。

### 4.6 分享 / 下载 / 作业快照分别指向哪个版本

| 通道 | 当前指向（证据） | 目标指向 | 风险 |
|---|---|---|---|
| **下载** | `reviewed_version(asset, project)`（`asset_routes.py:536-551`）：有 `version_id` 精确匹配，空则按 `title` 倒序兜底；artifact 存在时直接用 artifact 文件（`:376`），不查版本 | **`reviewed_version_id` 对应的已审核版本**；无 artifact 时按该 id 取 `HtmlVersion.html`；`version_id` 空/版本已删 → 404「作品文件缺失且版本已不存在」（`:546` 现有文案） | 媒体类作品（W04/W05）与 Agent 网页（W06）没有 `HtmlVersion`，仍走 artifact 文件，须明确「文件即唯一版本」 |
| **分享** | `GET /shares/public/{token}`（`sharing/routes.py:79-103`）返回 `asset_payload(asset)`（`:91`）；网页作品从 `artifact_store` 读 `content`（`:96-102`）；媒体走 `showcase_media` 或 `generated_files`（`:105-125`） | **链接创建时冻结到 `reviewed_version_id`**；每次访问复核该版本仍 `approved` | 现在链接指向「asset 当前状态」，若出新版本改了 artifact，公开链接内容会变；`share_links` 表（`migrate_sqlite_to_postgres.py:33`）无版本列，需加 `version_id` 或复用 `asset_payload` 的 `reviewedVersionId` |
| **作业快照** | `version_at_submission`（`learning_routes.py:87-89`）取 `current_version(...).version_id`（`:83`），写入 `homework_submissions.asset_version`（`:139`）；`assetOutdated` 用「当前版本 ≠ 快照」判定（`learning.py:221`）；批改页只给 `/works/{assetId}` 链接（`teacher/courses/[id]/page.tsx:319`） | **提交时冻结到「已提交版本」**（若已发布则取 `reviewed_version_id`）；批改链接带 `?version=<asset_version>` 直达快照 | 现在取「当前工作副本」，若学生在提交后又生成新版本，快照指向的是未审核草稿；`current_versions_for`（R40）的 outdated 判定会随 `current_version_id` 变化而抖动 |

> 【设计推断】三条通道必须共用同一个「取已审核版本」函数，否则又会出现 B6 那种「各取一份」的分裂。媒体与 Agent 网页无版本实体，统一按「artifact 文件 = 唯一版本」处理，并在 `asset_version` 存空串时沿用现有 `assetOutdated` 文案（`learning.py:221`、`teacher/courses/[id]/page.tsx:319`）。

### 4.7 `CreativeAsset.version_id` 语义收窄

【设计推断】保留 `version_id`（创建时版本，`:72`）**仅供下载兜底与存量兼容**，新增 `reviewed_version_id` 承担「审核/展示/分享/作业」的指向。两者分离的理由：`reviewed_version()`（`asset_routes.py:539-541` 注释）明确 `version_id` 是「作品创建时对应的项目版本」，用于「下载时精确取回被审核的那一版内容」——在现存单版本模型下二者恰好相等；多版本审核后必然分叉，若复用同一列，旧 asset 的兜底语义会被破坏。

---

## 五、数据迁移

### 5.1 既有迁移风格（照抄，不新造轮子）

【静态核查】仓库内已有三套同构写法，本次沿用：

| 风格 | SQLite | PG |
|---|---|---|
| A：`CreativeAssetCatalog` | `catalog.py:124` `columns = {row[1] for row in connection.execute("pragma table_info(creative_assets)")}`；`catalog.py:125-141` `migrations` 字典 + `for column, statement in migrations.items(): if column not in columns: connection.execute(statement)` | `catalog.py:349-363` 逐条 `alter table runtime_creative_assets add column if not exists ...` |
| B：`LearningStore`（任务指定参考） | `apps/api/app/courses/learning.py:52-55`：先 `create table if not exists homework_submissions (...)`，再 `pragma table_info` + `if "asset_id" not in submission_columns: alter table ... add column ...` | `learning.py:132-134` `add column if not exists` |
| C：`UsageLedger`（任务指定参考） | `apps/api/app/usage/service.py:210-216`：`create table if not exists` 不会补列 → `pragma table_info(usage_reservations)` + 条件 `alter table ... add column created_at text not null default ''`，注释明确「老行保持空串，清扫不能依赖它判任何事」 | `usage/service.py:856-858` `add column if not exists` |

**硬约束**（`usage/service.py:210-213` 与 `catalog.py:124` 共同证明）：`create table if not exists` 对已存在的表是 no-op，**新增列必须显式 `ALTER TABLE`**；`default` 必须给「安全的空值」，不能给「会被当成已提交/已通过」的值。

### 5.2 本次新增列清单（双份）

**SQLite（`apps/api/app/projects/catalog.py` 与 `html_service.py`）**

| 表 | 新增列 | DDL（`alter table ... add column ...`） |
|---|---|---|
| `creative_assets` | `work_state` | `alter table creative_assets add column work_state text not null default 'draft'`【默认值待 D3 拍板】 |
| `creative_assets` | `submitted_at` / `submitted_by` | `... text not null default ''` |
| `creative_assets` | `reviewed_version_id` | `... text not null default ''` |
| `creative_assets` | `review_note` | `... text not null default ''` |
| `html_versions` | `review_state` / `created_at` / `created_by` / `submitted_at` / `reviewed_at` / `reviewed_by` / `review_note` / `version_number` / `content_hash` | 逐列 `alter table html_versions add column ... text not null default ''`（`version_number integer not null default 0`） |
| `html_projects`（可选，D2） | `active_version_id` | `... text not null default ''` |

**PG（`runtime_creative_assets` / `runtime_html_versions` / `runtime_html_projects`）**：逐列 `alter table <t> add column if not exists <c> <type> not null default ...`，照 `catalog.py:349-363` 写法。

**`html_versions` 尤其要注意**：`html_service.py:41-44` 的 `_initialize_storage` **目前只有两条 `create table if not exists`，完全没有 `pragma table_info` + alter 分支**（Grep 复核 `html_service.py` 只命中 `:43`、`:44`、`:147`、`:148` 四条建表语句）。也就是说 `html_versions` 是本次**第一次**加列，必须新建这套迁移分支，不能直接复用 `creative_assets` 的字典。

### 5.3 存量 50 件 asset 的回填策略

【真实库只读实测·2026-11-06】`creative_assets` **50 件**，而 `html_versions` **0 行**、`html_projects` **0 行**——**这 50 件存量作品在当前库里一条版本记录都没有**。「没有版本可对」不是理论风险，是 **50/50 全部命中** 的实际情况。以下按此极端情况设计，不再按「量级与分布未知」处理。
【上游记录·需人工核实】展示墙另有 34 件 `is_example=1 且 approved` 的记录（`scope-freeze-and-rollout.md:36`）；主理人给的只读实测未提供 `review_state` 分布，故 D3 的推荐仍以「保守保持现状可见性」为原则，不依赖 34 这个数字做硬断言。

**原则**：幂等、可重跑、失败可回退、**不造版本行**、不自动改写生产账目式的高危数据（对齐 `open-decisions-and-budget.md:68,76` 的谨慎口径）。

#### 5.3.1 极端情况：asset 存在、版本表全空（真实库现状）

| 事实 | 后果 | 设计约束 |
|---|---|---|
| `html_versions` = 0、`html_projects` = 0 | 50 件 asset 的 `version_id` 即使非空也**指向不存在的版本**；`html_service.get()`（`html_service.py:114-120`）对这些 project 会抛 `LookupError` | 回填脚本不得因「找不到版本」而报错、跳过 asset 或**批量造假版本行** |
| `reviewed_version()`（R23，`asset_routes.py:536-551`）走 title 倒序兜底 | 空的 `project.versions` 上必然 `fallback is None` → 404「webpage file not found」（`:550`） | **保留 404、不静默换版本**；正常下载主路径先走 `uploads.get`（`:376`）取 artifact 文件，只有 artifact 缺失才退回 html_service，故不能把「造 50 条假版本」当修复手段 |
| B3（回填 `reviewed_version_id`） | 真实库上 **0 行命中** | 50 件 `reviewed_version_id` **全部留空**，统一按 5.5「文件即唯一版本」兜底 |
| B4（回填 `html_versions.review_state`） | 真实库上 **0 行、空操作** | 脚本必须容忍空表（不 `INSERT`、不建 `html_projects` 行）；迁移后两张版本表仍为 0 行 |
| 这 50 件默认归到什么状态 | 决定上线后展示墙是否空 | **由 D3 拍板；推荐全部 `submitted`（不是草稿）**、`review_state` 原值保留，见第十章 D3 |

> 【设计推断】在 `html_versions` 全空的库上，「版本审核」上线后第一批真正带版本的作品只可能是**上线后新生成**的（W03 `projects/routes.py:128-141`）。因此 4.2「版本是真相源、asset 是投影」在存量上表现为「asset 有投影、无版本真相源」，V19 专门验证这种双写不一致不会外泄。

| 步 | 动作 | 幂等条件 | 回退 |
|---|---|---|---|
| B0 | **先备份** `var/platform.db`（含 `var/` 各存储根，照 `scope-freeze-and-rollout.md:93` 的 7 根口径）；记录迁移前 `creative_assets` / `html_versions` / `html_projects` 行数与 `review_state` 分布（真实库预期 50 / 0 / 0） | 只读快照 | 用备份恢复 |
| B1 | 加列（5.2），全部 `default ''` / `default 'draft'`，**此步不改任何存量行、不建版本行** | `pragma table_info` 判存在 | 删列（SQLite 新版 `alter table drop column`，或重建表；PG `drop column if exists`） |
| B2 | 回填 `work_state`：**50 件全部覆盖**；按 `review_state` 投影。推荐【待拍板 D3】`approved`/`rejected`/`pending` 全部 → `submitted`（保守，保持现状可见性不变）；或仅 `approved` → `submitted`、其余 → `draft` | `where work_state = ''`（只写未回填行，可重跑） | `update ... set work_state = '' where work_state <> '' and <迁移批次标记>`；建议加一张 `_migration_batches` 记录或用 `submitted_at` 打批次标记，避免「回退时把新数据也清掉」 |
| B3 | 回填 `reviewed_version_id`：对 `kind=="webpage"` 且 `version_id` 非空的 asset，若 `html_versions` 中该 `version_id` 存在 → 写入同值；否则留空。**真实库 0 行命中 → 50 件全部留空，不造版本行** | `where reviewed_version_id = ''` | 置空 |
| B4 | 回填 `html_versions.review_state`：按「该 `version_id` 是否被任一 `approved` asset 引用」→ `approved`；否则 `draft`（或 `pending`，见【待拍板 D4】）。**真实库 0 行 → 空操作，脚本须容忍空表** | `where review_state = ''` | 置空 |
| B5 | 校验：① `creative_assets` 行数不变（50）；② `work_state` 无空值且 50 件全覆盖；③ 所有 `review_state=="approved"` 的 asset 都有 `reviewed_version_id` 或明确标记「无版本兜底」；④ `review_state` 分布与 B0 一致；⑤ **`html_versions` / `html_projects` 行数与 B0 一致（真实库均为 0），不得出现新造的版本行或项目行** | 只读校验 | 不通过则回滚 B2–B4 |

**失败可回退的关键**：B2–B4 必须是**纯 `UPDATE`、不 `INSERT`、不删行、不改主键**，且每步带 `where <新列> = ''` 的幂等条件；回退脚本与迁移脚本成对提供，且回退只作用于「本次批次标记的行」。在真实库上 B3/B4 天然是 0 行操作，脚本不得因此抛错或改写成 `INSERT`。

> 【设计推断】回填不能放在 `_initialize_storage()` 里每次启动自动跑（虽然 `catalog.py:147-165` 的 `_backfill_upload_origin` 是每次启动跑的幂等范式，且有 `origin='student'` 条件保护）。理由：`work_state` 的回填会**改业务可见性**，而 `open-decisions-and-budget.md:76` 已把「启动时自动改生产账目」列为需要明确解禁的口子。推荐**一次性显式脚本 + 人工触发**，与 D2/D7 决策对齐。

### 5.4 历史版本回填

【真实库只读实测·2026-11-06】`html_versions` / `html_projects` 均为 **0 行**，故本节在真实库上是**空操作**：没有历史版本可回填，也不得因此造行。以下写法针对「未来或测试库里存在历史版本」的情形保留。

`html_versions` 现存行没有 `created_at`（Grep 阴性复核）。照 `usage/service.py:210-213` 的教训：**回填时不要编造时间戳**，留空串，且任何排序/清扫逻辑不得依赖 `created_at` 判「新旧」——现有排序用 `position`（`html_service.py:49`、`:158`），继续用它。

`version_number` 回填可复用现有 `position + 1`（`_persist` 写入的下标，`html_service.py:64`、`:172`），但**只作展示序号，不作身份**。

### 5.5 「没有版本可对」的兜底（三类，真实库命中第 1、3 类）

| 类别 | 现状证据 | 兜底方案 |
|---|---|---|
| 存量 asset `version_id` 为空 / 版本表全空 | `catalog.py:70-72` 注释「默认空串兼容存量数据（只能退回标题匹配）」；`asset_routes.py:548-551` 按 `title` 倒序取最后一条同标题版本。**【真实库只读实测·2026-11-06】`html_versions` 0 行 → 50/50 全部命中，title 兜底必然取不到** | **保留标题兜底**，但只在 `reviewed_version_id` 为空时启用，并在响应里标记 `versionResolvedBy: "title_fallback"` 供人工核实；找不到仍 404（`:546`、`:550` 现有文案）。**不得因兜底失败而造版本行** |
| `version_id` 指向的版本已不存在 | `asset_routes.py:545-546` 已返回 404「作品文件缺失且版本已不存在」 | 保持 404，不静默换版本（这是 P2-1 已修的「下载串版本」缺陷，`scope-freeze-and-rollout.md:104`） |
| **媒体类 / Agent 网页压根没有 `HtmlVersion`** | W04/W05/W06 创建时不带 `version_id`；`agents/student_routes.py` Grep 阴性复核无版本实体 | `reviewed_version_id` 留空，判定为「文件即唯一版本」；分享/下载/作业继续走 `artifact_store` 与 `preview_url`，**不强行造版本行**（避免为了统一而批量造 50 条假版本） |

【真实库只读实测·2026-11-06】由于 `html_projects` / `html_versions` 均为 0 行，**50 件存量 asset 全部按「无版本实体」处理**，`reviewed_version_id` 全部留空。这同时意味着：① 4.2 的「版本为真相源」对存量没有可校验对象，V19 必须验证「asset 已 `approved` 但无任何版本行」时各读取点不外泄、不 500；② 作业版本快照 `homework_submissions.asset_version`（K3）在存量上只能是空串，`assetOutdated` 判定（R42）在真实数据上从未被触发过。

参考范式：`courses/catalog.py:363-378` 的 `list_for_class` 对「存量绑定 `version_id` 为空」的处理是**退回 live course**（`:377`），并写明「historic classrooms keep working」。本次沿用同一思路：**存量缺失不外推、不报错、退回原行为**。

### 5.6 必须同步的工程点（漏一个就炸）

| 位置 | 要改什么 | 证据 |
|---|---|---|
| `scripts/migrate_sqlite_to_postgres.py:24` | `TABLES` 里 `creative_assets → runtime_creative_assets` 的列元组目前**只有 10 列**（`asset_id ... featured`），连现有 `version_id`/`deleted_at`/`origin` 都没列。`copy_rows`（`:46-56`）用 `set(columns).issubset(existing_columns(...))` + `select <columns>` 复制，**新增列不写进元组就永远不迁移到 PG** | `:24`、`:47-55` |
| `scripts/migrate_sqlite_to_postgres.py:32` | `html_versions → runtime_html_versions` 目前 6 列，新增审核列必须同步 | `:32` |
| `apps/api/tests/projects/test_postgres_storage_columns.py:85-113` | `assert expected == 25`（`:103`）、`_select_columns(...)[-5:] == ["deleted_at","deleted_by","deleted_reason","origin","origin_ref"]`（`:107`）、`_insert_columns(...) == _select_columns(...)`（`:109`）、`insert_statement.count("%s") == len(insert_params) == expected`（`:110`）。**`CreativeAsset` 加任何字段都会让这些断言全红** | `:89,103,107-110` |
| `apps/api/app/projects/catalog.py:175-182`、`:382-393` | `_load_storage` / `_row_to_asset` 按位置构造 25 列；新字段必须追加在尾部并同步读取 | `:175-182`、`:384` 注释「25 columns」 |
| `apps/api/app/projects/catalog.py:187-205`、`:397-407` | `_persist` 的 insert 列清单与 `on conflict do update` 列清单必须补齐新列 | `:189-198`、`:399-407` |
| `apps/api/app/projects/asset_routes.py:554-566` | `asset_payload` 输出新字段 | `:562` 已有 `versionId` |
| `apps/web/src/api-client.ts:248` | `CreativeWork` 补齐 `versionId` / `workState` / `reviewedVersionId` 等 | Grep 阴性复核：当前 `CreativeWork` 无版本字段 |
| `tests/unit/test_postgres_html_workspace.py:19` | 只断言建表语句含 `runtime_html_versions`；需补 `_persist` 列数断言，否则加列后 PG 侧静默错位 | `:19` |
| `apps/api/tests/projects/test_work_origin.py:240`、`test_work_trash.py:267` | 测试里直接手写 `insert into creative_assets (...)` 与 `update creative_assets set origin=...`，加列后若语句写死列数需同步 | `:240`、`:267` |

### 5.7 双份建表与 `pragma table_info` / `ALTER TABLE` 写法汇总（可直接作为实现说明）

```
# SQLite（照 catalog.py:124-145 / learning.py:53-55 / usage/service.py:214-216）
columns = {row[1] for row in connection.execute("pragma table_info(creative_assets)")}
for column, statement in {
    "work_state":         "alter table creative_assets add column work_state text not null default 'draft'",
    "submitted_at":       "alter table creative_assets add column submitted_at text not null default ''",
    "submitted_by":       "alter table creative_assets add column submitted_by text not null default ''",
    "reviewed_version_id":"alter table creative_assets add column reviewed_version_id text not null default ''",
    "review_note":        "alter table creative_assets add column review_note text not null default ''",
}.items():
    if column not in columns:
        connection.execute(statement)
# html_versions 同样一套（当前 html_service.py:41-44 没有这套分支，需新建）

# PG（照 catalog.py:349-363 / learning.py:133-134 / usage/service.py:858）
cursor.execute("alter table runtime_creative_assets add column if not exists work_state text not null default 'draft'")
...
```

> 注意：`html_service.py:41-44`（SQLite）与 `:146-149`（PG）目前**只有建表、无任何 alter 分支**，是本次新增迁移逻辑的落点；`catalog.py` 的迁移字典是现成模板。

---

## 六、API 与 UI 变更清单

### 6.1 逐端点请求 / 响应变化与兼容性

| 端点 | 位置 | 请求变化 | 响应变化 | 兼容性处理 |
|---|---|---|---|---|
| `POST /works` | `asset_routes.py:116-120` | 可选 `workState`（默认见 D3）；不接受客户端传 `reviewState` | 新增 `workState` / `submittedAt` / `reviewedVersionId` | 旧前端不传 → 走默认；**必须拒绝客户端直接指定 `reviewState`**（否则 B2 类绕过） |
| `POST /works/upload` | `asset_routes.py:122-176` | 新增 `publishAsExample`（替代 W07 前端二次调用）【待 D6】 | 同上 | 旧前端仍可「上传 + 单条 review」两步走，服务端保留兼容但记录告警；新参数走一次事务 |
| `GET /works/mine` | `asset_routes.py:178-180` | 新增可选 `workState` 筛选 | 每条新增 `workState` 等 | 不传返回全部（含草稿），行为不变 |
| `GET /works/review` | `asset_routes.py:182-191` | 新增 `workState`（默认 `submitted`）；`reviewState` 保持三值 | 每条新增创作态与版本信息；**同项目去重** | 旧前端不传 → 默认只返回已提交（这是**行为变更**，需前端同步；教师审核页 R55 当前拉全状态，须显式适配） |
| `GET /works/showcase` | `asset_routes.py:193-204` | 无 | 新增 `reviewedVersionId`；内容按已发布版本 | 响应结构向后兼容（只加字段） |
| `GET /works/trash` | `asset_routes.py:209-214` | 无 | 新增 `workState` | 只加字段 |
| `POST /works/{id}/submit` | **新增** | 无体或 `{versionId}` | 完整 asset | 学生提交入口；幂等（重复提交返回当前状态） |
| `POST /works/{id}/withdraw` | **新增** | 无 | 完整 asset | 仅 `submitted/pending` 可用（M3），否则 409 |
| `POST /works/{id}/review` | `asset_routes.py:216-225` | `state` 枚举收紧为 `approved\|rejected`；新增可选 `versionId` / `note` | 同上 | 旧前端传 `pending` → 返回 422 并给明确文案；**不能静默忽略** |
| `POST /works/review/batch` | `asset_routes.py:410-427` | 同上；`assetIds` 改为「待审版本 id 或 asset id」需定 | 同上 | 保持两段式校验；逐条走统一 transition |
| `PUT /works/{id}/metadata` | `asset_routes.py:227-256` | 无 | 同上 | **已提交/已发布作品改 `title`/`previewUrl`/`coverUrl` 须返回 409 或触发复审**（堵 B3）【待拍板】 |
| `POST /works/{id}/media/{slot}` | `asset_routes.py:258-292` | 无 | 同上 | 同 R10 |
| `GET|POST /works/{id}/media` | `asset_routes.py:294-309` | 无 | — | 学生判定改用 `is_published`（3.6） |
| `GET /works/{id}/download` | `asset_routes.py:367-392` | 新增可选 `?version=<id>`（作业快照直达，4.6） | 可选 `X-Resolved-Version` 头标明解析方式 | 不传 → 取 `reviewed_version_id`；存量按 5.5 兜底 |
| `GET /works/{id}` | `asset_routes.py:523-531` | 新增可选 `?version=` | 新增字段 | 同上 |
| `POST /shares` | `sharing/routes.py:37-56` | 新增可选 `versionId` | 新增 `versionId` | 不传 → 冻结到当前 `reviewed_version_id`；草稿/未通过 → 保持 409/422（R25） |
| `GET /shares/public/{token}` | `sharing/routes.py:79-103` | 无 | 新增 `reviewedVersionId` | 每次访问仍用 `share_is_publishable` 复核（R27） |
| `GET /generated-assets/{path}` | `media/files.py:90-100` | 无 | — | `authorized_file` 改用 `is_published`（堵 B4） |
| `POST /projects/{id}/html/generate` | `projects/routes.py:90-154` | 无 | 不再每次新建 asset；返回 `versionId` + 已有 `assetId` | **行为变更**：同一 project 复用同一个 asset（问题 B 根治）；旧前端依赖「每次返回新 assetId」的地方须排查（R67） |
| `GET /projects/{id}/html` | `projects/routes.py:53-62` | 无 | `versions[]` 增 `reviewState` / `versionNumber` / `createdAt` | 只加字段 |
| `POST /projects/{id}/html/versions/{vid}/restore` | `projects/routes.py:64-72` | 无 | 同上 | 恢复只改工作副本，不改已发布版本（4.5） |
| `POST /courses/{id}/submissions` | `learning_routes.py:132-140` | 无 | 无 | `version_at_submission` 改取「已提交版本」（4.6）；`assetVersion` 语义变更需写入契约 |
| `GET /courses/.../submissions` | `learning.py:213-222` | 无 | `assetVersion` / `assetOutdated` 保持 | 批改页 R65 增加 `?version=` 直达链接 |

**统一兼容性口径**：所有响应只**新增字段**不删字段；所有请求新增参数**可选**；状态枚举只收紧一处（`review` 的 `pending`），必须给 422 明确文案；`asset_payload`（`asset_routes.py:554-566`）是唯一出参构造点，前端 `CreativeWork`（`api-client.ts:248`）同步。

### 6.2 逐页面新增控件

| 页面 | 位置 | 新增控件 | 现有控件（保留） |
|---|---|---|---|
| 创作工作台 | `workspace/[kind]/page.tsx`、`components/creative-workspace.tsx:175` | 「保存草稿」/「提交审核」两个按钮；草稿态提示条 | `createWork` 流程 |
| 网页工作台 | `workspace/html/page.tsx` | 版本列表（带审核状态徽标）、「提交此版本」按钮 | 生成 / 恢复 / 下载（R36） |
| 我的素材 | `assets/page.tsx:30,36` | 卡片创作态徽标、「提交审核」/「撤回提交」按钮、创作态筛选 | kind 筛选 |
| 我的作品 | `projects/page.tsx:8` | 统计条改为「草稿 / 已提交待审 / 已通过 / 已退回」四格；作品行显示创作态 | 现有 3 格统计（口径错误，见 R61） |
| 我的课程 / 作业提交 | `courses/page.tsx:42,84` | 可关联作品下拉**过滤掉草稿**（或按 D5 决定）、显示已提交版本 | 现有下拉 |
| 作品详情 | `works/[id]/page.tsx:80,85,127` | 创作态徽标、版本选择器、提交/撤回按钮、审核意见 | 分享 / 点赞 / 评论 |
| 教师审核 | `teacher/review/page.tsx:16,41,44` | 「只看已提交」开关、单条通过/驳回、版本列、同项目折叠、驳回意见输入 | 3 个批量按钮 |
| 教师首页 | `teacher/page.tsx:23` | 待办计数改「已提交且 pending」 | 现有卡片 |
| 后台首页 | `admin/page.tsx:28,92` | 统计与文案按新维度 | 现有卡片 |
| 添加作品 / 作品库 | `admin/assets/page.tsx:115,147,149` | 上传表单「导入并上架」改为服务端一次性动作（或按 D6 移除）；列表显示创作态 | 类型/来源筛选、回收站 |
| 作品管理 | `admin/showcase/page.tsx:43,52` | 单条/批量入口统一走 transition | 现有审核与媒体控件 |
| 作品广场 / 首页展示墙 | `showcase/page.tsx:106`、`components/student-showcase.tsx:30` | 无新增控件（但需回归「只显示已发布版本」） | 排序 / 类型 / 年级筛选、来源标签 |
| 公开分享页 | `share/[token]/page.tsx:33` | 文案「已审核通过 · 学生作品」改为按版本状态渲染 | 现有预览 |
| 作业批改 | `teacher/courses/[id]/page.tsx:319` | 「查看提交时版本」按钮（带 `?version=`），替换/补充现有「查看作品」 | `assetOutdated` 文字提示 |

### 6.3 契约层（`api-client.ts`）

- `CreativeWork`（`:248`）补 `versionId?` / `workState?` / `submittedAt?` / `reviewedVersionId?` / `reviewNote?`；Grep 阴性复核当前确无版本字段，但后端 `asset_routes.py:562` 已在输出 `versionId`。
- 新增 `submitWork` / `withdrawWork`；`reviewWork`（`:269`）枚举收紧；`batchReviewWorks`（`:272`）保持两值。
- `createWork`（`:254`）、`uploadExternalWork`（`:255`）参数按需扩展。
- `HomeworkSubmission`（`:502`）已有 `assetVersion` / `assetOutdated`，无需新增，但语义变更（4.6）要在注释里写明。

---

## 七、验收标准（待执行清单，本轮未运行）

> **口径**：以下全部是**设计阶段写出的待执行测试清单**，本轮未运行任何测试，不写「已验证」。验收命令沿用 `scope-freeze-and-rollout.md:290-296` 的三件套（pytest `--basetemp=/tmp`、pnpm test、tsc）。
>
> 【真实库只读实测·2026-11-06，主理人转交，本轮未复跑】本章用例分两类，不得混为一谈：
> - **合成 / 临时库用例**（U、I、E、V 中的绝大多数）：在 `tmp_path` 副本与 E2E 夹具上跑，是本次改造的主要验收手段；
> - **真实库相关约束**：真实库 `creative_assets` 50 件、`html_versions` / `html_projects` 0 行、无 `teacher` / `organization_admin` 账号、班级三表 0 行且有 30 个悬挂 `class_id`、`share_links` 0 行、`media_jobs` 6 条 `succeeded`、`model_calls` 15 行而账本 0 行。因此凡「教师审核队列按任教关系过滤」「按班级 / 教师维度统计」「真实账号走审核链路」「生成与扣费归因」「版本审核链路」的用例，**在当前真实库上无法验证**，只能用夹具或人工开户 / 造数后补验，见 7.5。

### 7.1 单元测试

| 编号 | 用例 | 断言 |
|---|---|---|
| U1 | 状态机迁移矩阵：3.3 的 M1–M7 全通过、N1–N6 全 409/422 | 非法迁移不改变任何字段 |
| U2 | `catalog.review()` 被禁止绕过：直接调用应拒绝或从路由层不可达 | Grep 守卫测试断言调用点只剩 transition |
| U3 | `create_version` 主键稳定性：删除中间版本后新增版本，`version_id` 不与残留行冲突（4.4 Step 1） | uuid 化后 100 次生成无重复 |
| U4 | `_persist` 保留审核列：先由教师写 `review_state=approved`，再由学生 generate 触发 `_persist`，审核态不被覆盖（4.4 Step 3） | `review_state` 仍为 `approved` |
| U5 | `html_versions` 加列后 SQLite/PG `_persist` 列数一致 | 照 `test_postgres_storage_columns.py:85-113` 新增守卫 |
| U6 | `CreativeAsset` 列对齐守卫更新：`expected` 改为新列数，create/select/insert 三处列清单一致、位置映射末尾 5 列断言同步 | `test_postgres_storage_columns.py` |
| U7 | 回填幂等：B2–B4 各连跑 3 次，行数与分布不变；`where <新列>=''` 条件生效；**在 `html_versions` / `html_projects` 均为 0 行的库上不报错、不 `INSERT`、不造版本行**（5.3.1 真实库形态） | 第二次起 `changes()` 为 0；两张版本表迁移前后均为 0 行 |
| U8 | 存量兜底：`version_id=''` 与 `version_id` 指向已删版本两种情况，分别走 title 兜底与 404（`asset_routes.py:536-551`） | 不静默换版本 |
| U9 | `is_published` / `is_in_review_queue` 两个谓词的全部状态组合（3.2 表 5 行 + 非法组合） | 组合矩阵全覆盖 |

### 7.2 集成测试（端点级）

| 编号 | 用例 |
|---|---|
| I1 | 草稿作品不出现在 `GET /works/review`（R05），但出现在 `GET /works/mine`（R04） |
| I2 | `GET /works/showcase` 只返回 `submitted + approved + organization` 且带 `reviewedVersionId`（R06） |
| I3 | 同一 project 连续 generate 3 次：只产生 1 个 asset、3 个版本，审核队列只有 1 条（问题 B 根治） |
| I4 | `POST /works/{id}/review` 传 `state=pending` → 422（W08 收紧） |
| I5 | `POST /works/upload` 带 `publishAsExample` → 一次请求内 create+submit+approve，中途失败不留 `pending` 孤儿（W07 改造） |
| I6 | 分享链路：`POST /shares` 对草稿 → 409；已生成链接在作品变草稿后 `GET /shares/public/{token}` → 404（R25/R27） |
| I7 | 下载：提交版本 A 审核通过 → 生成版本 B（草稿）→ 下载仍是 A 的 HTML（R15） |
| I8 | 作业：提交时记录 `asset_version`，之后生成新版本，`assetOutdated=true`，`?version=` 能取回提交时版本（R41/R65） |
| I9 | 回收站：草稿/已提交/已发布分别软删 → 恢复后创作态符合 D7 决策（R12/R13） |
| I10 | PG 侧：`test_postgres_storage_columns.py` 同款守卫覆盖 `html_versions` 新列；`migrate_sqlite_to_postgres.py` 复制后新列有值（5.6） |

### 7.3 E2E（浏览器）

| 编号 | 链路 |
|---|---|
| E1 | 学生生成网页 → 保存草稿 → 教师审核页看不到 → 学生提交 → 教师看到 → 通过 → 展示墙出现 → 分享链接可打开 → 下载为被审版本 |
| E2 | 学生提交后生成新版本 → 展示墙/分享/下载仍是旧版 → 提交新版本 → 审核队列只出现一条 → 通过后展示墙切到新版 |
| E3 | 教师驳回 → 学生修改 → 必须重新提交才再次入队（M6） |
| E4 | 管理员上传并「导入上架」→ 一次成功，无 `pending` 孤儿（W07） |
| E5 | 学生交作业挂作品 → 教师批改看到「提交时版本」并可一键打开（R65） |
| E6 | 三件套全绿 + `-uall` 内容哈希跑前跑后一致（`scope-freeze-and-rollout.md:304-306` 的勘误口径） |

> 【上游记录·需人工核实】真实库无 `teacher` / `organization_admin` 账号（`open-decisions-and-budget.md:13,31`），E1–E5 若要用真实账号跑，须先开户；否则只能走 E2E 夹具，且**不得把夹具结果说成真实账号验收**（对齐 `open-decisions-and-budget.md:139` V7 的口径）。

### 7.4 反向验证：**怎么证明没绕过** / **怎么证明旧版本不再进审核队列**

这是本章的重点，每条都必须是**先红后绿**的负向测试（先构造绕过输入，确认当前实现会失败/被拒，再修到绿）。

**A. 证明没绕过（对应 3.5 的 B1–B6）**

| 编号 | 反向用例 | 期望（红→绿） |
|---|---|---|
| V1 | 草稿 asset 直接调 `POST /works/{id}/review` `approved` | 409；且 `review_state` 未变（B1/N1） |
| V2 | 绕过前端，直接 `POST /works/upload` 后不调 review，检查 `review_state` | 仍为 `draft/pending`，不在展示墙（B1） |
| V3 | 对已 `approved` 作品调 `review` 传 `pending` | 422，展示墙与已发分享链接不受影响（B2/N2） |
| V4 | 对 `rejected` 作品直接调 `approved` | 409，必须走 withdraw→edit→submit（B2/N3） |
| V5 | 已 `approved` 作品调 `PUT /metadata` 改 `coverUrl` / `previewUrl`，再读展示墙 | 409 或触发「待复审」标记，不能静默换图（B3） |
| V6 | 草稿图片用 `GET /generated-assets/{path}` 直链访问（非作者会话） | 403/404（B4，R29） |
| V7 | 先给 `approved` 作品生成分享 token，再把作品改回草稿，`GET /shares/public/{token}` | 404（B5，R27 逐次复核） |
| V8 | 用旧版 `api-client.ts` 的 `reviewWork("pending")` 打新版后端 | 422 且文案明确（前后端契约收紧） |
| V9 | 直接写库 `update creative_assets set review_state='approved' where work_state='draft'`，再走任一读取点 | 【设计推断】若采用「以版本为准」（4.2），读取点应仍不外泄；此用例验证双写不一致时的兜底 |

**B. 证明旧版本不再进审核队列**

| 编号 | 反向用例 | 期望 |
|---|---|---|
| V10 | 同一 project 连生成 5 次 → `GET /works/review?reviewState=pending` | 返回 **1 条**（不是 5 条），且 `assetId` 相同 |
| V11 | 提交版本 B 待审时，把版本 A 再标 `pending`（直接写库） | 审核队列仍只有 B；A 被 `superseded` 或按 4.5 规则处理 |
| V12 | 旧 `approved` 版本 A + 新 `approved` 版本 B 同时存在（人为构造） | `GET /works/showcase` 同项目只出现 1 张卡；下载/分享取 `reviewed_version_id` 指向的那一版 |
| V13 | `html_service._persist` 全删全插重跑后，教师刚写的 `review_state` | 不被内存旧对象覆盖（U4 的 E2E 版） |
| V14 | 存量 50 件 asset 在「`html_versions` / `html_projects` 均 0 行」的真实库形态下迁移后 | 不因 title 兜底而把别的版本误当已审版本；下载/分享明确标记 `title_fallback` 或 404；**50 件 `reviewed_version_id` 全部留空，两张版本表仍为 0 行**（5.3.1） |

**C. 迁移反向验证**

| 编号 | 用例 |
|---|---|
| V15 | 在「只跑到 B1（加列未回填）」的库上启动服务，全部读取点不因 `work_state=''` 报错或外泄 |
| V16 | 回填脚本跑一半被 `kill -9` → 重启后再跑，最终状态与一次跑完一致（幂等） |
| V17 | 执行回退脚本后，`creative_assets` / `html_versions` 行数、状态分布与 B0 快照一致 |
| V18 | `migrate_sqlite_to_postgres.py` 复制后，PG 侧 `work_state` / `html_versions.review_state` 列非空且与 SQLite 一致（否则证明 5.6 漏改） |
| V19 | 构造「asset `review_state=approved`、但 `html_versions` / `html_projects` 全空」（真实库现状）→ 逐一访问 R05 / R06 / R15 / R20 / R24 / R27 / R29 | 不外泄草稿、不 500、不因找不到版本而把作品隐藏或造行；证明 4.2「双写不一致时以版本为准」的兜底成立 |
| V20 | 在真实库形态副本（50 件 asset、版本表 0 行）上执行 B2–B4 | `html_versions` / `html_projects` 迁移前后均为 0；`creative_assets` 50 件 `work_state` 全部非空且默认态符合 D3；无任何 `INSERT` 版本行 |
| V21 | 用「无 `teacher` / `organization_admin`、班级三表 0 行」的账号集合跑 `GET /works/review` 与教师首页待办（R05 / R56） | 不报错、返回空或按 `can_manage_work` 正确降级；**不得把夹具造出的 teacher 结果说成真实库验收**（7.5） |

### 7.5 真实库当前无法验证的路径（需人工开户 / 造数后验收）

【真实库只读实测·2026-11-06，主理人转交，本轮未复跑】以下路径在真实数据上**从未跑过**，验收记录必须写明用的是「夹具 / 合成库」还是「真实账号」，不得混报：

| 路径 | 代码依据 | 真实库为何无法验证 | 补验前置 |
|---|---|---|---|
| 教师审核队列 | `GET /works/review`（R05，`asset_routes.py:182-191`）叠加 `can_manage_work`（`:105-106`，内部 `access.can_manage_student`） | 角色只有 `platform_admin` 2 + `student` 60，**无 `teacher` / `organization_admin`**；`classroom_teacher_assignments` 0 行 | 人工开 `teacher` 账号并建任教关系（对齐 `open-decisions-and-budget.md:139` V7） |
| 按任教班级过滤 / 按教师维度统计 | 教师首页待办 R56（`teacher/page.tsx:23`）、后台统计 R57（`admin/page.tsx:28`）、`list_for_review` 的管理者过滤 R45 | `classrooms` / `classroom_memberships` / `classroom_teacher_assignments` 均 0 行，且 30 个学生 `class_id='class-001'` 是悬挂引用 | 先决 D8 与「悬挂 `class_id` 怎么处置」（`open-decisions-and-budget.md:32,77`），否则会造出指向不存在班级的成员记录 |
| 分享链路端到端 | R24–R28（`sharing/routes.py`）、V6 / V7 | `share_links` **0 行**，无任何存量链接；迁移期无需处理存量链接 | 造一条链接再跑 V6 / V7；V7 反向验证仍须保留以防未来 |
| 生成与扣费归因 | `generation_charge`（`projects/routes.py:99`）、K1 | `media_jobs` 6 条 `succeeded`、`model_calls` 15 行（10-03 / 10-08），但 `usage_entries` / `usage_committed` / `usage_reservations` **均 0 行**，无法把生成与扣费关联 | 用合成库验证计费链路；真实供应商 / 账本验收属 `open-decisions-and-budget.md:133-136` V1–V4，单独排预算 |
| 版本审核链路 | E1 / E2 / E5、I3 / I7 / I8、V10–V13（4.2–4.6） | `html_versions` / `html_projects` **均 0 行**，真实库没有任何版本实体 | 上线后新生成一批作品，或在副本上合成版本数据；**不得用真实库断言「旧版本不再进审核队列」** |

> 【设计推断】因此 E1–E5 若用夹具跑通，只能表述为「夹具链路通过」；真实账号链路（含教师开户、班级建表、任教关系、真实供应商）必须单列验收与预算（对齐 `scope-freeze-and-rollout.md:312`「真实供应商验收必须单列」）。

---

## 八、工期拆分与依赖

### 8.1 拆分（把 9–14 人日拆成可独立验收的小步）

上游估算：三态分离 4–6 人日 + 版本审核 5–8 人日 = **9–14 人日**（`scope-freeze-and-rollout.md:108-109`）。工期口径同上游「一人 + AI 工具」（`:66`）。

| 步 | 内容 | 工期 | 依赖 | 可独立验收的产出 | 可并行性 |
|---|---|---|---|---|---|
| **S0 决策前置** | 第十章 8 项拍板 + 确认 2.2 底账口径（「自动上架」原意） | 0.5 人日（不写代码） | — | 拍板记录；`docs` 不改动 | **阻塞 S1–S5 全部**，必须先做 |
| **S1 写入口统一 + 状态机内核** | 3.4 的 transition 服务；收窄 `catalog.review`；W07/W08/W09 三入口统一；审计动作 | 2–2.5 人日 | S0 | U1/U2/I4/I5 + V1–V5、V8 全绿 | 与 S2 可并行（S2 只碰存储层） |
| **S2 数据层 + 双份迁移 + 回填** | 5.2 加列；`html_service` 新建 alter 分支；`catalog` 位置构造/upsert；5.3–5.5 回填脚本 + 回退脚本；5.6 迁移脚本与守卫测试同步 | 2.5–3 人日 | S0 | U5/U6/U7/U8、V15–V18 全绿；B0–B5 可重跑 | 与 S1 并行；**S3/S4 的前置** |
| **S3 三态分离读取点改造** | 3.6 两个谓词；R01–R23、R24–R32、R43–R52、R53–R63 全量改造；6.1 端点 + 6.2 控件 | 3–4 人日 | S1、S2 | I1/I2/I6/I9、E1/E3/E4 + V6/V7/V9 全绿 | 与 S4 部分并行（不同文件为主，但 `asset_routes.py` 会冲突，需约定分批提交） |
| **S4 版本审核** | 4.3–4.7；`versioning.py` uuid 主键；`html_service._persist` 增量 upsert；`projects/routes.py:90-154` 改为不重复造 asset；分享/下载/作业三通道指向 | 2.5–3.5 人日 | S2（S3 的 `asset_routes.py` 改动需合并） | U3/U4、I3/I7/I8/I10、E2/E5 + V10–V14 全绿 | 与 S3 部分并行；**共享 `asset_routes.py`，须先合并 S3 的谓词再改下载/分享** |
| **S5 集成、E2E 与回归** | 6.3 契约；E1–E6；三件套全绿；`-uall` 哈希；文档状态头更新（**本文档不改**，另按流程） | 1.5–2 人日 | S3、S4 | E6 + 三件套绿；反向验证 V1–V18 全红→绿记录 | 收尾，不可并行 |

合计 **9.5–15 人日**（区间略高于上游 9–14，多出的 0.5–1 人日来自 S0 决策前置与 5.6 的迁移脚本/守卫测试同步，这两项在上游估算里未单列）。【设计推断】若 S0 决策当日完成、S1/S2 真并行，可压回 9–14。

### 8.2 依赖图（Mermaid）

```mermaid
graph TD
    S0["S0 决策前置<br/>第十章 8 项 + 底账口径确认"] --> S1["S1 写入口统一 + 状态机内核"]
    S0 --> S2["S2 数据层 + 双份迁移 + 回填"]
    S1 --> S3["S3 三态分离读取点改造<br/>R01–R68"]
    S2 --> S3
    S2 --> S4["S4 版本审核<br/>uuid 主键 / _persist / 三通道"]
    S3 -.共享 asset_routes.py.-> S4
    S3 --> S5["S5 集成 / E2E / 回归"]
    S4 --> S5
```

### 8.3 关键路径与决策前置

- **关键路径**：S0 → S2 → S3 → S4(合并 S3) → S5；S1 可与之并行，不在关键路径上。
- **决策前置（阻塞全部）**：D3（存量默认创作态）决定 B2 回填条件；D2（旧版本处置）决定 4.5；D6（上传自动上架）决定 W07 改造方向；D1（字段命名）决定 S2 的 DDL。**建议 S0 一次性拍完，不要边做边定**（`scope-freeze-and-rollout.md:117-125` 已有「两个口径已定，别再来回改」的教训）。
- **可并行**：S1（纯逻辑 + 路由层）与 S2（纯存储层 + 脚本）文件集合基本不重叠；S3/S4 因共享 `apps/api/app/projects/asset_routes.py` 与 `html_service.py`，只能分批合并，不能真并行。
- **可独立验收**：每步都有自己的测试编号（见 8.1 第 5 列），任一步不绿不进下一步。

---

## 九、风险与回退

### 9.1 会连锁炸的点

| # | 风险点 | 证据 | 后果 | 回退方式 |
|---|---|---|---|---|
| K1 | **积分账本**：`html/generate` 在 `generation_charge` 里扣费（`projects/routes.py:99`），与「生成几次」绑定，不与「提交几次」绑定 | `projects/routes.py:99`；`open-decisions-and-budget.md:100` 两套预留；**【真实库只读实测·2026-11-06】`media_jobs` 6 条 `succeeded`、`model_calls` 15 行（10-03 / 10-08 真实供应商调用），而 `usage_entries` / `usage_committed` / `usage_reservations` 均 0 行，无法把生成与扣费归因** | 引入草稿后，学生反复迭代仍每次扣费；若「草稿不扣费」则要在 `generation_charge` 前插判定，会碰 `usage/credits.py` 的预留 id 与 `usage_entries` 流水；**且真实库账本全空，任何扣费行为都无法用真实库验证，只能用合成库**（7.5）；D5 未定前不得改 | 不改扣费链路，草稿照常扣费（推荐，见 D5）；回退 = 恢复 `generation_charge` 调用位置 |
| K2 | **分享链路**：`share_is_publishable` 是唯一闸门，且 `share_links` 表无版本列 | `sharing/routes.py:28,89,113,118`；`migrate_sqlite_to_postgres.py:33`；**【真实库只读实测·2026-11-06】`share_links` 0 行，迁移期无存量链接需撤销 / 迁移** | 状态改了但漏改任一处 → 草稿外泄（B5）；链接不冻结版本 → 公开页内容随新版本变化；真实库无链接也意味着该链路在真实数据上从未跑过（7.5） | 逐次复核保持；新增 `version_id` 列可 `drop column` 回退；已发链接批量 `revoke_all_for_asset`（`asset_routes.py:324` 已有）；V6 / V7 反向验证仍须保留以防未来 |
| K3 | **作业版本快照 `homework_submissions.asset_version`**：已存在且被读写（附录 C） | `learning.py:52-55,68,92,221`；`learning_routes.py:74-113,139` | `version_at_submission` 取「当前工作副本」（`:83`），引入草稿后可能把未审草稿记成提交版本；批改页链接指向当前 asset（`teacher/courses/[id]/page.tsx:319`） | 保留旧列不动，新增取版本逻辑走 `reviewed_version_id`；回退 = 恢复 `live_asset_version` 原实现 |
| K4 | **生成媒体直链** | `media/files.py:57-78,90-100` | 独立于 `/works/*`，漏改即草稿图片对外可读（B4） | 谓词统一到 `is_published`，回退只需改 `:76` 一行 |
| K5 | **迁移脚本列清单** | `scripts/migrate_sqlite_to_postgres.py:24,32,46-56` | 新列不写进 `TABLES` 就永远不进 PG；且**现状已滞后**（`creative_assets` 只列 10 列，连 `version_id`/`deleted_at`/`origin` 都没列） | 同步元组；回退 = 还原元组（PG 侧靠列 default 兜底） |
| K6 | **列对齐守卫测试** | `test_postgres_storage_columns.py:85-113`（`assert expected == 25` 等 6 条断言） | `CreativeAsset` 加字段必然全红，若「顺手改断言」而不改实现，会掩盖位置映射错位 | 逐条更新断言并保留位置映射断言（`:112` `asset.version_id`）；回退 = 还原 dataclass 与三处 SQL |
| K7 | **`_persist` 全删全插覆盖审核结果** | `html_service.py:58-64,167-172` | 学生一次 generate 就把教师写好的 `review_state` 用内存旧对象覆盖 → 已发布作品变回草稿 | 4.4 Step 3 增量 upsert / 排除审核列；回退 = 恢复全删全插（但会丢审核态，须先备份） |
| K8 | **版本主键 `len+1`** | `versioning.py:28` | 一旦支持旧版本下架/删除，新 id 与残留行撞主键 | uuid 化；回退 = 恢复旧生成式（但已写入的 uuid 行不兼容，须保留兼容读取） |
| K9 | **PG 路径无自动化覆盖** | `scope-freeze-and-rollout.md:150,310`；`tests/unit/test_postgres_html_workspace.py:19` 为桩测 | 双份 DDL 写错在 CI 上看不出来（4 skip 里 2 个是 `POSTGRES_INTEGRATION_URL`） | 补 fake-psycopg 守卫（U5、V18）；真 PG 集成测试属 `open-decisions-and-budget.md:136` V4，需单独排预算 |
| K10 | **真实库无教师账号 / 班级体系** | 【真实库只读实测·2026-11-06】`platform_admin` 2 + `student` 60，**无 `teacher` / `organization_admin`**；`classrooms` / `classroom_memberships` / `classroom_teacher_assignments` 均 0 行；30 个学生带悬挂 `class_id='class-001'`（该班级不存在）。上游记录见 `open-decisions-and-budget.md:13,31,32` | 「教师审核队列」与「按任教班级过滤」（R05 的 `can_manage_work`、R45 / R56 / R57）在真实数据上**从未跑过**；E1–E5 无法用真实账号跑，夹具结果易被误当成验收通过；若引入班级维度，悬挂 `class_id` 会造出指向不存在班级的记录 | 验收记录写明用的是夹具还是真实账号（7.5）；D8 不引入班级维度；补验前置＝人工开 `teacher` 账号并建任教关系（`open-decisions-and-budget.md:139` V7） |
| K11 | **`share_links.project_id` 实际存 asset_id** | `sharing/routes.py:53` 传 `asset.asset_id`；`:70`、`:85`、`:112` 用 `link.project_id` 当 asset_id | 加版本列时容易按字面误解成 `project_id` 而关联错 | 本次不改字段名，只在设计里注明；回退无影响 |
| K12 | **Agent / 媒体作品无版本实体** | `agents/student_routes.py:101-103`（Grep 阴性复核）；W04/W05 不带 `version_id` | 若版本审核只覆盖 `HtmlWorkspaceService` 路径，这几类作品的「已审核版本」永远为空，展示/分享/作业判定会误判 | 按 5.5「文件即唯一版本」兜底；回退 = `reviewed_version_id` 留空走原逻辑 |
| K13 | **`catalog.get()` 是全局闸门** | `catalog.py:213-226` 注释明确「一处拦截让下游全部 404」 | 若把创作态过滤误放在 `get()`，作者自己也看不到草稿，学生端全空 | 创作态过滤只放 `list_for_review` / `is_published`（3.6），`get()` 只拦软删 |
| K14 | **版本表全空：`html_versions` / `html_projects` 均 0 行** | 【真实库只读实测·2026-11-06】50 件 `creative_assets` 对应 0 条版本记录；`html_service.py:41-44,146-149` 只有建表、无 alter 分支 | 4.2「版本为真相源」对存量无可校验对象；B3 / B4 在真实库是 0 行空操作；`reviewed_version()` 的 title 兜底必然 404（`asset_routes.py:548-551`）；若脚本为「补齐」而批量造假版本行，会造出 50 条无法回溯的伪版本 | 按 5.3.1 / 5.5：50 件 `reviewed_version_id` 全部留空、「文件即唯一版本」、**不 `INSERT` 任何版本行**；迁移前后版本表行数均须为 0（B5⑤、V19 / V20）；回退 = 只回滚新增列，版本表保持空 |
| K15 | **真实库业务表与账本 / 分享 / 班级体系整体脱节** | 【真实库只读实测·2026-11-06】`media_jobs` 6 条 `succeeded`、`model_calls` 15 行、`share_links` 0 行、班级三表 0 行、30 个悬挂 `class_id`；`usage_entries` / `usage_committed` / `usage_reservations` 0 行 | 无法用真实库验证「生成→扣费」「审核→分享」「班级→任教过滤」任一条链路；若拿真实库跑 E2E 并报「通过」，结论不可信 | 全部改用合成库 / 夹具，真实账号链路单列验收（7.5、`scope-freeze-and-rollout.md:312`）；不在本次立项夹带账本 / 班级治理改动 |

### 9.2 分步回退

| 阶段 | 回退动作 | 数据影响 |
|---|---|---|
| S1（状态机） | 还原 `catalog.review` 与三个入口；审计动作保留不删 | 无数据变更（纯逻辑） |
| S2（加列/回填） | 按 5.3 B1–B4 的逆序执行回退脚本（`where <批次标记>`），再 `drop column`；**先恢复 B0 备份再回退代码** | 新增列删除；存量 `review_state` / `version_id` 从未被改写（B2–B4 只写新列） |
| S3（读取点） | 还原谓词为原 `approved` 判定；前端还原控件 | 无数据变更 |
| S4（版本） | 保留 `reviewed_version_id` 列但停用读取；`html_versions` 审核列停用；`projects/routes.py` 恢复「每次生成新建 asset」 | 已写入的版本行保留可回溯，不删数据 |
| S5（验收） | 不适用 | — |

> 【设计推断】回退的硬前提：**B2–B4 绝不改写 `review_state`、`version_id`、`deleted_at` 等既有列**，只写本次新增列。这样即使回退失败，老逻辑仍能按原字段工作（与 `usage/service.py:210-213` 的「老行保持空串」同一思路）。
>
> 【真实库只读实测·2026-11-06】在真实库形态（50 件 asset、`html_versions` / `html_projects` 均 0 行）上，S2 的 B3 / B4 是 0 行空操作，**回退时同样不应产生任何版本行的删除或新增**；回退校验必须包含「`html_versions` / `html_projects` 行数仍为 0」。B0 备份在真实库上尤其必要：`var/platform.db` 是唯一主库，且 `share_links` 0 行、`media_jobs` 6 条 `succeeded`、`model_calls` 15 行等数据没有其他副本可用来比对恢复结果（备份链路本身的既有缺口见 `scope-freeze-and-rollout.md:169-181`）。

---

## 十、待拍板项（需海鸥决策，本文不替他决定）

> 格式对齐 `docs/plans/2026-11-06-open-decisions-and-budget.md:50-79,112-117`：给选项、给推荐、给理由、**不拍板**。每条标注影响面与不定的后果。

### D1｜创作态字段命名与 `review_state` 是否改名

| 选项 | 做法 | 影响 |
|---|---|---|
| A（推荐） | 新增 `work_state`（`draft/submitted`），保留 `review_state` 原名与三值 | 12 处 `approved` 判定语义不变，改动面最小 |
| B | 把 `review_state` 改名为 `publish_state`，单字段扩成 5 值 | 语义更「干净」，但 `catalog.py` 双份 DDL、`asset_payload`、`api-client.ts`、E2E 夹具全要改，且与课程 `review_status`（`courses/routes.py:146`）易混 |

**推荐 A**：与 `courses/catalog.py:120`（`review_status` + `published` 两字段）和 `catalog.py:78-82`（`origin` 与 `is_example` 刻意拆开）的既有风格一致。**不定则 S2 的 DDL 无法开工。**

### D2｜旧版本默认下架还是保留可见

| 选项 | 后果 |
|---|---|
| A（推荐） | 新版本通过后，旧 `approved` 版本标 `superseded` 下架，但内容保留可回溯；`list_showcase` 同项目只 1 张卡 |
| B | 旧版本保留可见，展示墙出现同项目多张卡 |

**推荐 A**：直接解决问题 B（「审核队列堆同一作品多个副本」），且与 `courses/catalog.py:363-378` 「学生读冻结版本」的口径一致。**不定则 4.5 与 V12 无法写。**

### D3｜存量作品默认算「已提交」还是「草稿」

【真实库只读实测·2026-11-06】这 50 件是 `creative_assets` 的**全部**存量，且 `html_versions` / `html_projects` 均 0 行——它们**没有任何版本记录可辅助判断「是否交过」**。实测未给 `review_state` 分布，因此只能按「保守保持现状可见性」处理，不能靠数据推断。

| 选项 | 后果 |
|---|---|
| A（推荐，保守） | 50 件存量全部回填为 `submitted`、`reviewed_version_id` 全部留空（无版本实体），`review_state` 原样保留 → 改造前后可见性完全一致，展示墙不消失 |
| B | 只有 `approved` 回填 `submitted`，`pending`/`rejected` 回填 `draft` → 现有待审队列会**突然清空**，老师会以为作品丢了 |
| C | 全部回填 `draft` → 展示墙当场空掉 |

**推荐 A**：【上游记录·需人工核实】`scope-freeze-and-rollout.md:36` 记录展示墙有 34 件 `is_example=1 且 approved` 在正常服务，B/C 会造成可见的线上回退；`scope-freeze-and-rollout.md:119-121` 也确立了「非法筛选值不静默隐藏作品」的保守口径。叠加【真实库只读实测】「版本表 0 行」，B/C 还会让 50 件无版本作品同时被判为草稿，双重不可见。**不定则 B2 回填条件无法确定，S2 阻塞。**

### D4｜「上传时自动上架」（W07）保留还是取消

| 选项 | 后果 |
|---|---|
| A（推荐） | 保留能力，但改为服务端 `POST /works/upload` 的显式 `publishAsExample` 参数，一次事务内 create→submit→approve；前端 `admin/assets/page.tsx:115` 的二次调用删除 |
| B | 取消自动上架，上传一律进草稿，管理员再去作品管理里手动审核 |

**推荐 A**：保住现有运营效率（`:147` 的勾选框是现有功能），同时消除「两次 HTTP 中间失败留 `pending` 孤儿」（`:113-118`）与 B1 绕过。**不定则 W07 改造方向未定，S1 阻塞。**

### D5｜草稿是否占位扣积分

| 选项 | 后果 |
|---|---|
| A（推荐） | **照常扣费，不改扣费链路**：`generation_charge`（`projects/routes.py:99`）在生成时扣，与创作态无关；「草稿」只是提交与否的标记，不是免费重试 |
| B | 草稿不扣、提交才扣 → 要改 `usage/credits.py` 的预留时机、`usage_entries` 流水与 `generation_charge` 位置，会碰 `open-decisions-and-budget.md:100` 指出的两套预留（`text-` / `text-credit-`），且「生成了模型已消耗成本」在商业上不成立 |

**推荐 A**：K1 显示扣费与「生成次数」绑定，且 `open-decisions-and-budget.md:135` 明确「内部积分不是真实成本」、真实成本需单独核算；本次立项不应夹带账本改造。【真实库只读实测·2026-11-06】`media_jobs` 6 条 `succeeded`、`model_calls` 15 行而 `usage_entries` / `usage_committed` / `usage_reservations` 均 0 行——**选 B 的扣费时机改动无法用真实库验证**，只能用合成库（7.5），这进一步压低了本次动扣费链路的收益。**不定则「生成即草稿」会不会被当成免费重刷，产品口径不清。**

### D6｜草稿能否被分享 / 挂作业 / 点赞评论

| 选项 | 后果 |
|---|---|
| A（推荐） | 一律不允许：分享 409（R25）、作业下拉过滤（R62）、互动 403（R18） |
| B | 允许挂作业（教学上「交半成品请老师看」有场景），但分享/互动仍禁止 |

**推荐 A**：范围收敛，先堵住所有外泄路径；B 会要求 `checked_asset`（`learning_routes.py:60-72`）与 `submitHomework` 增加例外分支，与「学生还在改的东西被老师看到」的问题 A 直接冲突。**不定则 R18/R25/R38/R62 的过滤规则无法定。**

### D7｜软删恢复后回到哪个创作态 / 已发布作品能否删除

| 选项 | 后果 |
|---|---|
| A（推荐） | 恢复后保持原创作态（软删不改状态，`catalog.py:296-317` 只写 `deleted_at`）；已发布作品允许删除，删除即撤销全部分享（`asset_routes.py:324` 已有） |
| B | 恢复后一律回草稿，需重新提交 |

**推荐 A**：与现有 `restore` 语义（`:310` 注释「Bring a trashed work back」、`:331` 「original listings」）一致。**不定则 I9/V9 用例写不出。**

### D8｜版本审核的粒度与「按学期档案隔离」是否顺势引入

| 选项 | 后果 |
|---|---|
| A（推荐） | 本次只做「版本作为审核/快照实体」，**不引入**班级/学期维度；`reviewed_version_id` 挂在 asset 上 |
| B | 顺带加 `class_id` / 学期快照 |

**推荐 A**：`scope-freeze-and-rollout.md:53-58` 已明确撤销「转班授权快照」，判定为「需求变更而非补漏」；【真实库只读实测·2026-11-06】`classrooms` / `classroom_memberships` / `classroom_teacher_assignments` **均 0 行**，却有 30 个学生带悬挂 `class_id='class-001'`（该班级不存在），且**无 `teacher` / `organization_admin` 账号**。此刻引入班级 / 学期维度，等于在没有任何班级实体与任教关系的数据上建过滤，会把另一个未决问题（悬挂引用怎么处置，`open-decisions-and-budget.md:32,77`）拖进来，且**在真实库上完全无法验收**（7.5）。**不定则容易在评审时被拉回已下线范围。**

### 需要海鸥一次性回答的清单（汇总）

1. D1 选 A 还是 B（字段命名）
2. D2 选 A 还是 B（旧版本下架）
3. D3 选 A / B / C（存量默认态）—— **最关键，直接决定展示墙会不会空**
4. D4 选 A 还是 B（上传自动上架）
5. D5 选 A 还是 B（草稿扣不扣积分）
6. D6 选 A 还是 B（草稿能否挂作业）
7. D7 选 A 还是 B（恢复态 / 已发布能否删）
8. D8 选 A 还是 B（是否引入学期维度）
9. **底账口径确认**：`scope-freeze-and-rollout.md:108` 的「上传时自动上架」，本轮静态核查定位为 `admin/assets/page.tsx:115` 的前端二次审核调用（后端 6 处 `create` 一律 `pending`），请确认与调研时所指是否一致（0.4.2 与附录 C2，需人工核实）
10. **回填触发方式**：一次性脚本 + 人工触发，还是随启动自动跑（5.3 末段；对齐 `open-decisions-and-budget.md:76` 的「启动时自动改生产账目需明确解禁」）。【真实库只读实测·2026-11-06】真实库 `html_versions` / `html_projects` 均 0 行，B3 / B4 是空操作，但 B2 会改 50 件 asset 的业务可见性，仍属「改生产数据」，不建议随启动自动跑
11. **真实账号验收是否排期**：【真实库只读实测·2026-11-06】真实库无 `teacher` / `organization_admin`、班级三表 0 行、30 个悬挂 `class_id`。7.5 的「教师审核队列 / 按任教班级过滤」只能靠人工开户 + 建任教关系补验；是否现在就排这一步（含 D8 与悬挂引用的处置），需海鸥定

---

## 附录 A｜读取点 / 写入点索引

| 类别 | 编号 | 数量 |
|---|---|---|
| 创建写入入口 | W01–W06 | 6 |
| 审核写入入口 | W07（上传自动上架）/ W08（单条）/ W09（批量） | 3 |
| 后端 HTTP 端点读取点 | R01–R23 | 23 |
| 后端其它模块读取点 | R24–R42 | 19 |
| Catalog 内部方法 | R43–R52 | 10 |
| 前端读取点 | R53–R68 | 16 |
| **读取点合计** | **R01–R68** | **68** |
| 明确排除项（已核查不受影响） | X01–X06 | 6 |
| 状态迁移 | M1–M7 / N1–N6 | 7 / 6 |
| 验收用例 | U1–U9 / I1–I10 / E1–E6 / V1–V21 | 9 / 10 / 6 / 21 |
| 工期小步 | S0–S5 | 6 |
| 风险 | K1–K15 | 15 |
| 待拍板 | D1–D8 + 3 条口径确认 | 11 |

**最容易被漏掉的读取点（重点提醒）**：

1. **`apps/api/app/media/files.py:76`**（R29）——生成媒体直链 `/generated-assets/{path}`，完全不经过 `/works/*` 的 `checked_work`，是唯一一个「在别的模块里独立复制了一份 `approved` 判定」的点。
2. **`apps/web/app/admin/assets/page.tsx:115`**（W07/R58）——「上传时自动上架」不在后端、在前端，且是**一次上传 + 一次审核**两次 HTTP；只查后端写入口会完全找不到它。
3. **`apps/web/app/projects/page.tsx:8`**（R61）——「审核中」统计写成 `reviewState !== "approved"`，把 `rejected` 也算进去；改造时若只改后端不过一遍前端统计，会出现数字对不上。
4. **`apps/api/app/courses/learning_routes.py:74-113`**（R39–R41）——作业版本快照不在 `projects/` 而在 `courses/`，且 `asset_version` 列**已经存在**（与范围冻结文档口径不一致，见附录 C）。
5. **`scripts/migrate_sqlite_to_postgres.py:24,32`**（K5）与 **`test_postgres_storage_columns.py:103`**（K6）——一个迁移脚本的列白名单、一个硬编码 `== 25` 的守卫，都不在运行时读取链路里，但加列后必然连锁。
6. **`catalog.py:213-226` `get()`**（R43/K13）——所有下游的总闸门，若把创作态过滤误放这里，作者自己也看不到草稿。

## 附录 B｜主要证据索引（文件 : 行 / 符号）

| 文件 | 关键位置 |
|---|---|
| `apps/api/app/projects/catalog.py` | `:49-85` `CreativeAsset`；`:59` `review_state`；`:72` `version_id`；`:111-145` SQLite 建表/迁移/回填；`:147-165` `_backfill_upload_origin`；`:167-205` `_load_storage`/`_persist`；`:207-211` `create`；`:213-226` `get`；`:228-229` `list_for_owner`；`:231-249` `list_for_review`；`:251-258` `list_showcase`；`:260-270` `list_deleted`/`list_expired`；`:272-277` `review`；`:279-294` `update_metadata`；`:296-325` soft_delete/restore/delete；`:328-437` PG 版（`:340-348` 建表、`:349-363` alter、`:382-393` `_row_to_asset`、`:395-407` `_persist`） |
| `apps/api/app/projects/asset_routes.py` | `:35-37` `ReviewAssetRequest`；`:55-58` `BatchReviewRequest`；`:105-114` `can_manage_work`/`checked_work`；`:116-120` create；`:122-176` upload；`:178-180` mine；`:182-191` review list；`:193-204` showcase；`:209-214` trash；`:216-225` 单条 review；`:227-256` metadata；`:258-309` media；`:311-365` delete/restore/purge；`:367-392` download；`:394-408` shares；`:410-427` batch；`:429-521` interactions/deployments；`:523-531` get；`:536-551` `reviewed_version`；`:554-581` payload |
| `apps/api/app/projects/versioning.py` | `:10-15` `HtmlVersion`；`:18-23` `HtmlProject`；`:26-35` `create_version`（`:28` 主键）；`:38-60` restore/current/download |
| `apps/api/app/projects/html_service.py` | `:41-44` SQLite 建表（`:44` 6 列）；`:46-56` `_load_storage`；`:58-64` `_persist` 全删全插；`:80-112` `_generate`；`:114-135` get/list/restore；`:138-181` PG 版（`:148` 建表、`:167-172` `_persist`） |
| `apps/api/app/projects/routes.py` | `:45-88` 项目/版本/下载端点；`:90-154` `generate_html`（`:99` `generation_charge`、`:128-141` `asset_catalog.create`） |
| `apps/api/app/sharing/routes.py` | `:26-28` `share_is_publishable`；`:37-56` create；`:58-77` revoke；`:79-103` public；`:105-125` public media |
| `apps/api/app/media/files.py` | `:57-78` `authorized_file`（`:76` approved 判定）；`:90-100` 路由 |
| `apps/api/app/media/routes.py` / `worker.py` | `:303-319` / `:114-131` create |
| `apps/api/app/agents/student_routes.py` | `:99-105` create（无版本实体） |
| `apps/api/app/courses/learning.py` | `:52-55` 建表+alter；`:68-70` load；`:92-98` submit；`:213-222` `submission_payload`；`:122-206` PG 版 |
| `apps/api/app/courses/learning_routes.py` | `:60-72` `checked_asset`；`:74-89` `live_asset_version`/`version_at_submission`；`:91-113` `current_versions_for`；`:132-140` submit |
| `apps/api/app/courses/catalog.py` | `:120` `review_status default 'draft'`；`:127-138` `course_versions`；`:290` `cv-{uuid}`；`:363-378` `list_for_class` 存量兜底 |
| `apps/api/app/usage/service.py` | `:201-216` SQLite 迁移（`:210-213` 注释、`:214-216` pragma+alter）；`:849-858` PG 迁移 |
| `scripts/migrate_sqlite_to_postgres.py` | `:15-39` `TABLES`（`:24`、`:32`）；`:42-56` `copy_rows` |
| `apps/api/tests/projects/test_postgres_storage_columns.py` | `:85-113` 列对齐守卫（`:103` `assert expected == 25`） |
| `apps/web/src/api-client.ts` | `:248` `CreativeWork`；`:254` `createWork`；`:267-272` 审核/列表函数；`:502` `HomeworkSubmission` |
| `docs/plans/2026-11-05-scope-freeze-and-rollout.md` | `:36` 34 件示例；`:53-58` 撤销转班快照；`:108-115` 两项估算与「单独出设计」；`:127-132` 明确不做；`:136-142` 作业版本「已知缺口」；`:150` PG 无覆盖 |
| `docs/plans/2026-11-06-open-decisions-and-budget.md` | `:5` 口径声明；`:13,31` 无 teacher 账号；`:17-19` 账本三表 0 行；`:26` 50 件；`:32` 悬挂 `class_id`；`:76` 启动自动改账需解禁；`:133-139` 真实供应商 / 真实账号验收清单；`:168` 指向本文 |
| **真实库只读实测（2026-11-06 13:30 CST，主理人转交，本轮未连库未复跑）** | `creative_assets` 50；`html_versions` 0；`html_projects` 0；`classrooms` / `classroom_memberships` / `classroom_teacher_assignments` 均 0；角色 `platform_admin` 2 + `student` 60（无 teacher / organization_admin）；30 个悬挂 `class_id='class-001'`；`share_links` 0；`media_jobs` 6（全 succeeded）；`model_calls` 15（10-03 / 10-08）。**集中用于 0.4.1、5.3.1、5.4、5.5、7.5、K1/K2/K10/K14/K15、D3/D5/D8** |

## 附录 C｜本轮核实发现的「与上游底账 / 文档不一致」之处（需人工核实）

| # | 事项 | 上游/底账口径 | 本轮静态核查结果 | 证据 | 建议 |
|---|---|---|---|---|---|
| C1 | **作业版本快照已落地** | `scope-freeze-and-rollout.md:136-142` 把「作业关联作品只记 `assetId`、不记作品版本」列为**已知缺口**，并给出「最小补齐方案：再加一列 `asset_version`」 | **`homework_submissions.asset_version` 列已存在且被完整读写**：SQLite 建表后 `pragma table_info` + 条件 alter（`learning.py:52-55`），`HomeworkSubmission` 数据类有该字段（`:38`），`submit_homework` 有参数（`:92`），`_load`（`:68`）、`submission_payload`（`:213-222`）输出 `assetVersion`/`assetOutdated`，PG 版同构（`:132-134,166,174,180,190-193`）；`learning_routes.py:74-113,139` 有 `live_asset_version` / `version_at_submission` / `current_versions_for` 完整链路；前端 `api-client.ts:502` 与 `teacher/courses/[id]/page.tsx:319` 已消费。**范围冻结文档的「已知缺口 1」已滞后于代码** | `learning.py:52-55,221`；`learning_routes.py:83,139`；`api-client.ts:502` | 本文按「已落地」设计（4.6、K3）；该文档订正属文档治理范畴，本轮**未修改**（铁律 1）。请 doc 侧核实后处理 |
| C2 | **「上传时自动上架」的位置** | `scope-freeze-and-rollout.md:108` 列为「三个可写审核入口」之一，表述易理解为后端写入 | 后端 6 处 `create` 全部默认 `pending`（`catalog.py:207-208`、`:59`），Grep 复核 `approved` 在 asset 写入路径无命中；**实际是前端** `admin/assets/page.tsx:115` 上传后自动调 `reviewWork(..., "approved", true)`，配合 `:147` 勾选框 | `asset_routes.py:120,149`；`projects/routes.py:128-141`；`admin/assets/page.tsx:115,147` | 本文按 W07 处理；若调研原意是「后端 create 即 approved」，请人工核实原意（见 2.2.2 注） |
| C3 | **`list_expired` 无调用点** | 上游文档未提及 | `catalog.py:266` 定义、`:429-431` PG 覆写；代码侧全仓 Grep **3 处命中、零调用方**（本文提及不计；收尾已按全仓覆盖所有 app 子目录重新复核，结论仍成立） | `catalog.py:266,429,431` | 列为 R47 死方法；本次改造仍需检查，但不需要为其写行为用例 |
| C4 | **前端 `CreativeWork` 缺 `versionId`** | 上游未提及 | 后端 `asset_payload` 输出 `versionId`（`asset_routes.py:562`），前端 `CreativeWork`（`api-client.ts:248`）**未声明**；Grep 复核 `versionId|version_id|version` 于该文件只命中 `HtmlGeneration`（`:18`）与课程版本（`:487-491`） | `asset_routes.py:562`；`api-client.ts:248` | 列入 R68 / 6.3 契约补齐 |
| C5 | **迁移脚本列清单已滞后于现有 schema** | 上游未提及 | `migrate_sqlite_to_postgres.py:24` 的 `creative_assets` 列元组只有 10 列，连 `version_id` / `deleted_at` / `origin` 都未列；`:32` `html_versions` 6 列。加新列前这份清单本身就已不完整 | `scripts/migrate_sqlite_to_postgres.py:24,32,46-56` | 列入 K5 / 5.6；本次一并同步，但「补齐既有缺列」是否算本次范围需确认 |
| C6 | **`html_versions` 无任何 alter 迁移分支** | 底账只说「`html_versions` 只有 6 列、无审核字段」 | `html_service.py:41-44`（SQLite）与 `:146-149`（PG）**只有 `create table if not exists`，没有 `pragma table_info` / `alter` 分支**；这是本次第一次给它加列，需新建迁移逻辑（不能只改 `catalog.py` 的字典） | `html_service.py:41-44,146-149` | 列入 5.2 硬约束 |
| C7 | **真实库 `html_versions` / `html_projects` 均 0 行**（主理人本轮追加的上游信息） | 底账只给「`html_versions` 只有 6 列、无审核字段」与「50 件 asset」，未给版本表行数；`scope-freeze-and-rollout.md:36` 也只提 34 件示例 | 【真实库只读实测·2026-11-06，主理人转交，本轮未复跑】50 件 asset 对应 **0 条版本记录**，「没有版本可对」是 100% 实际情况而非理论风险；另 `classrooms` / `classroom_memberships` / `classroom_teacher_assignments` 均 0 行、无 `teacher` / `organization_admin` 账号、30 个悬挂 `class_id='class-001'`、`share_links` 0 行、`media_jobs` 6 条 `succeeded`、`model_calls` 15 行而账本 0 行 | 0.4.1 全表 | 已据此重写 5.3（新增 5.3.1「极端情况」）、5.4 / 5.5、7.5、K1 / K2 / K10 / K14 / K15、D3 / D5 / D8；**回填不得造版本行**，验收须区分合成库与真实库 |

> 以上 C1–C6 均为【静态核查】结论，带路径与行号；C7 与文中 0.4.1 为【真实库只读实测·2026-11-06】（主理人转交，**本轮未连库、未复跑**），与静态推断严格分列。涉及「上游记录」的部分已单独标注。本轮**未复跑测试、未连库**，请人工核实后再作为开发依据。

---

> **本文为待评审设计提案，不得作为开发依据。**
> 本轮只创建了本文件，未修改任何现有文件（含文档、日志、代码），未 `git add` / `commit` / `checkout`，未启动服务，未写 `var/platform.db`。文中 0.4.1 的真实库实测数字由主理人转交（2026-11-06 13:30 CST 只读查询），本轮未连库、未复跑，与静态推断严格分列；`intent.py` / `infer_capability` 的事实纠错不涉及本文（Grep 复核本文未引用该结论），但阴性判断的检索范围口径已按主理人提醒在 0.2 补记。
