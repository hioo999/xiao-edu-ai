# 待拍板决策与真实供应商验收预算（2026-11-06）

> **状态**：已拍板（2026-11-06 海鸥确认）— D2 选 A、F7 选 A+手动+暂留、死信重放不免费重扣、3D 不恢复、imported 先定用途、compose 缺失 HTML 待产品确认
> **最后核对**：2026-11-06
> **说明**：本文只摆取舍、列证据、列预算，**不改任何代码、不动真实库**。D2（生成请求幂等）与 F7（期初账本）在「存量学生怎么处理」定下来之前一律不实施。所有数字分「实测」与「静态核查」标注，没有复跑的一律写明。

## 评审结论（2026-11-06 已拍板）

| 决策 | 结论 | 备注 |
|---|---|---|
| D2 生成请求幂等 | **A**：客户端 `Idempotency-Key`，服务端按 `(user_id, path, key)` 派生稳定 reservation_id；第一版只覆盖同步文本/Agent 生成；重复返回 200+首笔结果 | 1–2 人日；媒体任务用 job_id 单独处理 |
| F7 期初账本·存量 60 学生 | **A + 手动触发回填 + 悬挂 class_id 暂留** | 60 人补 `grant(100)`，`balance` 仍 100、`累计发放` 变 6000；回填管理员后台点一次，不随启动自动跑；30 个悬挂 `class_id` 不动；3 条孤儿额度清理等点头 |
| 死信重放 | **不免费，重排重新预扣** | 与 D5 草稿照常扣费逻辑一致；碰计费口径，随 F7/D5 一起定 |
| 3D 首页 | **不恢复** | 11-05 已按范围收敛删除；非当前闭环缺口 |
| imported/299 素材 | **先定用途** | 是 A 课程矩阵素材就接展示页，否则迁出仓库减重 |
| compose 缺失 HTML | **待产品确认**（要就补文件对齐挂载，不要就移除挂载） | 见第六节，第 77–78 行挂载路径本地不存在 |
| 真实供应商/PG/Redis/压测 | 小规模 smoke 先行（V1+V2 各一次最小任务） | 单价/规格/规模待海鸥按采购价填，不编造；不得靠 MockTransport 顶替 |

## 一、本轮真实库只读核查结果

命令口径：`sqlite3.connect("file:var/platform.db?mode=ro", uri=True)`，全程只读，查询后 `var/platform.db-wal` / `-shm` 均为 0 个，库文件未被写入。时间 2026-11-06 13:30 CST。

| 项 | 实测值 | 说明 |
|---|---|---|
| `platform_users` | 62 行 | `platform_admin` 2、`student` 60，**`teacher` 与 `organization_admin` 均为 0 行** |
| `usage_limits` | 63 行 | 61 条 `student/credits`（全部 amount=100）、2 条 `student/image`（amount=3） |
| 学生与额度交集 | 60 人 | 60 个学生全部有 100 积分额度，覆盖率 100% |
| 孤儿额度 | 3 条 | `s/credits/100`、`student-u001/image/3`、`u-001/image/3`，`scope_id` 在 `platform_users` 里不存在，属测试残留 |
| `usage_entries` | **0 行** | 账本流水全空 |
| `usage_committed` | **0 行** | 已消耗累计全空 |
| `usage_reservations` | **0 行** | 无在途预留 |
| `opening_gap`（抽样 3 人） | **全部 0** | `limit=100, committed=0, entries_net=0 → gap=0, balance=100, 流水行数=0` |
| `classrooms` | **0 行** | 但 30 个学生带 `class_id='class-001'`，该班级在表里不存在 |
| `classroom_memberships` / `classroom_teacher_assignments` | 0 / 0 行 | 成员与任教关系在真实库里一条都没有 |
| `model_providers` | 2 行 | `platform-deepseek-text`（text / deepseek-chat）、`platform-doubao-image`（image / 豆包 Seedream），均 `enabled=1` |
| `model_calls` | 15 行 | 2026-10-03：5 成功 3 失败；2026-10-08：7 成功。属真实供应商调用记录，但发生在账本接入前，无法归因到扣费 |
| `media_jobs` | 6 行 | 全部 `succeeded` |
| `creative_assets` | 50 件 | 与 11-05 记录一致 |
| `learning_events` | 0 行 | 学习事件仍为空 |

### 顺带发现的三条（此前文档没写）

1. **真实库里没有教师账号**。角色只有 2 个平台管理员 + 60 个学生。所以「教师端管理学生及作品、看课件讲课」这条主线在真实数据上从未跑过，已通过的验证全部来自临时库与 E2E 夹具。
2. **30 个学生的 `class_id` 是悬挂引用**。`classrooms` 表 0 行，`class-001` 不存在。A2「存量 `class_id` 回填成成员记录」在真实库里没有可回填的目标班级，直接回填会造出 30 条指向不存在班级的成员记录。
3. **60 个学生有 100 积分额度，但一条流水都没有**。学生端看到的是「余额 100 / 最近 10 条流水：空」。

## 二、必须先订正的一处文档错误

`docs/plans/2026-11-05-scope-freeze-and-rollout.md:152-156`「已知缺口 4」写：

> 启动兜底写 100 积分不写账本，导致 `ledger_invariant()` 的期初缺口因此长期非 0。

**实测不成立**。`main.py:109-112` 调的 `set_limit()` 只写 `usage_limits`（额度上限，`service.py` SQLite 版直接覆盖 `_limits[key]`），不碰 `usage_committed`（已消耗）。而 `ledger_invariant()`（`service.py:715-732`）算的是 `committed − entries_net`，其中 `OPENING_KINDS = ("charge", "refund", "opening")`，**`grant` 不参与**。两表都空时，缺口恒为 0。抽样 3 个学生全部 gap=0，全库 0/0 也推出 gap=0。

真正的问题是另外两条，比「缺口非 0」更麻烦：

- **发放口径分裂**。`routes.py:112-117` 的 `credit_record()` 里 `granted = record["limit"]`，是从额度表读的；流水从 `usage_entries` 读。同一屏上「已发放」和「流水明细」是两套互不相干的数据源，做成本归因或对账时会打架。
- **人工补期初这条路当前走不通**。`routes.py:424-426` 的 `POST /usage/entries/opening-balance` 在 `gap == 0` 时直接返回 409「无需结转：账目与流水已经一致」。文档写的「保留现状，靠人工补期初」在真实库上会被这个 409 挡住。

这一条要在动手改 F7 之前先纠正，否则按错误前提选方案。

## 三、决策一：F7 期初账本与存量学生（需海鸥拍板）

### 现状代码事实（静态核查）

| 位置 | 行为 |
|---|---|
| `main.py:109-112` | 仅当 `usage_ledger is None` 时，对未配置额度的学生 `set_limit("student", id, "credits", 100)`，不写流水 |
| `usage/service.py:286` | `grant()` 是**累加**额度：`on conflict ... do update set amount = usage_limits.amount + excluded.amount` |
| `usage/service.py:293-326` | `record_initial_grant()` 只写一条 `kind=grant` 分录、**完全不碰 limit**；去重条件是「该作用域有**任何**分录就跳过」（`:318-320` 的 `select 1 ... limit 1`） |
| `usage/service.py:715-732` | `ledger_invariant()` 不统计 `grant` |
| `usage/routes.py:416-426` | `opening-balance` 在 gap=0 时 409 |

**最容易踩的坑**：启动兜底若把 `set_limit` 直接换成 `grant()`，会变成「100 额度 + 100 追加 = 200」。正确组合是「`set_limit` 保额度 + `record_initial_grant` 补流水」，两者不能互相替换。

### 三个选项

| 选项 | 做法 | 对存量 60 人 | 代价 | 风险 |
|---|---|---|---|---|
| **A（推荐）** | 启动兜底加 `record_initial_grant()`；去重条件改成「已有 `grant` 分录才跳过」；配一次性回填补 60 条 | 每人补一条 `grant(100)`，`累计发放` 变成 6000，余额**仍是 100**（grant 不影响 balance） | 约 0.5–1 人日 + 一次性回填脚本 | 回填会改生产账目，必须先备份、可重跑、留审计；`tests/conftest.py` 注入账本导致测试跑不到这段，验证必须显式 `create_app(usage_ledger=None)` |
| **B** | 只改去重条件 + 一次性回填补存量，**不改启动逻辑** | 同 A，但新生学生继续「有额度无流水」 | 约 0.5 人日 | 问题会随每次开户重现，等于把欠账往后推 |
| **C** | 现状不动，把 `granted` 字段改名为「额度」并在 UI 上说明「初始额度不走流水」 | 不补 | 约 0.2 人日（纯文案） | 承认积分钱包没有发放审计；将来做对账/退费要重来 |

### 需要海鸥明确回答的问题

1. **存量 60 个学生的 100 积分，算「已发放的负债」还是「只是额度上限」？** 选 A/B 就是前者，选 C 是后者。这决定 `累计发放` 这个数字对外能不能用。
2. **3 条孤儿额度**（`s` / `student-u001` / `u-001`）清不清？清理属不可逆删除，本轮不动。
3. **回填补 60 条 grant 的时点**：下一次部署启动时自动补，还是由平台管理员在后台手动点一次？自动补等于启动时改生产账目，与 11-05「不要自动 backfill」的既有约定冲突，需要明确解禁。
4. **30 个悬挂的 `class_id`** 顺带怎么处理：留着（现状）、清空、还是先建出 `class-001` 班级再回填成员记录？这跟 A2 的回填方案是同一个决策，别分开定。

**推荐 A + 手动触发回填 + 悬挂 class_id 暂留**。理由：账本口径要尽快统一，但「启动时自动改生产账目」这条口子一开，以后每次启动都可能动账，风险比收益大；悬挂 `class_id` 涉及班级实体，属于业务数据决策，不该由技术侧顺手改。

## 四、决策二：D2 生成请求 HTTP 幂等（需海鸥拍板）

### 现状代码事实（静态核查）

账本原语本身是幂等的：

- `service.py:383-426` `reserve()`：同 `reservation_id` 重复调用直接 return，并校验 `(scope, scope_id, metric, amount)` 一致，不一致抛错。
- `service.py:431-455` `finalize_amount()`：预留已不存在时 `row is None` 直接 return。
- `service.py:543-594` `refund()`：带 `request_id` 幂等，`entry_id` 直接复用 `requestId`，重复返回首笔分录。

缺口在 HTTP 层：每次请求现造 uuid，所以同一笔请求重发（前端超时重试、用户双击、网关重放）会拿到新 id、再扣一次。

| 路径 | 现造 id 的位置 |
|---|---|
| 文本生成 | `models/routes.py:91` `f"text-{uuid.uuid4().hex}"` |
| Agent 对话 | `agents/routes.py:160` `f"agent-{uuid.uuid4().hex}"` |
| 媒体任务 | `media/jobs.py:116` `job-{12hex}`；积分预留 `usage/credits.py:71` `f"{job_id}-credits"` |
| 文本积分预留 | `usage/credits.py:34` `f"text-credit-{uuid.uuid4().hex}"` |

注意这里有两套预留：`text-`（能力配额，记调用次数）与 `text-credit-`（积分钱包）。幂等键要覆盖两者，只做一套会漏扣。

### 三个选项

| 选项 | 做法 | 工期 | 取舍 |
|---|---|---|---|
| **A（推荐）** | 客户端带 `Idempotency-Key` header，服务端用 `(user_id, path, key)` 派生稳定 reservation_id；重复请求返回首笔结果（需短时结果缓存） | 1–2 人日 + 前端配合 | 最完整，但要定缓存时长、重复时返回 200 首笔结果还是 409、跨不跨用户隔离 |
| **B** | 服务端按「请求体指纹 + 短时间窗」去重，不改前端 | 1 人日 | 前端零改动，但窗口边界有竞态，且「同一学生故意连发两次相同 prompt」会被误判成重放 |
| **C** | 不做，靠启动清扫兜底 | 0 | **兜不住**：`sweep_orphan_reservations()` 只收敛崩溃残留，用户正常重发是两次完整成功的请求，各扣各的 |

**推荐 A，且第一版只覆盖同步的文本/Agent 生成**。理由：同步请求最容易因前端超时重试重复扣；媒体任务本来就有 `job_id`，可以用 job 创建幂等单独处理，不必跟文本走同一套。

### 需要海鸥明确回答的问题

1. 幂等键由前端生成还是服务端按用户+路径派生？前端生成要改所有创作入口；服务端派生则「同一个 key 换个 prompt」会被当成重放。
2. 重复请求返回什么？**200 + 首笔结果**（对用户最友好，但要缓存结果）还是 **409 + 首笔 id**（实现轻但前端要处理）。
3. 结果缓存留多久、存哪？现有单机 SQLite，缓存落库会增加一张表。
4. 幂等要不要覆盖到「能力配额」那本账？覆盖会更严，但 `reserve_with_fallback` 的作用域是动态取的，派生 id 时要先定作用域。

## 五、真实供应商与压测：单独排预算，不用模拟测试顶

商业红线：**不算清 token / 云资源成本，不报价**。成本口径按「一人 + AI 工具开发」算，等于 AI 工具订阅 + token 调用费 + 云资源 + 支付合规 + 个人时间机会成本。token 是特有变动成本：开发期一次性，运营期只有产品含 AI 推理才持续。定价按「交付价值 + 成本 + 利润」，不按传统外包人天。

### 当前自动化覆盖的真实边界

`654 passed / 4 skipped / 0 failed` 里，生成链路用的是**真实 `ModelGateway` + `httpx.MockTransport`**：计费、账本、余额是真实业务代码，供应商 HTTP 是替身。4 个 skip 是 `POSTGRES_INTEGRATION_URL`（2）、`REDIS_INTEGRATION_URL`（1）、`SMOKE_MODEL_ID`（1）。这些数字不能当成真实供应商验收通过。

真实库里 `model_calls` 有 15 条 2026-10-03 / 10-08 的调用记录（12 成功 3 失败），说明历史上真调过 DeepSeek 与豆包；但 `usage_entries` 0 行，这些调用与账本对不上，无法用来验收当前计费链路。

### 待验收清单与成本项

| 编号 | 验收项 | 要花什么钱 | 验收标准（说不清就不排） | 不能用什么顶 |
|---|---|---|---|---|
| V1 | 文本模型真实端到端 | DeepSeek token 费 | 真实 key 下生成一次网页/文字 → 余额按实际 token 扣、流水可查、不变式成立 | MockTransport、内置确定性模型 |
| V2 | 图像生成真实端到端 | 豆包 Seedream 按张计费 | 真实出图落盘、下载 200、积分为 8、流水带 reservation_id | 本地假供应商 |
| V3 | 收费音视频（音乐 / 视频 / 配音） | 供应商按时长或次数计费，**单价需人工核实** | 三条各跑一次最小任务，确认 `MEDIA_CREDITS`（8/12/30/2）与真实成本的关系；**内部积分不是真实成本，报价前必须换算** | 模拟 job、`succeeded` 假状态 |
| V4 | 真实 PostgreSQL 集成 | PG 实例（云资源） | `list_entries` 参数集、`entries_in_period` override、date-only 展开、`entry_id` tiebreaker 全部连真库跑通 | fake-psycopg 单测 |
| V5 | 真实 Redis 集成 | Redis 实例 | 会话与限流链路连通 | 内存替身 |
| V6 | 并发压测 / 写入快照 | 压测环境 + 云资源 | 定并发数、成功率、P95、账本不变式在多写入下仍成立 | 单 Worker 顺序跑 |
| V7 | 真实账号与管理员真实操作路径 | 人工时间 | 用真实账号密码走完：建老师 → 建班 → 批量开户 → 备课发布 → 学生生成 → 教师点评 → 管理员看用量。**前置条件：真实库当前没有 teacher 账号，需先开户** | E2E 夹具、`admin-teacher-flows.spec.ts` |
| V8 | 运维边界 | 人工时间 + 备份空间 | `rekey --apply`、`--keep` 剪枝触发、展示媒体 `inline`、gzip 截断、四档宽度人工界面检查 | 合成数据演练 |

**成本表暂不填数字**：供应商单价、token 单价、云资源规格、压测规模都需海鸥按实际采购价确认，此处不编造。确认后按上表逐项填「单价 × 预估量」，再汇总报价。

### 验收口径硬规矩

- 每项都要写清「谁验、用什么账号、跑几次、什么算过」，验收标准说不清的单不接。
- 真实供应商、收费音视频、外部云资源、压测一律**单列预算**，不能摊进开发成本里含糊带过。
- K-9 阶段项目永不商业化，这批验收只服务于交付能力核实，不构成对外承诺。

## 六、上一轮遗留的待拍板项（汇总，均未动）

这些不在本轮五条建议里，先集中列出来，等海鸥一次性拍板：

| 项 | 现状 | 建议 |
|---|---|---|
| 死信重放免费生成 | `media/routes.py:189-199` 死信重排在释放之后，重排不重新预扣，`finalize` 一个不存在的 id 静默通过，等于白送一次生成（11-05 排期 P1-3 条目） | 修，但碰计费口径，需先定「重排是否重新预扣」 |
| 3D 首页是否恢复 | 11-05 已按范围收敛删除 `creative-book-3d.tsx` | 不恢复，除非明确要重新排产品需求 |
| `apps/web/public/imported/` 素材 | 299 个文件随 `aaac669` 入库（59.94 MiB），本地目录现有 302 个文件，前端零引用 | 单独排「接展示页」，属产品决策；不接就只是占仓库体积 |
| compose 挂载的两个缺失 HTML | `docker-compose.yml` 挂 `./apps/web/public/imported/pbl/成品小游戏/汉字探险岛.html` 与 `小蝌蚪找妈妈_池塘探险剧场.html`，**这两个路径本地均不存在**；同名文件只在被 git 忽略的 `var/work-artifacts/`（文件名带 `asset-<id>-` 前缀） | 部署前必须补文件或改挂载，否则 Docker 会造空目录、两个入口失效；直接搬运行时产物进仓库是否合适需拍板 |
| 11-03 智能体能力对齐 PRD | 仍标「待评审、不得作为依据」。`infer_capability` **已有生产调用点**：`apps/api/app/polishing/routes.py:12,91`（提示词润色，`main.py:197` 注册路由）；但 PRD 要的五类意图路由没接进 `POST /agents/dispatch`，dispatch 仍由前端指定 `agentId`（`apps/api/app/agents/routes.py:28-37,149-176`）。`JobState` 仍只有 4 值 | 要么排评审并接线（2–3 人日），要么明确「润色端点就是意图能力的落地边界」并写进 PRD 结论；`intent.py` 不是死代码，别按移除处理 |
| 3 个本地提交是否 push | `f5d186d` / `3c55c87` / `aaac669` 未推送到 `origin/main` | 推送属上线动作，等海鸥点头；本地提交可随时回退 |

### 2026-11-24 核实：「imported 素材」与「compose 挂载缺失」两条已查清

生产上不再用「两个 html 文件级挂载」，改成目录级挂载，并补上了漏挂的那一个：

| 事实 | 实测证据 |
| --- | --- |
| 线上 9 件作品的 `preview_url` 指向 `/imported/`，分布在 `asset-0cd8dace0305`、`asset-997d8d5763fb`、`web---5`、`web---xiao`、`web-ai--xiao`、`pbl/成品小游戏` 六个目录 | 只读遍历 `creative_assets`，其他表（`html_projects`/`share_links`/`inspiration_cases`）零引用 |
| 前五个目录 compose 已挂载；**`pbl/成品小游戏` 漏挂**，导致「汉字探险岛」线上 404 | 9 条 preview_url 逐个 curl：8 条 200、1 条 404；补挂后 9 条全 200 |
| `pbl/成品小游戏/汉字探险岛.html` 是 73KB 单文件，页面零外部引用 | `grep src/href` 无相对路径 |
| `public/imported/pbl` 其余 1.9GB 与作品无关：`web---xiao/*` 的重复副本（古诗文旅行 879M、水浒 165M、世说 29M，体积与文件数一致）+ PBL 源码（含 `repo.tar.gz`、`.next` 缓存） | `du` 对比；这些路径公开可下载 |

「直接搬运行时产物进仓库是否合适」这条的答案已经明确：**不合适**，但搬走属于删数据，需要海鸥点头后再动；在那之前它们只是占盘 + 公开暴露源码。

## 七、本轮明确不做

- 不改 D2 / F7 的任何代码，不动 `var/platform.db`，不清理 3 条孤儿额度，不动 30 个悬挂 `class_id`。
- 不跑真实供应商调用，不产生任何收费。
- 不替海鸥决定第三节里的四个问题、第四节里的四个问题。
- 三态分离与版本审核另见 `docs/plans/2026-11-06-asset-tri-state-and-version-review-design.md`，不在本文范围。
