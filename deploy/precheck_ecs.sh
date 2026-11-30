#!/usr/bin/env bash
# ============================================================================
# 智慧养老守护云 · ECS 开箱自检
#
# 买完 ECS，第一次登进去就跑这条，确认这台机器满足部署要求：
#     bash precheck_ecs.sh
#
# 退出码 0 = 满足要求；1 = 有硬性问题（[FAIL] 行）
# 只读脚本，不改任何系统配置。
# ============================================================================
set -uo pipefail
FAILED=0

ok()   { printf '\033[32m[OK]\033[0m    %s\n' "$*"; }
warn() { printf '\033[33m[WARN]\033[0m  %s\n' "$*"; }
fail() { printf '\033[31m[FAIL]\033[0m  %s\n' "$*"; FAILED=1; }
say()  { printf '\n\033[1;36m== %s\033[0m\n' "$*"; }

echo "============================================================"
echo " 智慧养老守护云 · ECS 开箱自检"
echo "============================================================"

say "1. 权限"
if [ "$(id -u)" -eq 0 ]; then
  ok "当前是 root（部署脚本要求 root）"
else
  warn "当前不是 root，部署时用：sudo bash bootstrap_ecs.sh"
fi

say "2. 操作系统"
if [ -r /etc/os-release ]; then
  # shellcheck disable=SC1091
  . /etc/os-release
  echo "    系统：${PRETTY_NAME:-unknown}"
  case "${VERSION_ID:-}" in
    22.04|24.04) ok "Ubuntu ${VERSION_ID}（部署脚本已适配）" ;;
    *)           warn "非 Ubuntu 22.04/24.04：脚本按 apt 写的，可能需手工调整" ;;
  esac
else
  warn "读不到 /etc/os-release，无法判断发行版"
fi

say "3. CPU 架构"
arch="$(uname -m)"
if [ "$arch" = "x86_64" ]; then
  ok "x86_64（Python wheel / 依赖都能正常装）"
else
  fail "架构是 $arch —— ARM 上部分依赖没有预编译 wheel，建议重开 x86 实例"
fi

say "4. 内存与磁盘"
if [ -r /proc/meminfo ]; then
  mem_mb="$(awk '/^MemTotal:/ {printf "%d", $2/1024}' /proc/meminfo)"
  if [ "${mem_mb:-0}" -ge 3400 ]; then
    ok "内存 ${mem_mb} MB"
  elif [ "${mem_mb:-0}" -ge 1800 ]; then
    warn "内存 ${mem_mb} MB（2C2G 勉强能跑，2C4G 更稳）"
  else
    fail "内存 ${mem_mb} MB 太小，uvicorn + nginx 会很吃力"
  fi
fi
avail_mb="$(df -Pm / 2>/dev/null | awk 'NR==2 {print $4}')"
if [ -n "${avail_mb:-}" ]; then
  if [ "$avail_mb" -ge 5000 ]; then
    ok "根分区可用 ${avail_mb} MB"
  else
    warn "根分区仅 ${avail_mb} MB 可用（装依赖约需 1.5G 余量）"
  fi
fi

say "5. init 系统"
if [ -d /run/systemd/system ]; then
  ok "systemd 可用（服务开机自启靠它）"
else
  fail "没有 systemd，bootstrap 里的 systemctl 会失败"
fi

say "6. 包管理器与外网"
if command -v apt-get >/dev/null 2>&1; then
  ok "apt-get 存在"
else
  fail "没有 apt-get，bootstrap 装不了依赖"
fi
if command -v getent >/dev/null 2>&1 && getent hosts mirrors.aliyun.com >/dev/null 2>&1; then
  ok "DNS 解析正常"
elif ping -c 1 -W 3 mirrors.aliyun.com >/dev/null 2>&1; then
  ok "网络可达（DNS 未测）"
else
  warn "外网/DNS 可能不通：检查 ECS 是否绑了弹性公网 IP、安全组出方向是否放行"
fi

say "7. 端口占用"
if [ -f /proc/net/tcp ] && command -v ss >/dev/null 2>&1; then
  if ss -ltn 2>/dev/null | grep -qE ':(80|8000)\s'; then
    warn "80 或 8000 端口已被占用：ss -ltnp | grep -E ':(80|8000)'"
  else
    ok "80 / 8000 端口空闲"
  fi
else
  warn "没有 ss 命令，跳过端口检查（apt install iproute2 后可得）"
fi

say "8. 时区（影响日报按天统计）"
tz="$(timedatectl show -p Timezone --value 2>/dev/null || date +%Z)"
echo "    当前时区：${tz}"
if [ "$tz" = "Asia/Shanghai" ]; then
  ok "时区正确"
else
  warn "建议执行：sudo timedatectl set-timezone Asia/Shanghai"
fi

say "9. 常用工具"
for c in curl git python3 mysql redis-cli nginx; do
  if command -v "$c" >/dev/null 2>&1; then
    ok "$c 已装"
  else
    warn "$c 未装（bootstrap_ecs.sh 会自动装）"
  fi
done

echo
echo "============================================================"
if [ "$FAILED" -eq 0 ]; then
  echo " 结论：这台 ECS 满足部署要求，可以跑 deploy/ 里的部署流程。"
  echo " 下一步：把代码上传到 /opt/elder-care，执行"
  echo "     bash /opt/elder-care/deploy/bootstrap_ecs.sh"
else
  echo " 结论：有 [FAIL] 项，先解决再部署（多半是架构或系统版本开错了）。"
fi
echo "============================================================"
exit "$FAILED"
