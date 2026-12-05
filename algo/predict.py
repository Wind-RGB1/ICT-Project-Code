#!/usr/bin/env python3
"""算法侧交付：事件置信度推理（confidence）。

【给算法手的说明】
这个文件已经搭好骨架，你只需要：
  1. 实现 predict() 里的判断逻辑（规则版或模型版都行）
  2. 填好 阈值提案.json
  3. 跑通 `python algo/predict.py --selftest`，然后把结果发到群里

完成后工程会：
  - 用你的 confidence 替换系统里的模拟值
  - 把你的阈值写入 backend/rules.json 并热加载

判断标准（初赛）：能把"跌倒/长时间静止/正常活动"区分开即可，不要求高精度。
"""

from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
THRESHOLD_FILE = os.path.join(HERE, "阈值提案.json")
SAMPLES_FILE = os.path.join(HERE, "samples.csv")


# ============================================================================
# ★ 需要你实现的部分：把一条样本变成 (event_type, confidence)
# ============================================================================
def predict(sample: dict) -> tuple[str, float]:
    """输入一条设备样本，返回 (事件类型, 置信度 0—1)。

    sample 字段（来自 samples.csv，或真实设备上报）：
        elderly_id      老人ID
        area            区域 living_room/bedroom/bathroom/kitchen
        static_seconds  静止时长（秒）
        impact_g        冲击峰值（g，MPU6050 加速度突变峰值，可选）
        tilt_deg        倾斜角（度，可选）
        label           标称类型（仅自测对照用，别在预测里作弊）

    可用的阈值（由 阈值提案.json 提供）：
        fall_conf_high / fall_conf_mid / static_minutes_level1
    """
    # ---------- 下面是"规则版"占位实现，换成你的逻辑 ----------
    impact = float(sample.get("impact_g") or 0)
    tilt = float(sample.get("tilt_deg") or 0)
    static = int(sample.get("static_seconds") or 0)

    # 规则思路（可改）：
    #   真跌倒：冲击峰值大（自由落体后着地）+ 之后静止 + 身体接近水平
    #   坐下/蹲下：有冲击但不够大，倾斜角达不到水平
    #   静止超时：无冲击、长时间不动
    if impact >= 2.5 and tilt >= 60 and static >= 600:
        return "fall_detected", 0.90
    if impact >= 2.5 and tilt >= 60:
        return "fall_detected", 0.78
    if impact >= 2.0 and tilt >= 55:
        return "fall_detected", 0.65
    if static >= 1800:
        return "static_too_long", 0.0
    if impact <= 0.5 and static < 60:
        return "activity", 0.0
    return "activity", 0.0
    # ---------- 换成你的实现后，把上面整段替换掉 ----------


# ============================================================================
#  以下是自测工具，不需要改
# ============================================================================
def load_thresholds() -> dict:
    if not os.path.exists(THRESHOLD_FILE):
        print(f"[warn] 缺少 {THRESHOLD_FILE}，使用默认阈值")
        return {"fall_conf_high": 0.80, "fall_conf_mid": 0.60, "static_minutes_level1": 20}
    with open(THRESHOLD_FILE, encoding="utf-8") as f:
        raw = json.load(f)
    # 过滤掉 _填写说明/_交付要求 这类注释键，只保留数值配置
    return {k: v for k, v in raw.items() if not k.startswith("_")}


def load_samples() -> list[dict]:
    import csv

    if not os.path.exists(SAMPLES_FILE):
        return []
    with open(SAMPLES_FILE, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def selftest() -> int:
    samples = load_samples()
    if not samples:
        print(f"缺少样本文件：{SAMPLES_FILE}")
        return 2

    thresholds = load_thresholds()
    print(f"阈值：{thresholds}")
    print(f"{'#':>2}  {'label':<10}{'predict':<18}{'conf':>6}  判定")
    print("-" * 70)
    hit = 0
    for i, s in enumerate(samples, 1):
        etype, conf = predict(s)
        label = (s.get("label") or "").strip()
        # 粗判：label=fall 要求 fall_detected；label=activity 要求非 fall
        ok = (label == "fall" and etype == "fall_detected") or (
            label != "fall" and etype != "fall_detected"
        )
        hit += 1 if ok else 0
        print(f"{i:>2}  {label:<10}{etype:<18}{conf:>6.3f}  {'OK' if ok else '不一致'}")
    print("-" * 70)
    print(f"粗一致率：{hit}/{len(samples)}")
    print("\n提示：这只是自测，正式指标要写进《数据集与模型说明》给产品手。")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="事件置信度推理（算法侧交付）")
    ap.add_argument("--selftest", action="store_true", help="用 samples.csv 自测")
    ap.add_argument(
        "--sample",
        help="单条样本，用 k=v 形式避免引号问题，例如 impact_g=2.8,tilt_deg=70,static_seconds=700",
    )
    ap.add_argument("--sample-json", help="单条样本的 JSON 文件路径")
    args = ap.parse_args()

    if args.selftest:
        return selftest()

    sample = None
    if args.sample_json:
        with open(args.sample_json, encoding="utf-8") as f:
            sample = json.load(f)
    elif args.sample:
        sample = {}
        for part in args.sample.split(","):
            if "=" not in part:
                continue
            k, v = part.split("=", 1)
            sample[k.strip()] = v.strip()
    if sample is not None:
        etype, conf = predict(sample)
        print(json.dumps({"event_type": etype, "confidence": conf}, ensure_ascii=False))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
