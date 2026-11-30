#!/usr/bin/env bash
# ============================================================================
# 智慧养老守护云 · ECS 一键部署（Ubuntu 22.04，root 执行）
#
# 在 ECS 上执行：
#   bash /opt/elder-care/deploy/bootstrap_ecs.sh
#
# 它做 6 件事：装依赖 → 建 Python 环境 → 准备环境变量 → 装 systemd（开机自启）
#             → 配 Nginx（公网 80 → 内网 8000） → 自检
#
# 可重复执行（幂等），改完东西再跑一次即可。
# ============================================================================
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/elder-care}"
ENV_FILE="${ENV_FILE:-/etc/elder-care.env}"
SERVICE="elder-care"
RUN_USER="elder"
PYPI_MIRROR="${PYPI_MIRROR:-https://mirrors.aliyun.com/pypi/simple/}"

say()  { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m[WARN] %s\033[0m\n' "$*"; }

[ "$(id -u)" -eq 0 ] || { echo "请用 root 执行（sudo -i 后重跑）"; exit 1; }
[ -d "$APP_DIR/backend" ] || { echo "找不到 $APP_DIR/backend，代码没上传对？"; exit 1; }

say "1/6 安装系统依赖"
if command -v apt-get >/dev/null 2>&1; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq python3 python3-venv python3-pip nginx mysql-client redis-tools curl git >/dev/null
else
  warn "不是 apt 系统，请自行确保 python3/venv/nginx/mysql-client 已装"
fi

say "2/6 准备 Python 环境"
python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install -q --upgrade pip -i "$PYPI_MIRROR"
"$APP_DIR/.venv/bin/pip" install -q -i "$PYPI_MIRROR" -r "$APP_DIR/backend/requirements.txt"

say "3/6 检查环境变量"
if [ ! -f "$ENV_FILE" ]; then
  cp "$APP_DIR/backend/.env.cloud.example" "$ENV_FILE"
  chmod 600 "$ENV_FILE"
  warn "已生成 $ENV_FILE（模板），请填入 RDS/DCS 内网地址后重新运行本脚本"
fi
chmod 600 "$ENV_FILE"
if grep -q '<RDS内网地址>\|<DCS内网地址>' "$ENV_FILE"; then
  warn "$ENV_FILE 里还是占位符，服务能起但连不上库。先按 01_RDS与Redis接入手册.md 填地址"
fi

say "4/6 安装 systemd 服务（开机自启 / 崩溃自动拉起）"
id -u "$RUN_USER" >/dev/null 2>&1 || useradd -r -s /bin/false "$RUN_USER"
chown -R "$RUN_USER:$RUN_USER" "$APP_DIR"
install -m 644 "$APP_DIR/deploy/elder-care.service" "/etc/systemd/system/${SERVICE}.service"
systemctl daemon-reload
systemctl enable "$SERVICE" >/dev/null 2>&1 || true
systemctl restart "$SERVICE"
sleep 2
systemctl --no-pager --lines=20 status "$SERVICE" || true

say "5/6 配置 Nginx（公网 80 → 127.0.0.1:8000）"
install -m 644 "$APP_DIR/deploy/nginx.conf" "/etc/nginx/sites-available/${SERVICE}"
ln -sf "/etc/nginx/sites-available/${SERVICE}" "/etc/nginx/sites-enabled/${SERVICE}"
rm -f /etc/nginx/sites-enabled/default
nginx -t
systemctl reload nginx

say "6/6 自检"
echo "--- 本机 8000 健康检查（degraded = 服务在跑但数据库没连通，正常）"
curl -sS -m 5 http://127.0.0.1:8000/healthz || true
echo
PUBIP="$(curl -sS -m 5 https://ifconfig.me 2>/dev/null || true)"
echo
echo "============================================================"
echo " 服务已安装，开机自启已开启。"
echo " 接口文档（公网）：  http://${PUBIP:-<ECS公网IP>}/docs"
echo " 健康检查：          http://${PUBIP:-<ECS公网IP>}/healthz"
echo
echo " 下一步（数据库还没通时）："
echo "   1) 编辑 $ENV_FILE 填 RDS/DCS 内网地址"
echo "   2) bash $APP_DIR/deploy/init_db.sh          # 建库+建表"
echo "   3) $APP_DIR/.venv/bin/python $APP_DIR/scripts/check_conn.py   # 三层自检"
echo "   4) systemctl restart $SERVICE               # 通了再重启一次"
echo
echo " 排错：journalctl -u $SERVICE -f     /     tail -50 /var/log/nginx/error.log"
echo "============================================================"
