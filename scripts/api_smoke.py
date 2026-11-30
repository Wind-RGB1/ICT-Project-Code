#!/usr/bin/env python3
"""接口验收脚本：一条命令检查"告警—工单—处置—回流—日报—看板"是否完好。

D10 联调、D12 换机器复现、演示前 10 分钟，都跑这个。

用法：
    python scripts/api_smoke.py --base-url http://127.0.0.1:8000
    python scripts/api_smoke.py --base-url http://<ECS公网IP>          # 验云上
    python scripts/api_smoke.py --base-url http://127.0.0.1:8000 --keep  # 不清库

退出码 0 = 全部通过；非 0 = 有失败项（看 [FAIL] 行）。
注意：默认会调用 /api/demo/reset 清空事件/工单/反馈（保留老人档案）。
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime

BASE = "http://127.0.0.1:8000"
FAILS: list[str] = []
PASS_COUNT = 0


def call(method: str, path: str, body=None) -> tuple[int, object]:
    url = BASE.rstrip("/") + path
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "ignore")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, raw
    except urllib.error.URLError as exc:
        print(f"[FATAL] 连不上 {url}：{exc.reason}")
        print("        服务起了吗？确认 --base-url 和端口")
        sys.exit(2)


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS_COUNT
    if cond:
        PASS_COUNT += 1
        print(f"  [OK]   {name}")
    else:
        FAILS.append(name)
        print(f"  [FAIL] {name}" + (f"  -> {detail}" if detail else ""))


def section(title: str) -> None:
    print(f"\n[{title}]")


def main() -> int:
    global BASE
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default=BASE)
    ap.add_argument("--keep", action="store_true", help="不清空演示数据")
    args = ap.parse_args()
    BASE = args.base_url

    # ---------------------------------------------------------------- 0 健康
    section("0. 健康检查")
    code, h = call("GET", "/healthz")
    check("GET /healthz 返回 200", code == 200, str(h))
    if isinstance(h, dict):
        check("MySQL 连通", h.get("mysql") is True, str(h.get("mysql_error", "")))
        check("Redis 连通", h.get("redis") is True, str(h.get("redis_error", "")))
        check("整体状态 ok", h.get("status") == "ok", str(h.get("status")))
    else:
        print("[FATAL] healthz 返回异常，后续跳过")
        return 1

    if not args.keep:
        section("1. 重置演示数据")
        code, r = call("POST", "/api/demo/reset")
        check("POST /api/demo/reset", code == 200, str(r))

    # ---------------------------------------------------------------- 2 事件
    section("2. 事件上报与三级分级")
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    ev = {"elderly_id": 1001, "event_type": "fall_detected", "confidence": 0.87,
          "area": "living_room", "static_seconds": 720, "ts": now}
    code, r = call("POST", "/api/events", ev)
    check("POST /api/events 返回 200", code == 200, str(r))
    event_id = r.get("event_id") if isinstance(r, dict) else None
    ticket_id = r.get("ticket_id") if isinstance(r, dict) else None
    check("判定为三级紧急告警", isinstance(r, dict) and r.get("level") == 3, str(r))
    check("自动创建工单", bool(ticket_id), f"ticket_id={ticket_id}")
    check("非重复事件", isinstance(r, dict) and r.get("deduplicated") is False, str(r))

    section("3. 去重（5 分钟内同老人同类事件不重复建单）")
    code, r2 = call("POST", "/api/events", ev)
    check("重复上报被去重", isinstance(r2, dict) and r2.get("deduplicated") is True, str(r2))
    check("重复事件不建新工单", isinstance(r2, dict) and r2.get("ticket_id") is None, str(r2))

    # ---------------------------------------------------------------- 4 工单
    section("4. 工单闭环 + 误报回流")
    if ticket_id:
        code, r = call("POST", f"/api/tickets/{ticket_id}/accept", {"grid_worker": "网格员-王"})
        check("接单", code == 200, str(r))
        code, r = call("POST", f"/api/tickets/{ticket_id}/arrive")
        check("到场确认", code == 200, str(r))
        code, r = call("POST", f"/api/tickets/{ticket_id}/close",
                       {"result": "false_alarm", "note": "已到场，老人误触，非跌倒", "reporter": "网格员-王"})
        check("关闭并标记误报", code == 200, str(r))
        check("误报写入 feedback 表", isinstance(r, dict) and r.get("feedback_id"),
              f"feedback_id={r.get('feedback_id') if isinstance(r, dict) else None}")
        check("工单状态 closed", isinstance(r, dict) and r.get("status") == "closed", str(r))
        code, r = call("POST", f"/api/tickets/{ticket_id}/accept", {"grid_worker": "网格员-王"})
        check("重复接单被拒绝(409)", code == 409, f"code={code}")
    else:
        FAILS.append("工单流程（无 ticket_id，跳过）")

    section("5. 误报反馈接口")
    code, r = call("POST", "/api/feedback",
                   {"event_id": event_id, "is_false_alarm": True, "note": "人工复核：误报", "reporter": "网格员-王"})
    check("POST /api/feedback 返回 200", code == 200, str(r))
    code, r = call("POST", "/api/feedback", {"event_id": 999999, "is_false_alarm": True})
    check("不存在的事件返回 404", code == 404, f"code={code}")

    # ---------------------------------------------------------------- 6 家属端
    section("6. 家属端（脱敏 + 授权开关）")
    code, rep = call("GET", "/api/elderly/1001/daily-report")
    check("已授权老人可看日报", code == 200, str(rep))
    if isinstance(rep, dict):
        check("家属看到的是脱敏姓名", "**" in str(rep.get("display_name")), str(rep.get("display_name")))
        check("摘要非空", bool(rep.get("summary")), str(rep.get("summary")))
    code, rep = call("GET", "/api/elderly/1003/daily-report")
    check("未授权老人返回 200 但不含明细",
          code == 200 and isinstance(rep, dict) and rep.get("authorized") is False and rep.get("detail") == [],
          str(rep))
    code, r = call("GET", "/api/elderly/999999/daily-report")
    check("不存在的老人返回 404", code == 404, f"code={code}")

    # ---------------------------------------------------------------- 7 看板
    section("7. 社区看板与基线")
    code, m = call("GET", "/api/metrics/response")
    check("响应时效统计可用", code == 200 and isinstance(m, dict) and "tickets" in m, str(m))
    if isinstance(m, dict):
        check("能算出平均接单时长", m["tickets"].get("avg_accept_seconds") is not None, str(m["tickets"]))
    today = datetime.now().date().isoformat()
    code, b = call("POST", f"/api/baseline/rebuild?day={today}")
    check("基线重建成功", code == 200, str(b))
    if isinstance(b, dict):
        check("基线覆盖到演示老人", len(b.get("built") or []) >= 1, str(b))

    # ---------------------------------------------------------------- 汇总
    print("\n" + "=" * 60)
    if FAILS:
        print(f"失败 {len(FAILS)} 项 / 通过 {PASS_COUNT} 项：")
        for f in FAILS:
            print(f"  - {f}")
        return 1
    print(f"全部通过（{PASS_COUNT} 项）。演示链路完好。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
