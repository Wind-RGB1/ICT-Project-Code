#!/usr/bin/env python3
"""智慧养老守护云 · 事件模拟器（演示 / 联调 / 复现都用它）

只用标准库，不装依赖也能跑。

用法：
    python simulate.py                                  # 默认打本机 8000
    python simulate.py --base-url http://1.2.3.4       # 打云上 ECS
    python simulate.py --reset                          # 先清库再演（演示当天最常用）
    python simulate.py --scenario static --reset        # 只演"长时间静止"
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime

DEFAULT_BASE = "http://127.0.0.1:8000"
BASE = DEFAULT_BASE

SCENARIOS = {
    "demo": {"elderly_id": 1001, "event_type": "fall_detected", "confidence": 0.87,
             "area": "living_room", "static_seconds": 720},
    "static": {"elderly_id": 1002, "event_type": "static_too_long", "confidence": 0.0,
               "area": "bedroom", "static_seconds": 3600},
    "activity": {"elderly_id": 1001, "event_type": "activity", "confidence": 0.0,
                 "area": "living_room", "static_seconds": 0},
}


def call(method: str, path: str, body=None):
    url = BASE.rstrip("/") + path
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "ignore")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, raw
    except urllib.error.URLError as exc:
        print(f"  ✗ 连不上 {url}：{exc.reason}")
        print("    服务起了吗？docker compose up -d && uvicorn main:app --port 8000")
        sys.exit(2)


def ok(step: str, detail: str = "") -> None:
    print(f"  ✓ {step}" + (f" —— {detail}" if detail else ""))


def fail(step: str, detail: str = "") -> None:
    print(f"  ✗ {step}" + (f" —— {detail}" if detail else ""))
    sys.exit(1)


def show(title: str) -> None:
    print(f"\n[{title}]")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default=DEFAULT_BASE)
    ap.add_argument("--reset", action="store_true", help="先重置演示数据")
    ap.add_argument("--scenario", default="demo", choices=sorted(SCENARIOS))
    ap.add_argument("--worker", default="网格员-王")
    args = ap.parse_args()

    global BASE
    BASE = args.base_url

    show(f"0. 健康检查 {BASE}")
    code, health = call("GET", "/healthz")
    if code != 200:
        fail("服务不可用", str(health))
    ok("服务在线", f"mysql={health.get('mysql')} redis={health.get('redis')} status={health.get('status')}")

    if args.reset:
        show("1. 重置演示数据")
        code, res = call("POST", "/api/demo/reset")
        if code != 200:
            fail("重置失败", str(res))
        ok("已重置", res.get("message", ""))

    show("2. 老人档案")
    code, people = call("GET", "/api/elderly")
    if code != 200:
        fail("查档案失败", str(people))
    ok(f"{len(people)} 位老人", "、".join(f"{p['name']}({p['room']})" for p in people))

    event = dict(SCENARIOS[args.scenario])
    event["ts"] = datetime.now().astimezone().isoformat(timespec="seconds")

    show("3. 上报事件")
    print(f"    {json.dumps(event, ensure_ascii=False)}")
    code, res = call("POST", "/api/events", event)
    if code != 200:
        fail("上报失败", str(res))
    ok(f"event_id={res['event_id']} level={res['level']}", res["reason"])

    show("4. 分级结果")
    if res["level"] >= 3:
        ok("判定为【紧急】三级告警")
    elif res["level"] == 2:
        ok("判定为【关注】二级告警")
    elif res["level"] == 1:
        ok("判定为【提醒】一级告警")
    else:
        print("    （本次为正常事件，不建单）")

    if res["ticket_id"]:
        show("5. 自动建单")
        ok(f"ticket_id={res['ticket_id']}", "FunctionGraph/业务侧已自动创建工单，Redis 待办已更新")
        code, tickets = call("GET", "/api/tickets?status=pending")
        ok(f"待办列表 {len(tickets)} 条", f"首个工单：{tickets[0]['elderly_name'] if tickets else '-'}")

        show("6. 网格员处置：接单 → 到场 → 转人工确认")
        code, _ = call("POST", f"/api/tickets/{res['ticket_id']}/accept", {"grid_worker": args.worker})
        if code != 200:
            fail("接单失败", str(_))
        ok("已接单", args.worker)
        code, t = call("POST", f"/api/tickets/{res['ticket_id']}/arrive")
        if code != 200:
            fail("到场确认失败", str(t))
        ok("已到场", t.get("arrived_at", ""))
        code, t = call("POST", f"/api/tickets/{res['ticket_id']}/close",
                       {"result": "handled", "note": "已到场，老人意识清醒，无需送医", "reporter": args.worker})
        if code != 200:
            fail("关闭失败", str(t))
        ok("已关闭并回填处置记录", f"status={t['status']} result={t['result']}")

    show("7. 去重验证（5 分钟内同老人同类事件不应重复建单）")
    event2 = dict(event)
    code, res2 = call("POST", "/api/events", event2)
    if code != 200:
        fail("重复上报失败", str(res2))
    if res2["deduplicated"] and res2["ticket_id"] is None:
        ok("已去重", f"event_id={res2['event_id']} 未重复建单")
    else:
        print(f"    ⚠ 未命中去重（ticket_id={res2['ticket_id']}）——若前面刚重置过属正常，检查 Redis 是否连接成功")

    show("8. 家属端：安心日报（脱敏）")
    code, rep = call("GET", "/api/elderly/1001/daily-report")
    if code != 200:
        fail("日报失败", str(rep))
    ok("日报生成", rep["summary"])
    print(f"    家属可见姓名：{rep['display_name']}  授权状态：{rep['authorized']}")

    show("9. 社区看板：响应时效")
    code, m = call("GET", "/api/metrics/response")
    if code != 200:
        fail("统计失败", str(m))
    tk = m["tickets"]
    ok(f"工单 {tk['total']} 单 / 已关闭 {tk['closed']} / 待处理 {tk['pending']}")
    ok("平均接单时长", f"{tk['avg_accept_seconds']} 秒" if tk["avg_accept_seconds"] is not None else "暂无")
    ok("平均闭环时长", f"{tk['avg_close_seconds']} 秒" if tk["avg_close_seconds"] is not None else "暂无")

    if args.scenario != "activity":
        show("10. 行为基线重建（正式环境用每天 02:00 定时任务跑；这里传 --day 便于当场看到结果）")
        today = datetime.now().date().isoformat()
        code, b = call("POST", f"/api/baseline/rebuild?day={today}")
        if code == 200:
            ok("基线已更新", f"stat_date={b['stat_date']} 覆盖 {len(b['built'])} 位老人")
            for row in b["built"]:
                print(f"    老人 {row['elderly_id']}：活动 {row['active_minutes']} 分钟 / "
                      f"常用区域 {row['usual_area']} / 最长静止 {row['max_static_minutes']} 分钟")
        else:
            print(f"    ⚠ 基线重建失败：{b}")

    print("\n全链路走通。演示前记得：POST /api/demo/reset 复位，再连跑 3 遍。")


if __name__ == "__main__":
    main()
