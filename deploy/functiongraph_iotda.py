# ============================================================================
# FunctionGraph 函数：IoTDA 事件 → 转发到 ECS 业务 API
#
# 用途：让"设备经 IoTDA 上报"这条真实链路跑通（D2 验收用）。
# 业务逻辑不放在这里 —— 这里只做报文转发，出问题好排查。
#
# 部署步骤：
#   1. 函数工作流 FunctionGraph → 创建函数
#      - 运行时：Python 3.9 / 3.10
#      - 代码：本文件内容（入口 handler）
#      - 环境变量：BACKEND_URL =
#          http://124.70.65.190/api/iotda          ← 走公网（最简单，不用配 VPC）
#          http://192.168.0.93:8000/api/iotda      ← 走内网（需给函数配 VPC，答辩更漂亮）
#      - 超时：30 秒（默认 3 秒不够，冷启动会失败）
#   2. 触发器：选 IoTDA → 选择你的实例/产品 → 事件类型订阅
#   3. 在 IoTDA 控制台用"设备模拟器/在线调试"发一条事件，看 ECS 上 /api/events 是否多数据
#
# 注意：函数必须能访问 BACKEND_URL。走公网要确保 ECS 安全组 80 对 0.0.0.0/0 开放（已开）。
# ============================================================================

import json
import os
import urllib.error
import urllib.request

BACKEND_URL = os.environ.get("BACKEND_URL", "http://124.70.65.190/api/iotda")


def handler(event, context):
    """FunctionGraph 入口。event 就是 IoTDA 转发过来的报文（dict）。"""
    payload = json.dumps(event, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        BACKEND_URL,
        data=payload,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read().decode("utf-8")
            print(f"[forward] {resp.status} <- {BACKEND_URL}")
            return {"statusCode": resp.status, "body": body}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "ignore")
        print(f"[forward] HTTP {exc.code} <- {BACKEND_URL}: {detail}")
        return {"statusCode": exc.code, "body": detail}
    except Exception as exc:  # noqa: BLE001
        print(f"[forward] ERROR <- {BACKEND_URL}: {exc}")
        return {"statusCode": 502, "body": str(exc)}
