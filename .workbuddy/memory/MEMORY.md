# 星芽 AI 创作岛｜项目长期记忆

> 只留「不知道就会踩坑」的不变量。细节在 `MEMORY-archive-2026-11-23.md`（14KB 全文）、
> `docs/plans/2026-11-05-scope-freeze-and-rollout.md`、`docs/admin-refactor.md`、`YYYY-MM-DD.md`。

## 形态与基线
- Next15+TS / FastAPI+Py3.11 / SQLite+本地文件；仓库 `hioo999/xiao-edu-ai`（gitee 同名自动推）。
- 排期基线只认 `docs/teaching-operations-plan.md` 与 `docs/plans/2026-11-05-scope-freeze-and-rollout.md`。

## 部署（生产）
- `shaoer.seaai.com.cn` → 106.53.105.40；SSH `ubuntu` + `~/.ssh/id_ed25519`；代码 `/opt/shaoer.seaai.com.cn`（非 git，靠 rsync）。
- rsync `apps/web/app/`(--delete)、`apps/web/src/`、`apps/api/app/` → `docker compose -p shaoerseaaicomcn build api enrichment web` → `up -d api web`。
- **绝不启 compose 里的 caddy proxy**（抢 80/443）；改后端 `api` 与 `enrichment` 两个都 build。
- **禁在生产容器跑全量 catalog / 读大 content**（58MB 正文 OOM 掉 api）；验证走外部 curl + `mode=ro` 单行查询。
- 磁盘 40G：web 镜像约 3GB（`COPY apps/web` 把 public 打进镜像），每次重建临时多占 3~4GB；构建报 `no space left` 先看 `df -h`。

## 作品
- 三态 M1–M8；`asset_payload` 必带 `reviewNote`（列表也带）。
- 整包作品 `POST /works/upload-folder` → `PUBLIC_WORK_STORAGE_PATH/<id>/`；预览令牌**必须在路径里** `/public-works/<id>/<sig>/<path>`（查询串会被相对引用丢掉），HMAC 现算不落库。
- 封面唯一回退 `resolveWorkCover()`，产物用相对 URL；`content` 为空 ≠ 打不开（有 `preview_url` 就走 iframe）。
- 标题 `title_normalizer.py`、简介材料 `page_digest()`；AI 起名只认 `title_source=fallback`；**切勿 force 重排 summary**。

## 账号与班级
- 班级两个真相源：`classroom_memberships`（历史）+ `platform_users.class_id`（当前），取值「成员关系优先、账号兜底」→ **改班必须两处一起走**；退班 `POST /classrooms/{id}/members/{sid}/withdraw`（顺序 + 补偿）。
- `AuthService._users` 是进程内缓存：直接改库后要 `docker compose restart api`；本人改密走 `POST /auth/password`（吊销全部会话），入口 `/settings`。
- 停用/到期的排队任务由 worker 取消并退预留（`media/account_gate.py`）；已在供应商跑的（有 `external_task_id`）不掐。
- 提交幂等：`POST /media/jobs` 认 `Idempotency-Key`（前端每次 `crypto.randomUUID()`，重试必须复用同一个键）。

## 视觉与前端
- 后台 token 单一来源 `admin/admin-ui.css` 的 `:root`（**换值不换名**）；覆盖层一律实底；`.admin-shell` 不写 `background-size: cover`。
- C 端只有 12 个 `--island-*`（globals.css）；`--adm-*` 只在 `/admin/*` 加载。
- 宽屏容器必须 `width:100% + max-width + margin-inline:auto`（只给 max-width 会按内容收缩）；`.kids-topbar` 只有 `padding:16px 0`，要外层给轨道。
- 会话只能在 effect 里读：`useState(() => currentSession())` 会让 SSR 与客户端首帧不一致，撞 React #418。

## 验证
- 后端 `PYTHONPATH=<repo> uv run --project apps/api --with pytest python -m pytest apps/api/tests -q` → 基线 **1111 passed**（约 9 分钟，放后台跑）；前端 `corepack pnpm --dir apps/web test`（211）+ `exec tsc --noEmit`。
- 本机 `next dev` / `next build` 被沙箱拦住写入，本地前端验证只能走线上。
- 线上验收用 Playwright（`node_modules/.pnpm/playwright@1.63.0/node_modules/playwright/index.mjs` + `channel:"chrome"`）：前端走同源 `/api`，假令牌会 401 被踢回登录页 → 按路径 `route.fulfill` 伪造 `/auth/me`、`/usage/credits/mine`、`/settings/student-access`（`enabled:false` 即维护页）。
- `docs/reviews/*/tools/` 的审查脚本必须在 `apps/web` 下跑（否则 `@playwright/test` 解析不到）：`rsync -a --delete tools/ apps/web/.audit-run/` 后再执行。**任何「0 条问题」的结论先核页面 200 与 `querySelectorAll("button").length`** —— CSS 解析失败会造出全站 500 的假绿。
- 对比度：几何法遇到半透明卡片压渐变算不出落点色，标 `risky` 不等于没问题，判死要用 `pixel-contrast.mjs`（文字设 `transparent` 后截元素取色）。两条固定误差：方形元素内缩 `min(14px, 短边/4)` 排除四角露出的页面底色；`worst` 含子元素图标像素，只作看图线索不作判据。
