#!/usr/bin/env python3
"""RDS MySQL / DCS Redis 连通性自检

分三层报告，哪层失败就查手册对应章节：
  第 1 层 TCP 可达      → 失败 = 白名单 / VPC / 安全组（手册第 3 节）
  第 2 层 驱动+认证     → 失败 = 账号密码 / 端口 / 缺依赖（手册第 9 节）
  第 3 层 业务结构      → 失败 = 没建表 / 没跑 init.sql（手册第 5 节）

用法（在 ECS 上或本机都能跑）：
    python check_conn.py
    python check_conn.py --mysql-host xxx.rds.myhuaweicloud.com --redis-host 192.168.0.10
    python check_conn.py --tcp-only          # 只测网络，不装驱动也能跑

退出码：0 = 全绿；1 = 有硬失败；2 = 网络层就不通（先别查代码）
"""

from __future__ import annotations

import argparse
import os
import socket
import sys

OK, FAIL, SKIP = "[OK]  ", "[FAIL]", "[SKIP]"

EXPECTED_TABLES = ["elderly", "event", "baseline", "ticket", "feedback"]


# --------------------------------------------------------------------- 第 1 层
def tcp_check(host: str, port: int, timeout: float = 5.0) -> tuple[bool | None, str]:
    if not host or host.startswith("<"):
        return None, "未填写地址（用 --mysql-host / 环境变量 MYSQL_HOST 传入）"
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True, f"TCP 可达 {host}:{port}"
    except socket.timeout:
        return False, f"TCP 超时 {host}:{port} → 白名单没加该 IP / 不在同一 VPC / 安全组拦截"
    except ConnectionRefusedError:
        return False, f"连接被拒绝 {host}:{port} → 端口写错，或实例未运行"
    except OSError as exc:
        return False, f"网络错误 {host}:{port} → {exc}"


# --------------------------------------------------------------------- 第 2/3 层
def mysql_check(host, port, user, password, database) -> tuple[bool | None, str]:
    try:
        import pymysql
    except ImportError:
        return None, "未安装 pymysql，跳过（pip install pymysql cryptography）"

    hints = {
        1045: "账号或密码错；或该账号没有这个库的权限",
        1049: "数据库不存在 → 先 CREATE DATABASE elder_care 再跑 init.sql",
        2003: "端口/网络不通 → 回到第 1 层",
        2013: "连接超时 → 白名单或 VPC",
        2059: "认证插件问题 → 装 cryptography",
    }
    try:
        conn = pymysql.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            database=database or None,
            charset="utf8mb4",
            connect_timeout=5,
        )
    except pymysql.err.OperationalError as exc:
        code = exc.args[0] if exc.args else "?"
        msg = exc.args[1] if len(exc.args) > 1 else str(exc)
        return False, f"MySQL 连接失败 [{code}] {msg} → {hints.get(code, '看手册第 9 节')}"
    except Exception as exc:  # noqa: BLE001
        return False, f"MySQL 连接异常 → {exc}"

    try:
        with conn.cursor() as cur:
            cur.execute("SELECT VERSION(), @@character_set_server, @@time_zone")
            version, charset, tz = cur.fetchone()
            cur.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema=%s",
                (database,),
            )
            tables = [r[0] for r in cur.fetchall()]
    finally:
        conn.close()

    missing = [t for t in EXPECTED_TABLES if t not in tables]
    detail = f"MySQL {version} | 字符集={charset} | 时区={tz} | 表 {len(tables)} 张"
    if str(tz).upper() == "SYSTEM":
        detail += "（建议 RDS 参数组显式设为 +08:00，否则日报会跨天）"
    if missing:
        return False, detail + f" → 缺表：{', '.join(missing)}（跑 db/init.sql）"
    if charset.lower() != "utf8mb4":
        return False, detail + " → 字符集不是 utf8mb4，中文会出问题"
    return True, detail + " → 5 张表齐全"


def mysql_seed_check(host, port, user, password, database) -> tuple[bool | None, str]:
    try:
        import pymysql
    except ImportError:
        return None, "未安装 pymysql，跳过"
    try:
        conn = pymysql.connect(
            host=host, port=port, user=user, password=password, database=database,
            charset="utf8mb4", connect_timeout=5,
        )
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM elderly")
            n = cur.fetchone()[0]
        conn.close()
    except Exception as exc:  # noqa: BLE001
        return False, f"查演示数据失败 → {exc}"
    if n < 1:
        return False, "elderly 表为空 → init.sql 里的 INSERT 没执行"
    return True, f"老人档案 {n} 条（演示数据已就位）"


def redis_check(host, port, password) -> tuple[bool | None, str]:
    try:
        import redis
    except ImportError:
        return None, "未安装 redis，跳过（pip install redis）"

    try:
        client = redis.Redis(
            host=host,
            port=port,
            password=password or None,
            socket_connect_timeout=5,
            socket_timeout=5,
            decode_responses=True,
            protocol=2,   # 兼容 DCS Redis 5.0（不支持 RESP3）
        )
        pong = client.ping()
        info = client.info("server")
        client.set("__check__", "ok", ex=10)
        val = client.get("__check__")
        client.delete("__check__")
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        if "NOAUTH" in msg or "AUTH" in msg.upper():
            hint = "实例需要密码 → 设置 REDIS_PASSWORD"
        elif "refused" in msg.lower():
            hint = "地址/端口错，或不在同一 VPC"
        elif "Timeout" in msg or "timed out" in msg.lower():
            hint = "白名单 / VPC / 安全组"
        else:
            hint = "看手册第 9 节"
        return False, f"Redis 连接失败 → {msg} → {hint}"

    if not pong or val != "ok":
        return False, "Redis PING 通但读写异常"
    return True, f"Redis {info.get('redis_version')} | PING={pong} | 读写正常"


# --------------------------------------------------------------------- 主流程
def main() -> int:
    ap = argparse.ArgumentParser(description="RDS/DCS 连通性三层自检")
    ap.add_argument("--mysql-host", default=os.getenv("MYSQL_HOST", "127.0.0.1"))
    ap.add_argument("--mysql-port", type=int, default=int(os.getenv("MYSQL_PORT", "3306")))
    ap.add_argument("--mysql-user", default=os.getenv("MYSQL_USER", "elder"))
    ap.add_argument("--mysql-password", default=os.getenv("MYSQL_PASSWORD", "elder123"))
    ap.add_argument("--mysql-db", default=os.getenv("MYSQL_DB", "elder_care"))
    ap.add_argument("--redis-host", default=os.getenv("REDIS_HOST", "127.0.0.1"))
    ap.add_argument("--redis-port", type=int, default=int(os.getenv("REDIS_PORT", "6379")))
    ap.add_argument("--redis-password", default=os.getenv("REDIS_PASSWORD", ""))
    ap.add_argument("--tcp-only", action="store_true", help="只测网络层，不导入驱动")
    ap.add_argument("--timeout", type=float, default=5.0)
    args = ap.parse_args()

    print("=" * 72)
    print(f"目标 MySQL : {args.mysql_host}:{args.mysql_port}  db={args.mysql_db}  user={args.mysql_user}")
    print(f"目标 Redis : {args.redis_host}:{args.redis_port}")
    print("=" * 72)

    hard_fail = False
    net_fail = False
    layers: list[tuple[str, bool | None, str]] = []

    # 第 1 层：两个服务分别判定，一个不通不掩盖另一个的检查结果
    mysql_net, msg = tcp_check(args.mysql_host, args.mysql_port, args.timeout)
    layers.append(("1. TCP 可达 (MySQL)", mysql_net, msg))
    net_fail |= mysql_net is False

    redis_net, msg = tcp_check(args.redis_host, args.redis_port, args.timeout)
    layers.append(("1. TCP 可达 (Redis)", redis_net, msg))
    net_fail |= redis_net is False

    if not args.tcp_only:
        # 第 2 层：驱动 + 账号认证（各自独立，别互相拖累）
        if mysql_net:
            ok, msg = mysql_check(args.mysql_host, args.mysql_port, args.mysql_user,
                                  args.mysql_password, args.mysql_db)
            layers.append(("2. MySQL 驱动+认证", ok, msg))
            if ok:
                ok2, msg2 = mysql_seed_check(args.mysql_host, args.mysql_port, args.mysql_user,
                                             args.mysql_password, args.mysql_db)
                layers.append(("3. MySQL 业务结构", ok2, msg2))
        else:
            layers.append(("2. MySQL 驱动+认证", None, "网络层不通，跳过"))

        if redis_net:
            ok, msg = redis_check(args.redis_host, args.redis_port, args.redis_password)
            layers.append(("2. Redis 驱动+认证", ok, msg))
        else:
            layers.append(("2. Redis 驱动+认证", None, "网络层不通，跳过"))

    for name, ok, msg in layers:
        mark = OK if ok else (SKIP if ok is None else FAIL)
        print(f"{mark} {name:<22} {msg}")
        # 网络层失败只影响该服务，不算"账号/表结构"问题
        if ok is False and not name.startswith("1."):
            hard_fail = True

    print("-" * 72)
    if net_fail and hard_fail:
        print("结论：既有网络不通、也有账号/表结构问题。先修网络（手册第 3 节），再修账号（第 9 节）。")
        return 2
    if net_fail:
        print("结论：网络层有不通的（看上面 [FAIL] 那行是哪个服务）。手册第 3 节：白名单 / VPC / 安全组。")
        return 2
    if hard_fail:
        print("结论：网络通，问题在账号或表结构。对照手册第 9 节报错表。")
        return 1
    print("结论：全绿。可以启动后端了：uvicorn main:app --host 0.0.0.0 --port 8000")
    return 0


if __name__ == "__main__":
    sys.exit(main())
