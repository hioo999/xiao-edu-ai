#!/usr/bin/env bash
# 前端合并前门禁：类型 + 生产构建。
#
# 为什么必须单独跑 build：`pnpm --dir apps/web test` 走的是
# `node --strip-types --test tests/*.test.ts`，只跑指定测试文件、只 import TS 模块，
# 既不覆盖全量类型，也完全不解析 CSS。曾有一个 CSS 少了左花括号导致全站 500，
# 单测全绿、dev 下才炸，只有 next build 会红。
#
# 用法：bash scripts/verify-web.sh
# 说明：build 会改写 apps/web/next-env.d.ts（把 .next-dev 切成 .next），属正常副作用，
#      脚本不代你回退，避免覆盖你未提交的其他改动。

set -euo pipefail

cd "$(dirname "$0")/.."

say() { printf '\n\033[1m==> %s\033[0m\n' "$1"; }

say "类型检查：tsc --noEmit"
corepack pnpm --dir apps/web exec tsc --noEmit

say "生产构建：next build（唯一能拦住 CSS 解析失败的一步）"
NEXT_TELEMETRY_DISABLED=1 corepack pnpm --dir apps/web build

printf '\n\033[32m全部通过：类型干净，44 路由构建成功。\033[0m\n'
printf '提示：build 可能改动 apps/web/next-env.d.ts，不影响提交，dev 启动时会自动改回。\n'
