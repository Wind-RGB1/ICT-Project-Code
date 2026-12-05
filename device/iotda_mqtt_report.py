#!/usr/bin/env python3
"""通过真实 MQTT 连接华为云 IoTDA，上报一条属性（模拟设备行为）。

为什么需要它：你这版 IoTDA 控制台没有「设备模拟器」，而设备一直显示"未激活"。
用这个脚本走标准 MQTT 接入，设备会真正上线、变"在线"，数据也真正进入 IoTDA。

依赖：
    pip install paho-mqtt

用法（三个参数从 IoTDA 控制台复制）：
    python device/iotda_mqtt_report.py ^
        --host xxxxx.st1.iotda-device.cn-north-4.myhuaweicloud.com ^
        --device-id 6a1b2c3d4e5f... ^
        --secret 0f1e2d3c4b5a... ^
        --elderly-id 1001 --event-type fall_detected --confidence 0.87

参数来源：
    --host      IoTDA 总览/实例详情 →「接入信息」→ MQTT 接入地址（不带端口）
    --device-id 设备列表 → 点设备 → 设备ID
    --secret    设备详情 → 密钥（Secret，点👁显示）

认证算法（华为 IoTDA 要求）：
    timestamp = UTC 时间，格式 yyyyMMddHH
    clientId  = {deviceId}_0_0_{timestamp}
    username  = {deviceId}
    password  = Base64( HMAC-SHA256(deviceSecret, timestamp) )
如果连不上（返回 4: Bad username or password），可以加 --ts-mode local 或用
--password-encoding hex 再试，脚本会把尝试结果打印出来。
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import sys
import time
from datetime import datetime, timezone


def make_credentials(device_id: str, secret: str, ts_mode: str = "utc", encoding: str = "hex",
                     sign_type: str = "0"):
    """按华为 IoTDA 官方规范生成鉴权参数。

    官方文档（设备连接鉴权）：
      ClientId = {deviceId}_0_{密码签名类型}_{时间戳}
                 密码签名类型：0 = HMACSHA256 不校验时间戳；1 = 校验时间戳
      时间戳   = UTC 时间，格式 YYYYMMDDHH
      UserName = deviceId
      Password = HMACSHA256(secret, 时间戳)，结果为 64 位十六进制字符串
    """
    now = datetime.now(timezone.utc) if ts_mode == "utc" else datetime.now()
    timestamp = now.strftime("%Y%m%d%H")
    # ⚠ 注意参数顺序：华为规定「以 secret 为内容、时间戳为密钥」
    #   即 HMAC-SHA256(key=时间戳, message=secret)，且结果是 64 位十六进制字符串。
    #   已用官方样例验证：key=2025041401, msg=12345678 → c75150e6…820a
    digest = hmac.new(timestamp.encode("utf-8"), secret.encode("utf-8"), hashlib.sha256).digest()
    if encoding == "hex":
        password = digest.hex()
    else:
        password = base64.b64encode(digest).decode("ascii")
    client_id = f"{device_id}_0_{sign_type}_{timestamp}"
    return client_id, device_id, password, timestamp


def main() -> int:
    ap = argparse.ArgumentParser(description="IoTDA MQTT 属性上报（真实接入）")
    ap.add_argument("--host", required=True, help="MQTT 接入地址（不带端口）")
    ap.add_argument("--port", type=int, default=1883, help="1883 或 8883(TLS)")
    ap.add_argument("--device-id", required=True)
    ap.add_argument("--secret", required=True)
    ap.add_argument("--service-id", default="elderlyMonitor")
    ap.add_argument("--elderly-id", type=int, default=1001)
    ap.add_argument("--event-type", default="fall_detected")
    ap.add_argument("--confidence", type=float, default=0.87)
    ap.add_argument("--area", default="living_room")
    ap.add_argument("--static-seconds", type=int, default=720)
    ap.add_argument("--ts-mode", choices=["utc", "local"], default="utc")
    ap.add_argument("--password-encoding", choices=["hex", "b64"], default="hex",
                    help="华为规范是 64 位十六进制，默认 hex")
    ap.add_argument("--sign-type", choices=["0", "1"], default="0",
                    help="0=HMACSHA256 不校验时间戳；1=校验时间戳")
    ap.add_argument("--stay", type=int, default=0,
                    help="上报成功后保持连接多少秒（用于在控制台截图看到设备「在线」）")
    ap.add_argument("--tls", action="store_true", help="端口 8883 时使用")
    ap.add_argument("--ipv4", action="store_true", default=True,
                    help="强制 IPv4（默认开启；部分网络 IPv6 不通会导致连接超时）")
    ap.add_argument("--ipv6", action="store_true", help="允许 IPv6（覆盖默认的强制 IPv4）")
    args = ap.parse_args()

    try:
        import paho.mqtt.client as mqtt
    except ImportError:
        print("缺少 paho-mqtt：pip install paho-mqtt")
        return 2

    # 部分校园网/移动网络 IPv6 不通，paho 会优先尝试 AAAA 记录导致超时。
    # 这里只保留 IPv4 解析结果。
    if args.ipv4 and not args.ipv6:
        import socket as _socket

        _orig_getaddrinfo = _socket.getaddrinfo

        def _ipv4_only(host, port, family=0, type=0, proto=0, flags=0):
            results = _orig_getaddrinfo(host, port, family, type, proto, flags)
            v4 = [r for r in results if r[0] == _socket.AF_INET]
            return v4 or results

        _socket.getaddrinfo = _ipv4_only  # type: ignore[assignment]
        print("[网络] 已强制 IPv4 解析")

    client_id, username, password, timestamp = make_credentials(
        args.device_id, args.secret, args.ts_mode, args.password_encoding, args.sign_type
    )
    print(f"[认证] timestamp={timestamp}")
    print(f"[认证] clientId={client_id}")
    print(f"[认证] username={username}")
    print(f"[认证] password={password[:16]}…（{args.password_encoding}）")

    topic = f"$oc/devices/{args.device_id}/sys/properties/report"
    payload = json.dumps(
        {
            "services": [
                {
                    "service_id": args.service_id,
                    "properties": {
                        "elderly_id": args.elderly_id,
                        "event_type": args.event_type,
                        "confidence": args.confidence,
                        "area": args.area,
                        "static_seconds": args.static_seconds,
                    },
                }
            ]
        },
        ensure_ascii=False,
    )
    print(f"[上报] topic={topic}")
    print(f"[上报] payload={payload}")

    rc_holder = {"connected": False, "published": False, "error": None}

    def _rc_value(reason_code):
        return getattr(reason_code, "value", reason_code)

    def on_connect(client, userdata, flags, reason_code, properties=None):
        print(f"[连接] CONNACK rc={reason_code}（0=成功，4/5=用户名密码错误）")
        if _rc_value(reason_code) == 0:
            rc_holder["connected"] = True
            client.publish(topic, payload, qos=1)
        else:
            rc_holder["error"] = f"CONNACK {reason_code}"
            client.disconnect()

    def on_publish(client, userdata, mid, reason_code=None, properties=None):
        print(f"[上报] PUBACK 已确认（mid={mid}）→ IoTDA 已收到数据")
        rc_holder["published"] = True

    # paho-mqtt 2.x 默认用 deprecated 的 Callback API v1，必须显式声明 v2
    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=client_id,
        protocol=mqtt.MQTTv311,
    )
    client.username_pw_set(username, password)
    if args.tls or args.port == 8883:
        client.tls_set()
    client.on_connect = on_connect
    client.on_publish = on_publish

    print(f"[连接] {args.host}:{args.port} …")
    try:
        client.connect(args.host, args.port, keepalive=60)
    except Exception as exc:  # noqa: BLE001
        print(f"[连接] 失败：{exc}")
        print("    检查：地址是否复制完整、端口 1883 是否被本地网络拦截（可试 8883+TLS）")
        return 1

    client.loop_start()
    deadline = time.time() + 15
    while time.time() < deadline and not rc_holder["published"] and not rc_holder["error"]:
        time.sleep(0.2)

    if rc_holder["published"]:
        print("\n✅ 上报成功。设备此刻在 IoTDA 上是「在线」状态。")
        if args.stay > 0:
            print(f"   保持连接 {args.stay} 秒（方便你在控制台截图看到「在线」），Ctrl+C 可提前退出…")
            try:
                time.sleep(args.stay)
            except KeyboardInterrupt:
                pass
        client.disconnect()
        client.loop_stop()
        print("   已断开。数据已上云，接下来检查转发规则是否生效。")
        return 0

    client.disconnect()
    client.loop_stop()

    if rc_holder["error"]:
        print(f"\n❌ 连接被拒：{rc_holder['error']}")
        print("   若是 4/5（用户名或密码错误），换参数重试：")
        print("     --ts-mode local           # 用本地时间生成时间戳")
        print("     --password-encoding hex   # 密码改用十六进制")
        return 1
    print("\n❌ 15 秒内没收到 PUBACK（可能网络不通或认证被拒）")
    return 1


if __name__ == "__main__":
    sys.exit(main())
