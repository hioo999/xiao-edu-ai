# 星芽 AI 创作岛｜项目长期记忆

> 只留「不知道就会踩坑」的不变量。细节在 `MEMORY-archive-2026-11-23.md`、`docs/admin-refactor.md`、`YYYY-MM-DD.md`。

## 形态与基线
- Next15+TS / FastAPI+Py3.11 / SQLite+本地文件；仓库 `hioo999/xiao-edu-ai`（gitee 同名自动推）。
- 排期基线只认 `docs/plans/2026-11-05-scope-freeze-and-rollout.md`，**真实欠账看它第八节**（`teaching-operations-plan` 已自标「历史、不得作依据」，阶段 3~6 其实早已落地）。

## 部署（生产）
- `shaoer.seaai.com.cn` → 106.53.105.40；SSH `ubuntu` + `~/.ssh/id_ed25519`；代码 `/opt/shaoer.seaai.com.cn`（非 git，靠 rsync）。
- rsync `apps/web/app/`(--delete)、`apps/web/src/`、`apps/api/app/` → `docker compose -p shaoerseaaicomcn build api enrichment web` → `up -d api web`。
- web 构建要 `node:22-slim`（50MB）：库里没缓存就要现拉，外网约 200KB/s → **别在服务器上跑 `docker image prune`**，否则一次重建白等十几分钟。
- **绝不启 compose 里的 caddy proxy**（抢 80/443）；改后端 `api` 与 `enrichment` 两个都 build。
- **禁在生产容器跑全量 catalog / 读大 content**（58MB 正文 OOM 掉 api）；验证走外部 curl + `mode=ro` 单行查询。
- 磁盘 40G（实测 80%）：web 镜像 **1.56GB**；3.14GB 的真凶是 Dockerfile 末尾 `chown -R 10001:10001 /app`（独占 1.04GB），不是 public。作品内容靠 compose 挂载进容器，**挂载清单必须覆盖所有被 `preview_url` 引用的目录**，漏一个是线上 404。

## 作品
- 三态 M1–M8；`asset_payload` 必带 `reviewNote`（列表也带）。
- 整包作品 `POST /works/upload-folder` → `PUBLIC_WORK_STORAGE_PATH/<id>/`；预览令牌**必须在路径里** `/public-works/<id>/<sig>/<path>`（查询串会被相对引用丢掉），HMAC 现算不落库。
- 封面唯一回退 `resolveWorkCover()`，产物用相对 URL；`content` 为空 ≠ 打不开（有 `preview_url` 就走 iframe）。
- **`coverMediaUrl` 只在读得到图时给**（`_cover_media_url`）：无条件给会把四级回退堵死在第一级，取图 404 后直接掉占位块；四级回退是**静态判定**，不会「失败了试下一级」。
- 标题 `title_normalizer.py`、简介材料 `page_digest()`；AI 起名只认 `title_source=fallback`；**切勿 force 重排 summary**。

## 账号与班级
- 班级两个真相源：`classroom_memberships`（历史）+ `platform_users.class_id`（当前），取值「成员关系优先、账号兜底」→ **改班必须两处一起走**；退班 `POST /classrooms/{id}/members/{sid}/withdraw`（顺序 + 补偿）。
- `AuthService._users` 是进程内缓存：直接改库后要 `docker compose restart api`；本人改密走 `POST /auth/password`（吊销全部会话），入口 `/settings`。
- 停用/到期的排队任务由 worker 取消并退预留（`media/account_gate.py`）；已在供应商跑的（有 `external_task_id`）不掐。
- 提交幂等：`POST /media/jobs` 认 `Idempotency-Key`（前端每次 `crypto.randomUUID()`，重试必须复用同一个键）。
- 成本归因：`model_calls` 9 列，`reference` 与 `usage_entries.reference` **必须同值**（任务号/作品号/封面号）才连得上两张日志；token 由 `usage/credits.tokens_from_usage()` 统一算，计费与记账共用，别各写一套。老库按 pragma 补列，PG 用 `add column if not exists`。

## 视觉与前端
- 后台 token 单一来源 `admin/admin-ui.css` 的 `:root`（**换值不换名**）；覆盖层一律实底；`.admin-shell` 不写 `background-size: cover`。
- C 端只有 12 个 `--island-*`（globals.css）；`--adm-*` 只在 `/admin/*` 加载。
- 宽屏容器必须 `width:100% + max-width + margin-inline:auto`（只给 max-width 会按内容收缩）；`.kids-topbar` 只有 `padding:16px 0`，要外层给轨道。
- 会话只能在 effect 里读：`useState(() => currentSession())` 会让 SSR 与客户端首帧不一致，撞 React #418。

## 验证
- 后端 `PYTHONPATH=<repo> uv run --project apps/api --with pytest python -m pytest apps/api/tests -q` → 基线 **1157 passed**（约 9 分钟，后台跑）；前端 `pnpm --dir apps/web test` → **232 passed**（`node --test` 会自动去重两个 glob，报数不必除二）。**报数只认全量实跑**：曾把子集跑的 198 写进文档，比历史 219 还低却没人发现——数字比上一轮小就要先怀疑自己。
- **本机 `next build` 能跑通**（44 路由约 2 分钟），是 CSS 解析错误的唯一本地校验；`pnpm test` 只跑 `tests/*.test.ts`，不查类型也不解析 CSS。**gitee 不跑 GitHub Actions**（它要 `.workflow/` + Gitee Go）。门禁配置 `.workflow/web-gate.yml`（云端未实跑验证），本地等价 `bash scripts/verify-web.sh`。
- 线上验收用 Playwright（`node_modules/.pnpm/playwright@1.63.0/node_modules/playwright/index.mjs` + `channel:"chrome"`）：前端走同源 `/api`，假令牌会 401 被踢回登录页 → 按路径 `route.fulfill` 伪造 `/auth/me`、`/usage/credits/mine`、`/settings/student-access`（`enabled:false` 即维护页）。
- `docs/reviews/*/tools/` 脚本必须在 `apps/web` 下跑（`@playwright/test` 解析不到），先 `rsync -a --delete tools/ apps/web/.audit-run/`。**「0 条问题」先核页面 200 与控件数**，否则会拿到假绿。
- **后台是纯客户端渲染**：SSR 只有 ~9.4KB 骨架（title + 10 个 chunk 引用），curl 抓 HTML 搜「回收站」之类必然 0 命中，别当成部署失败。线上校验前端改动有两条路：查 `/_next/static/chunks/app/<route>/page-*.js` 里的文案，或浏览器实跑。旧路径（`/admin/assets` 等 6 条）是 `redirect()` 桩，线上返回 200 + 内嵌 `NEXT_REDIRECT`，不是 307。
- 半透明卡片压渐变，几何法算不出落点色，标 `risky` ≠ 没问题，判死用 `pixel-contrast.mjs`（文字设 `transparent` 后截元素取色）。误差两条：方形元素内缩 `min(14px,短边/4)` 排除四角底色；`worst` 含子元素图标，只作看图线索。
