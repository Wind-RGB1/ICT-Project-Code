#!/usr/bin/env python3
"""算法手联调示例：把你的模型输出的 confidence 打进业务系统，看分级结果。

你只需要改一个函数：my_model_predict()。
其余（读样本、发请求、打印判级结果）都是现成的。

用法：
    python algo/integrate_example.py --base-url http://127.0.0.1:8000
    python algo/integrate_example.py --base-url http://124.70.65.190 --reset
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime

BASE = "http://127.0.0.1:8000"
HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLES = os.path.join(HERE, "samples.csv")


# ============================================================================
#  ★ 这一块是你的：把模型的推理结果返回出来
# ============================================================================
def my_model_predict(sample: dict) -> tuple[str, float]:
    """输入一条样本特征，返回 (event_type, confidence)。

    sample 的字段来自 samples.csv：
        elderly_id, area, static_seconds, label（label 仅用于你自测对照）

    目前是占位规则 —— 先把链路跑通，再换成你的真实模型：

        # 例：把特征喂给训练好的模型
        # feats = build_features(sample)
        # logit = model(torch.tensor(feats))
        # return "fall_detected", float(torch.sigmoid(logit))

    event_type 取值：
        fall_detected  疑似跌倒
        static_too_long 长时间静止
        no_motion      无活动
        night_wander   夜间离床
        activity       正常活动
    """
    label = (sample.get("label") or "").strip().lower()
    static = int(sample.get("static_seconds") or 0)

    if label == "fall":
        # 占位：真实情况应由模型给出这个置信度
        return "fall_detected", 0.87
    if label == "static" or static >= 1800:
        return "static_too_long", 0.0
    return "activity", 0.0


# ============================================================================
#  以下不用改
# ============================================================================
def call(method: str, path: str, body=None, timeout: int = 15):
    url = BASE.rstrip("/") + path
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "ignore")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, raw
    except urllib.error.URLError as exc:
        print(f"连不上 {url}：{exc.reason}")
        print("后端起了吗？uvicorn main:app --port 8000；或改用 --base-url http://124.70.65.190")
        sys.exit(2)


def load_samples() -> list[dict]:
    if not os.path.exists(SAMPLES):
        print(f"缺少样本文件：{SAMPLES}")
        sys.exit(2)
    with open(SAMPLES, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main() -> int:
    global BASE
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default=BASE)
    ap.add_argument("--reset", action="store_true", help="先重置演示数据")
    ap.add_argument("--gap", type=float, default=0.0, help="每条之间间隔秒数（避开 5 分钟去重时填 0）")
    args = ap.parse_args()
    BASE = args.base_url

    code, health = call("GET", "/healthz")
    print(f"[环境] {BASE}  healthz={code}  mysql={health.get('mysql')}  redis={health.get('redis')}")
    if code != 200 or not health.get("mysql"):
        print("[!] 数据库没连通，先解决环境再联调（工程侧跑 python scripts/check_conn.py）")
        return 1

    if args.reset:
        call("POST", "/api/demo/reset")
        print("[环境] 演示数据已重置")

    samples = load_samples()
    print(f"\n[模型] 共 {len(samples)} 条样本，开始逐条推理并上报\n")
    print(f"{'#':>2}  {'event_type':<16}{'confidence':>11}  {'level':>5}  {'ticket':>6}  reason")
    print("-" * 96)

    import time

    for i, s in enumerate(samples, 1):
        event_type, confidence = my_model_predict(s)
        payload = {
            "elderly_id": int(s.get("elderly_id") or 1001),
            "event_type": event_type,
            "confidence": float(confidence),
            "area": s.get("area") or "unknown",
            "static_seconds": int(s.get("static_seconds") or 0),
            "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
        code, res = call("POST", "/api/events", payload)
        if code != 200:
            print(f"{i:>2}  上报失败 code={code} {res}")
            continue
        print(
            f"{i:>2}  {event_type:<16}{confidence:>11.3f}  "
            f"{res.get('level', 0):>5}  {str(res.get('ticket_id')):>6}  {res.get('reason', '')}"
        )
        if args.gap:
            time.sleep(args.gap)

    code, tickets = call("GET", "/api/tickets?status=pending")
    if code == 200:
        print(f"\n[结果] 当前待处理工单 {len(tickets)} 条"
              + (f"，首个：老人 {tickets[0].get('elderly_name')} / level {tickets[0].get('level')}" if tickets else ""))
    print("\n提示：level≥2 才会自动建单；5 分钟内同老人同类事件会被去重，属正常。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
