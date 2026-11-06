#!/usr/bin/env bash
# ============================================================
#  AI 图像识别展台 · 一键部署到自有服务器（独立子域名）
#  目标：https://caiquan.seaai.com.cn
# ============================================================
#
# 使用方法：
#   1. 在「能 SSH 上 106.53.105.40 的机器」上运行本脚本（本机 Mac 即可，需装 rsync+ssh）
#   2. 把下面 SERVER / REMOTE_DIR 改成你的真实值（默认已按 CVM 预填）
#   3. 运行：  bash deploy/deploy.sh
#
# 脚本会：rsync 上传(排除 .DS_Store) → 补齐 wasm MIME → 推送 nginx 配置 → 校验并重载
# 前置：DNS 已把 caiquan.seaai.com.cn A 记录指向 106.53.105.40；证书已就绪（见下方提示）

set -euo pipefail

# ===== 你可能要改的值 =====
SERVER="ubuntu@106.53.105.40"     # SSH 目标（用户@主机；root 密码登录已禁用，用 ubuntu）
REMOTE_DIR="/var/www/caiquan"  # 网站根目录（须与 nginx 配置的 root 一致）
# =========================

LOCAL_DIR="$(cd "$(dirname "$0")/.." && pwd)"   # 本项目根（web-AI识别展台-xiao）
NGINX_CONF_SRC="$LOCAL_DIR/deploy/nginx-exhibit.conf"
NGINX_CONF_DST="/etc/nginx/conf.d/caiquan.conf"

echo "▶ 本地项目目录: $LOCAL_DIR"
echo "▶ 目标服务器:   $SERVER:$REMOTE_DIR"

# 1) 同步文件（排除 macOS 垃圾与部署脚本自身）
echo "▶ [1/4] rsync 上传文件 ..."
rsync -az --delete \
  --exclude '.DS_Store' \
  --exclude '.workbuddy' \
  --exclude 'deploy' \
  "$LOCAL_DIR/" "$SERVER:$REMOTE_DIR/"

# 2) 确保 nginx 认识 .wasm（MediaPipe 必需；多数新版本已自带，缺失则补一行）
echo "▶ [2/4] 检查并补齐 wasm MIME ..."
ssh "$SERVER" bash -c "'
  if ! grep -qi \"application/wasm\" /etc/nginx/mime.types 2>/dev/null; then
    echo \"    检测到 mime.types 缺 wasm，尝试追加...\"
    if grep -q \"types {\" /etc/nginx/mime.types; then
      sed -i \"s|types {|types {\\\\n    application/wasm  wasm;|\" /etc/nginx/mime.types
      echo \"    已追加 application/wasm wasm;\"
    else
      echo \"    无法自动修改，请手动在 /etc/nginx/mime.types 的 types{ } 内加: application/wasm wasm;\"
    fi
  else
    echo \"    wasm MIME 已存在，跳过\"
  fi
'"

# 3) 推送 Nginx 配置
echo "▶ [3/4] 推送 Nginx 配置 -> $NGINX_CONF_DST ..."
ssh "$SERVER" "mkdir -p /etc/nginx/conf.d"
scp "$NGINX_CONF_SRC" "$SERVER:$NGINX_CONF_DST"

# 4) 校验证书是否存在，再决定是否重载
echo "▶ [4/4] 校验并重载 Nginx ..."
CERT="/etc/letsencrypt/live/caiquan.seaai.com.cn/fullchain.pem"
if ssh "$SERVER" "[ -f '$CERT' ]"; then
  echo "    证书已存在，执行 nginx -t 并 reload ..."
  ssh "$SERVER" "nginx -t && (nginx -s reload || systemctl reload nginx)"
  echo ""
  echo "✅ 部署完成。浏览器访问： https://caiquan.seaai.com.cn"
else
  echo "    ⚠ 证书尚未就绪（$CERT 不存在），未执行 reload，避免 nginx 起不来。"
  echo "    请先在服务器上申请证书（二选一）："
  echo "      A. 已有 *.seaai.com.cn 通配证书 → 改 nginx-exhibit.conf 里的 ssl_certificate 路径"
  echo "      B. 用 certbot 申请：  certbot --nginx -d caiquan.seaai.com.cn"
  echo "    证书搞定后，重跑本脚本或手动：  ssh $SERVER 'nginx -t && nginx -s reload'"
fi
