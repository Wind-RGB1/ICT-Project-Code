#!/usr/bin/env bash
# ============================================================================
# 建库 + 建表 + 验收（在 ECS 上执行，读 /etc/elder-care.env）
#
#   bash /opt/elder-care/deploy/init_db.sh
#   bash /opt/elder-care/deploy/init_db.sh my_init.sql     # 指定其它 SQL 文件
#
# 等价于在 DAS 里粘 init.sql，两种方式二选一。
# ============================================================================
set -euo pipefail

ENV_FILE="${ENV_FILE:-/etc/elder-care.env}"
SQL_FILE="${1:-/opt/elder-care/db/init.sql}"
HOST_DEFAULT="$(hostname)"

[ -f "$ENV_FILE" ] || { echo "缺少 $ENV_FILE，先跑 deploy/bootstrap_ecs.sh"; exit 1; }
set -a; . "$ENV_FILE"; set +a

MYSQL_HOST="${MYSQL_HOST:-}"
MYSQL_PORT="${MYSQL_PORT:-3306}"
MYSQL_USER="${MYSQL_USER:-elder}"
MYSQL_PASSWORD="${MYSQL_PASSWORD:-}"
MYSQL_DB="${MYSQL_DB:-elder_care}"

case "$MYSQL_HOST" in
  ""|"<"*)
    echo "MYSQL_HOST 没填（当前：'${MYSQL_HOST}'）。"
    echo "请编辑 $ENV_FILE，把 <RDS内网地址> 换成控制台里的内网地址后重跑。"
    exit 1
    ;;
esac

say() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }

say "1/4 连通性检查 $MYSQL_HOST:$MYSQL_PORT"
mysql -h "$MYSQL_HOST" -P "$MYSQL_PORT" -u "$MYSQL_USER" -p"$MYSQL_PASSWORD" \
      --connect-timeout=8 -e "SELECT VERSION() AS mysql_version;" || {
  echo "连不上。先跑 check_conn.py 看是网络层还是账号层："
  echo "  /opt/elder-care/.venv/bin/python /opt/elder-care/scripts/check_conn.py"
  exit 1
}

say "2/4 建库 $MYSQL_DB（utf8mb4）"
mysql -h "$MYSQL_HOST" -P "$MYSQL_PORT" -u "$MYSQL_USER" -p"$MYSQL_PASSWORD" \
      -e "CREATE DATABASE IF NOT EXISTS \`$MYSQL_DB\` DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"

say "3/4 导入表结构 $SQL_FILE"
mysql -h "$MYSQL_HOST" -P "$MYSQL_PORT" -u "$MYSQL_USER" -p"$MYSQL_PASSWORD" "$MYSQL_DB" < "$SQL_FILE"

say "4/4 验收"
mysql -h "$MYSQL_HOST" -P "$MYSQL_PORT" -u "$MYSQL_USER" -p"$MYSQL_PASSWORD" "$MYSQL_DB" -e "
  SHOW TABLES;
  SELECT id, name, room, consent FROM elderly;
"

echo
echo "建表完成。重启服务让它连上新库：systemctl restart elder-care"
echo "然后：curl -s localhost:8000/healthz"
