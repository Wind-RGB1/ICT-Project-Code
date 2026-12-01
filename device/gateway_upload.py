#!/usr/bin/env python3
"""设备串口网关：把 STM32 串口吐出的检测结果转成事件，上传到云上系统。

用途：硬件（STM32 + MPU6050 等）没有联网能力时，用一台能上网的电脑/树莓派
      当网关，读串口 → 转 JSON → POST /api/events → 网站上立刻能看到。

串口协议（一行一条，字符串以 \\r\\n 结尾）：
    FALL,0.87,720        跌倒，置信度 0.87，静止 720 秒
    STATIC,2400          长时间静止 2400 秒
    ACTIVITY             正常活动
    NIGHT,300            夜间离床 300 秒

用法：
    # 真实串口（COM3 换成你的口；Linux 上是 /dev/ttyUSB0）
    python device/gateway_upload.py --serial COM3 --baud 115200 --base-url http://124.70.65.190

    # 没有硬件时先用模拟模式验证链路
    python device/gateway_upload.py --demo --base-url http://124.70.65.190

串口依赖：pip install pyserial（只有 --serial 模式需要）
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime

BASE = "http://127.0.0.1:8000"


def post_event(base: str, payload: dict) -> dict | None:
    url = base.rstrip("/") + "/api/events"
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        print(f"  ! HTTP {exc.code}: {exc.read().decode('utf-8', 'ignore')[:200]}")
    except Exception as exc:  # noqa: BLE001
        print(f"  ! 上传失败：{exc}")
    return None


def parse_line(line: str) -> dict | None:
    """把串口一行解析成事件字段；解析不了返回 None。"""
    line = line.strip()
    if not line:
        return None
    parts = [p.strip() for p in line.split(",")]
    kind = parts[0].upper()

    ev = {"event_type": None, "confidence": 0.0, "static_seconds": 0}
    if kind == "FALL":
        ev["event_type"] = "fall_detected"
        ev["confidence"] = float(parts[1]) if len(parts) > 1 and parts[1] else 0.0
        ev["static_seconds"] = int(float(parts[2])) if len(parts) > 2 and parts[2] else 0
    elif kind == "STATIC":
        ev["event_type"] = "static_too_long"
        ev["static_seconds"] = int(float(parts[1])) if len(parts) > 1 and parts[1] else 0
    elif kind == "NIGHT":
        ev["event_type"] = "night_wander"
        ev["static_seconds"] = int(float(parts[1])) if len(parts) > 1 and parts[1] else 0
    elif kind == "ACTIVITY":
        ev["event_type"] = "activity"
    else:
        print(f"  ? 无法识别：{line}")
        return None
    return ev


def build_payload(ev: dict, elderly_id: int, area: str) -> dict:
    return {
        "elderly_id": elderly_id,
        "event_type": ev["event_type"],
        "confidence": ev["confidence"],
        "area": area,
        "static_seconds": ev["static_seconds"],
        "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def run_demo(base: str, elderly_id: int, area: str) -> None:
    print("[模拟模式] 依次发送 FALL / STATIC / ACTIVITY，验证链路是否通")
    lines = ["FALL,0.87,720", "STATIC,2400", "ACTIVITY"]
    for line in lines:
        ev = parse_line(line)
        if not ev:
            continue
        payload = build_payload(ev, elderly_id, area)
        print(f"\n>> 串口行：{line}")
        print(f"   POST {base}/api/events  {json.dumps(payload, ensure_ascii=False)}")
        res = post_event(base, payload)
        if res:
            print(f"   分级：level={res.get('level')}  工单={res.get('ticket_id')}  "
                  f"去重={res.get('deduplicated')}\n   理由：{res.get('reason')}")
        time.sleep(1.2)


def run_serial(base: str, port: str, baud: int, elderly_id: int, area: str) -> None:
    try:
        import serial  # type: ignore
    except ImportError:
        print("缺少 pyserial：pip install pyserial")
        sys.exit(2)

    print(f"[串口模式] 打开 {port} @ {baud}，等待设备输出…（Ctrl+C 退出）")
    print("协议示例：FALL,0.87,720 / STATIC,2400 / ACTIVITY / NIGHT,300")
    with serial.Serial(port, baud, timeout=1) as ser:
        while True:
            raw = ser.readline()
            if not raw:
                continue
            line = raw.decode("utf-8", "ignore").strip()
            print(f"\n>> 收到：{line}")
            ev = parse_line(line)
            if not ev:
                continue
            payload = build_payload(ev, elderly_id, area)
            res = post_event(base, payload)
            if res:
                print(f"   分级：level={res.get('level')}  工单={res.get('ticket_id')}  "
                      f"去重={res.get('deduplicated')}")


def main() -> int:
    ap = argparse.ArgumentParser(description="设备串口网关：检测结果 → 云端事件")
    ap.add_argument("--base-url", default=BASE, help="云端地址，如 http://124.70.65.190")
    ap.add_argument("--serial", help="串口名，如 COM3 或 /dev/ttyUSB0")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--elderly-id", type=int, default=1001)
    ap.add_argument("--area", default="living_room",
                    choices=["living_room", "bedroom", "bathroom", "kitchen", "unknown"])
    ap.add_argument("--demo", action="store_true", help="模拟模式：不接硬件，发几条示例")
    args = ap.parse_args()

    if args.demo or not args.serial:
        run_demo(args.base_url, args.elderly_id, args.area)
        return 0
    run_serial(args.base_url, args.serial, args.baud, args.elderly_id, args.area)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n已退出")
