"""智慧养老守护云 · 后端骨架 v0.1

定位：D1 就能跑起来的「事件 → 分级 → 建单 → 处置 → 回流」最小闭环。
不是终版。字段契约见 00_工程执行清单.md 第 6 节。

运行（本机先 docker compose up -d）：
    pip install -r requirements.txt
    uvicorn main:app --host 0.0.0.0 --port 8000 --reload

自检：
    curl http://127.0.0.1:8000/healthz
    python ../simulator/simulate.py --base-url http://127.0.0.1:8000
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from typing import Any

import pymysql
import redis
from fastapi import FastAPI, HTTPException, Path, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from pymysql.cursors import DictCursor
from redis.backoff import NoBackoff
from redis.retry import Retry

# --------------------------------------------------------------------------- 配置
MYSQL_HOST = os.getenv("MYSQL_HOST", "127.0.0.1")
REDIS_HOST = os.getenv("REDIS_HOST", "127.0.0.1")

DB_CONF: dict[str, Any] = dict(
    host=MYSQL_HOST,
    port=int(os.getenv("MYSQL_PORT", "3306")),
    user=os.getenv("MYSQL_USER", "elder"),
    password=os.getenv("MYSQL_PASSWORD", "elder123"),
    database=os.getenv("MYSQL_DB", "elder_care"),
    charset="utf8mb4",
    cursorclass=DictCursor,
    autocommit=False,
    connect_timeout=5,
    read_timeout=10,   # 防止 RDS 网络抖动时请求无限挂住
    write_timeout=10,
    # 每条连接进来先钉死时区：RDS 参数组默认可能是 UTC/SYSTEM，
    # 不设的话 NOW() 与日报按天统计会跨天错时。
    init_command="SET time_zone = '+08:00'",
)

# ⚠ 必须显式关掉重试并设连接超时：
#   redis-py 默认会重试约 27 秒才抛错，DCS 白名单配错时整个 API 会"假死"。
REDIS_CLIENT = redis.Redis(
    host=REDIS_HOST,
    port=int(os.getenv("REDIS_PORT", "6379")),
    password=os.getenv("REDIS_PASSWORD") or None,
    db=int(os.getenv("REDIS_DB", "0")),
    decode_responses=True,
    socket_connect_timeout=2,
    socket_timeout=2,
    retry=Retry(NoBackoff(), 0),
    health_check_interval=30,
    protocol=2,   # DCS Redis 5.0 不支持 RESP3 的 HELLO，显式用 RESP2 避免降级告警
)

DEMO_MODE = os.getenv("DEMO_MODE", "1") == "1"

# --------------------------------------------------------------------------- 告警阈值配置
# 规则外置到 rules.json：算法/产品同学调阈值不用改代码、不用重新部署。
# 优先级：rules.json（最高） > 环境变量 > 内置默认值。
# 改完调用 POST /api/rules/reload 热加载，无需重启服务。
RULES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rules.json")
DEFAULT_RULES: dict[str, float] = {
    "fall_conf_high": 0.80,            # 跌倒置信度 ≥ 该值 + 静止达标 → 三级紧急
    "fall_conf_mid": 0.60,             # 跌倒置信度 ≥ 该值 → 二级关注
    "static_seconds_emergency": 600,   # 三级紧急要求的静止时长（秒）
    "static_minutes_level1": 20,       # 无跌倒但静止超过该分钟数 → 一级提醒
    "dedup_window_seconds": 300,       # 同老人同类事件去重窗口（秒）
}
_RULE_CASTERS = {
    "fall_conf_high": float,
    "fall_conf_mid": float,
    "static_seconds_emergency": int,
    "static_minutes_level1": int,
    "dedup_window_seconds": int,
}
_RULE_ENV = {
    "fall_conf_high": "FALL_CONF_HIGH",
    "fall_conf_mid": "FALL_CONF_MID",
    "static_seconds_emergency": "STATIC_SECONDS_EMERGENCY",
    "static_minutes_level1": "STATIC_MINUTES_LEVEL1",
    "dedup_window_seconds": "DEDUP_WINDOW_SECONDS",
}


def _load_rules() -> dict[str, float]:
    """按「内置默认值 → 环境变量 → rules.json」三层合并。"""
    rules: dict[str, float] = dict(DEFAULT_RULES)

    for key, env_name in _RULE_ENV.items():
        raw = os.getenv(env_name)
        if raw not in (None, ""):
            try:
                rules[key] = _RULE_CASTERS[key](raw)
            except (TypeError, ValueError):
                print(f"[rules] 环境变量 {env_name}={raw!r} 非法，已忽略")

    if os.path.exists(RULES_PATH):
        try:
            with open(RULES_PATH, encoding="utf-8") as fh:
                data = json.load(fh)
            for key, caster in _RULE_CASTERS.items():
                if key in data:
                    rules[key] = caster(data[key])
        except Exception as exc:  # noqa: BLE001 - 配置写错不能拖垮服务
            print(f"[rules] 读取 {RULES_PATH} 失败，沿用默认/环境变量：{exc}")

    return rules


RULES = _load_rules()

AREA_WORKER = {
    "living_room": "网格员-王",
    "bedroom": "网格员-王",
    "bathroom": "网格员-李",
    "kitchen": "网格员-李",
    "unknown": "网格员-王",
}
AREA_CN = {
    "living_room": "客厅",
    "bedroom": "卧室",
    "bathroom": "卫生间",
    "kitchen": "厨房",
    "unknown": "室内",
}
TYPE_CN = {
    "fall_detected": "疑似跌倒",
    "static_too_long": "长时间静止",
    "no_motion": "无活动",
    "night_wander": "夜间离床",
    "activity": "正常活动",
}

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
SWAGGER_DIR = os.path.join(STATIC_DIR, "swagger")

app = FastAPI(
    title="智慧养老守护云 API",
    version="0.1.0",
    description=(
        "面向社区养老的**异常行为守护**接口服务。\n\n"
        "**主链路**：设备事件上报 → 个人基线比对 → 三级告警分级 → 5 分钟去重 → 自动生成工单 → "
        "网格员接单/到场/处置 → 误报回流 → 家属端脱敏日报 → 社区响应时效看板。\n\n"
        "**演示三步**：① `POST /api/demo/reset` 复位数据；② `POST /api/events` 上报跌倒事件；"
        "③ 依次调用工单接单/到场/关闭，再看家属端日报与看板统计。\n\n"
        "数据存储：RDS for MySQL 5 张表 + DCS Redis（去重窗口 / 待办队列）。"
    ),
    openapi_tags=[
        {"name": "事件", "description": "设备/模拟器事件上报、IoTDA 接入、事件查询"},
        {"name": "工单", "description": "网格员工单闭环：接单 → 到场 → 处置关闭 / 误报标记"},
        {"name": "家属端", "description": "老人档案与家属端脱敏日报"},
        {"name": "社区看板", "description": "响应时效、事件分级统计、行为基线"},
        {"name": "运维", "description": "健康检查与演示数据复位"},
    ],
    # 自己接管 /docs：FastAPI 默认从 cdn.jsdelivr.net 加载 Swagger UI 的 JS/CSS，
    # 国内网络下 jsdelivr 常常连不上 → 页面只有标题、正文一片白。改为本地自托管。
    docs_url=None,
    redoc_url=None,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 演示期放开；正式版收敛到前端域名
    allow_methods=["*"],
    allow_headers=["*"],
)

if os.path.isdir(STATIC_DIR):
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def _docs_asset(name: str, cdn: str) -> str:
    """优先用本地自托管的前端资源；本地没有才退回 CDN。"""
    return f"/static/swagger/{name}" if os.path.exists(os.path.join(SWAGGER_DIR, name)) else cdn


@app.get("/docs", include_in_schema=False)
def swagger_docs():
    response = get_swagger_ui_html(
        openapi_url=app.openapi_url,
        title=f"{app.title} - 接口文档",
        swagger_js_url=_docs_asset(
            "swagger-ui-bundle.js",
            "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui-bundle.js",
        ),
        swagger_css_url=_docs_asset(
            "swagger-ui.css",
            "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui.css",
        ),
        swagger_ui_parameters={
            "docExpansion": "list",        # 默认展开到接口列表，不展开每个接口的详情
            "displayRequestDuration": True,  # 显示请求耗时
            "filter": True,                # 顶部搜索框
            "defaultModelsExpandDepth": 1,   # 数据模型默认收起
            "tryItOutEnabled": False,      # 不默认进入调试态
        },
    )
    html = response.body.decode("utf-8")
    # 注入界面汉化脚本（自托管，不依赖 CDN）
    if os.path.exists(os.path.join(SWAGGER_DIR, "zh-cn.js")):
        html = html.replace("</body>", '<script src="/static/swagger/zh-cn.js"></script></body>')
    return HTMLResponse(html)


# --------------------------------------------------------------------------- 工具
@contextmanager
def tx():
    conn = pymysql.connect(**DB_CONF)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def parse_ts(ts: str | None) -> datetime:
    """ISO8601（可带时区）→ 本地 naive datetime；解析失败退回当前时间。"""
    if not ts:
        return datetime.now()
    s = str(ts).strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return datetime.now()
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt


def parse_date(s: str | None) -> date:
    if not s:
        return date.today()
    try:
        return date.fromisoformat(str(s))
    except ValueError:
        raise HTTPException(status_code=400, detail=f"日期格式应为 YYYY-MM-DD: {s}")


def _i(v: Any) -> int | None:
    return int(v) if v is not None else None


def _f(v: Any) -> float | None:
    return round(float(v), 3) if v is not None else None


def dedup_hit(key: str, ttl: int) -> bool:
    """5 分钟内同老人同类事件去重。Redis 挂了就退化为不去重（不阻塞主流程）。"""
    try:
        return not REDIS_CLIENT.set(key, "1", nx=True, ex=ttl)
    except redis.RedisError:
        return False


# --------------------------------------------------------------------------- 模型
class EventIn(BaseModel):
    """设备 / 模拟器上报的事件报文（一次一条）。"""

    model_config = {
        "title": "事件上报请求",
        "json_schema_extra": {
            "examples": [
                {
                    "elderly_id": 1001,
                    "event_type": "fall_detected",
                    "confidence": 0.87,
                    "area": "living_room",
                    "static_seconds": 720,
                    "ts": "2026-12-01T10:23:00+08:00",
                }
            ]
        },
    }

    elderly_id: int = Field(..., description="老人档案 ID（对应 elderly.id）", examples=[1001])
    event_type: str = Field(
        ...,
        description="事件类型：fall_detected=疑似跌倒 / static_too_long=长时间静止 / no_motion=无活动 / night_wander=夜间离床 / activity=正常活动",
        examples=["fall_detected"],
    )
    confidence: float = Field(0.0, description="算法置信度 0—1（跌倒类事件必填）", examples=[0.87])
    area: str = Field(
        "unknown",
        description="发生区域：living_room=客厅 / bedroom=卧室 / bathroom=卫生间 / kitchen=厨房",
        examples=["living_room"],
    )
    static_seconds: int = Field(0, description="静止时长（秒），用于告警分级与基线偏离判定", examples=[720])
    ts: str | None = Field(
        None,
        description="事件发生时间（ISO8601，可带时区）；不传则使用服务端时间",
        examples=["2026-12-01T10:23:00+08:00"],
    )


class TicketActionIn(BaseModel):
    """接单请求体。"""

    model_config = {"title": "接单请求"}
    grid_worker: str = Field("", description="接单网格员姓名；不填则保留系统默认分配的网格员", examples=["网格员-王"])


class TicketCloseIn(BaseModel):
    """处置关闭请求体。"""

    model_config = {
        "title": "处置关闭请求",
        "json_schema_extra": {"examples": [{"result": "handled", "note": "已到场，老人意识清醒", "reporter": "网格员-王"}]},
    }

    result: str = Field(
        "handled",
        description="处置结论：handled=属实已处置 / false_alarm=误报（会写入误报反馈表）",
        examples=["handled"],
    )
    note: str = Field("", description="处置说明 / 家属沟通备注", examples=["已到场，老人意识清醒"])
    reporter: str = Field("网格员", description="处置人", examples=["网格员-王"])


class FeedbackIn(BaseModel):
    """误报反馈上报请求体（独立于工单的反馈入口）。"""

    model_config = {"title": "误报反馈请求"}
    event_id: int = Field(..., description="被反馈的事件 ID", examples=[1])
    is_false_alarm: bool = Field(True, description="是否误报：true=误报 / false=属实", examples=[True])
    note: str = Field("", description="反馈说明", examples=["人工复核：误报"])
    reporter: str = Field("网格员", description="反馈人", examples=["网格员-王"])


# --------------------------------------------------------------------------- 分级
def grade(ev: dict, baseline: dict | None) -> tuple[int, str]:
    """返回 (level, 分级理由)。规则见实施清单第 5 节。"""
    etype = ev["event_type"]
    conf = float(ev.get("confidence") or 0)
    static = int(ev.get("static_seconds") or 0)

    if etype == "fall_detected":
        if conf >= RULES["fall_conf_high"] and static >= RULES["static_seconds_emergency"]:
            return 3, f"跌倒且置信度 {conf:.2f}≥{RULES['fall_conf_high']:.2f}、静止 {static}s≥{RULES['static_seconds_emergency']}s"
        if conf >= RULES["fall_conf_mid"]:
            return 2, f"疑似跌倒，置信度 {conf:.2f} 处于关注区间"
        return 1, f"跌倒低置信度 {conf:.2f}，需人工确认"

    if etype in ("static_too_long", "no_motion", "abnormal_static"):
        limit_min = RULES["static_minutes_level1"]
        if baseline and baseline.get("max_static_minutes"):
            # 个人基线偏离判定：超过历史最长静止的 1.5 倍才提醒
            limit_min = max(limit_min, int(baseline["max_static_minutes"] * 1.5))
        if static >= limit_min * 60:
            return 1, f"静止 {static // 60} 分钟，超过个人阈值 {limit_min} 分钟"
        return 0, "静止未超过个人基线"

    if etype == "night_wander":
        return 1, "夜间离床，提醒关注"

    return 0, "非告警事件"


def load_baseline(cur, elderly_id: int, day: date) -> dict | None:
    cur.execute(
        "SELECT * FROM baseline WHERE elderly_id=%s AND stat_date=%s",
        (elderly_id, day - timedelta(days=1)),
    )
    return cur.fetchone()


# --------------------------------------------------------------------------- 事件上报
@app.post(
    "/api/events",
    tags=["事件"],
    summary="上报事件（核心入口）",
    description="设备或模拟器上报一条事件。服务端自动完成：写事件表 → 个人基线比对 → 三级告警分级 → 5 分钟去重 → level≥2 自动生成工单 → 写 Redis 待办队列。",
    response_description="分级结果：event_id、level（0—3）、分级理由、ticket_id（无需建单时为 null）、是否被去重",
)
def post_event(ev: EventIn):
    payload = ev.model_dump()
    occurred_at = parse_ts(payload.pop("ts", None))

    with tx() as conn, conn.cursor() as cur:
        baseline = load_baseline(cur, ev.elderly_id, occurred_at.date())
        level, reason = grade(payload, baseline)

        key = f"dedup:{ev.elderly_id}:{ev.event_type}"
        is_dup = dedup_hit(key, RULES["dedup_window_seconds"])

        cur.execute(
            """INSERT INTO event
                 (elderly_id, event_type, confidence, area, level, static_seconds, occurred_at, raw_payload)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
            (
                ev.elderly_id,
                ev.event_type,
                ev.confidence,
                ev.area,
                level,
                ev.static_seconds,
                occurred_at,
                json.dumps(payload, ensure_ascii=False),
            ),
        )
        event_id = cur.lastrowid

        ticket_id = None
        if level >= 2 and not is_dup:
            worker = AREA_WORKER.get(ev.area, "网格员-王")
            cur.execute(
                "INSERT INTO ticket (event_id, grid_worker, status, created_at) VALUES (%s,%s,'pending',NOW())",
                (event_id, worker),
            )
            ticket_id = cur.lastrowid

        if level >= 1 and not is_dup:
            try:
                REDIS_CLIENT.lpush(
                    "pending:list",
                    json.dumps(
                        {"event_id": event_id, "ticket_id": ticket_id, "level": level, "elderly_id": ev.elderly_id},
                        ensure_ascii=False,
                    ),
                )
                REDIS_CLIENT.ltrim("pending:list", 0, 199)
            except redis.RedisError:
                pass

    return {
        "event_id": event_id,
        "level": level,
        "reason": reason,
        "ticket_id": ticket_id,
        "deduplicated": is_dup,
        "occurred_at": occurred_at.isoformat(timespec="seconds"),
    }


@app.post(
    "/api/iotda",
    tags=["事件"],
    summary="IoTDA 事件接入（FunctionGraph 转发入口）",
    description="接收华为云 IoTDA 数据转发过来的原始报文，自动映射为内部事件格式后走与 /api/events 相同的分级处理。FunctionGraph 只需转发，不含业务逻辑。",
    response_description="同 /api/events",
)
def post_from_iotda(body: dict):
    """IoTDA 数据转发报文 → 内部事件。

    IoTDA 推过来的是它自己的信封格式，这里做一次字段映射；
    FunctionGraph 里不用写任何业务代码，只负责把报文 POST 到这里。
    """
    notify = (body or {}).get("notify_data") or {}
    services = ((notify.get("body") or {}).get("services")) or []
    props: dict[str, Any] = {}
    if services:
        svc = services[0]
        props.update(svc.get("properties") or {})
        for e in svc.get("events") or []:
            props.update(e.get("event_data") or {})
    if not props:
        raise HTTPException(status_code=400, detail="无法解析 IoTDA 报文（缺 services/properties）")

    def pick(*names: str, default: Any = None) -> Any:
        for n in names:
            if props.get(n) is not None:
                return props[n]
        return default

    try:
        ev = EventIn(
            elderly_id=int(pick("elderly_id", "elderlyId")),
            event_type=str(pick("event_type", "eventType")),
            confidence=float(pick("confidence", default=0) or 0),
            area=str(pick("area", default="unknown")),
            static_seconds=int(pick("static_seconds", "staticSeconds", default=0) or 0),
            ts=pick("ts", "occurred_at"),
        )
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="IoTDA 报文缺关键字段 elderly_id / event_type")
    return post_event(ev)


# --------------------------------------------------------------------------- 查询
@app.get("/api/events", tags=["事件"], summary="查询事件列表（按时间倒序）")
def list_events(
    limit: int = Query(50, description="返回条数上限（1—200）", ge=1, le=200),
    elderly_id: int | None = Query(None, description="按老人 ID 过滤；不传则返回全部"),
):
    sql = "SELECT e.*, el.name AS elderly_name FROM event e LEFT JOIN elderly el ON el.id=e.elderly_id"
    args: list[Any] = []
    if elderly_id is not None:
        sql += " WHERE e.elderly_id=%s"
        args.append(elderly_id)
    sql += " ORDER BY e.id DESC LIMIT %s"
    args.append(max(1, min(limit, 200)))
    with tx() as conn, conn.cursor() as cur:
        cur.execute(sql, args)
        rows = cur.fetchall()
    for r in rows:
        r["confidence"] = _f(r.get("confidence"))
        if isinstance(r.get("raw_payload"), str):
            try:
                r["raw_payload"] = json.loads(r["raw_payload"])
            except ValueError:
                pass
        if r.get("occurred_at"):
            r["occurred_at"] = r["occurred_at"].isoformat(timespec="seconds")
    return rows


@app.get("/api/tickets", tags=["工单"], summary="查询工单列表（按创建时间倒序）")
def list_tickets(
    status: str | None = Query(
        None,
        description="按状态过滤：pending=待接单 / accepted=已接单 / arrived=已到场 / closed=已关闭",
    ),
    worker: str | None = Query(None, description="按网格员过滤"),
    limit: int = Query(50, description="返回条数上限（1—200）", ge=1, le=200),
):
    sql = """SELECT t.*, e.elderly_id, e.event_type, e.level, e.area, e.confidence, e.static_seconds,
                    e.occurred_at, el.name AS elderly_name
             FROM ticket t
             JOIN event e ON e.id = t.event_id
             LEFT JOIN elderly el ON el.id = e.elderly_id
             WHERE 1=1"""
    args: list[Any] = []
    if status:
        sql += " AND t.status=%s"
        args.append(status)
    if worker:
        sql += " AND t.grid_worker=%s"
        args.append(worker)
    sql += " ORDER BY t.id DESC LIMIT %s"
    args.append(max(1, min(limit, 200)))
    with tx() as conn, conn.cursor() as cur:
        cur.execute(sql, args)
        rows = cur.fetchall()
    for r in rows:
        for k in ("created_at", "accepted_at", "arrived_at", "closed_at", "occurred_at"):
            if r.get(k):
                r[k] = r[k].isoformat(timespec="seconds")
        r["confidence"] = _f(r.get("confidence"))
    return rows


@app.get("/api/elderly", tags=["家属端"], summary="查询老人档案（含家属授权开关）")
def list_elderly():
    with tx() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM elderly ORDER BY id")
        return cur.fetchall()


# --------------------------------------------------------------------------- 工单闭环
@app.post(
    "/api/tickets/{ticket_id}/accept",
    tags=["工单"],
    summary="工单接单",
    description="网格员接单，记录接单时间（用于统计响应时效）。仅 pending 状态可接单。",
)
def accept_ticket(body: TicketActionIn, ticket_id: int = Path(..., description="工单 ID")):
    with tx() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE ticket SET status='accepted', accepted_at=NOW(), grid_worker=COALESCE(NULLIF(%s,''), grid_worker) "
            "WHERE id=%s AND status='pending'",
            (body.grid_worker, ticket_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=409, detail="工单不存在或已被接单")
        cur.execute("SELECT * FROM ticket WHERE id=%s", (ticket_id,))
        return cur.fetchone()


@app.post(
    "/api/tickets/{ticket_id}/arrive",
    tags=["工单"],
    summary="到场确认",
    description="网格员到达现场确认，记录到场时间。仅 accepted 状态可调用。",
)
def arrive_ticket(ticket_id: int = Path(..., description="工单 ID")):
    with tx() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE ticket SET status='arrived', arrived_at=NOW() WHERE id=%s AND status='accepted'",
            (ticket_id,),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=409, detail="工单不存在或状态不是已接单")
        cur.execute("SELECT * FROM ticket WHERE id=%s", (ticket_id,))
        return cur.fetchone()


@app.post(
    "/api/tickets/{ticket_id}/close",
    tags=["工单"],
    summary="处置关闭（属实 / 误报）",
    description="关闭工单并回填处置说明。result=false_alarm 时自动写入误报反馈表，供后续阈值与基线优化使用。",
)
def close_ticket(body: TicketCloseIn, ticket_id: int = Path(..., description="工单 ID")):
    if body.result not in ("handled", "false_alarm"):
        raise HTTPException(status_code=400, detail="result 只能是 handled 或 false_alarm")
    with tx() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM ticket WHERE id=%s", (ticket_id,))
        t = cur.fetchone()
        if not t:
            raise HTTPException(status_code=404, detail="工单不存在")
        if t["status"] == "closed":
            raise HTTPException(status_code=409, detail="工单已关闭")
        cur.execute(
            "UPDATE ticket SET status='closed', closed_at=NOW(), result=%s, note=%s WHERE id=%s",
            (body.result, body.note, ticket_id),
        )
        feedback_id = None
        if body.result == "false_alarm":
            cur.execute(
                "INSERT INTO feedback (event_id, is_false_alarm, note, reporter) VALUES (%s,1,%s,%s)",
                (t["event_id"], body.note, body.reporter),
            )
            feedback_id = cur.lastrowid
        cur.execute("SELECT * FROM ticket WHERE id=%s", (ticket_id,))
        out = cur.fetchone()
    out["feedback_id"] = feedback_id
    return out


@app.post(
    "/api/feedback",
    tags=["工单"],
    summary="误报反馈上报（独立入口）",
    description="不经过工单闭环、直接对某条事件标记误报/属实，用于人工复核回流。",
)
def create_feedback(body: FeedbackIn):
    with tx() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM event WHERE id=%s", (body.event_id,))
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="事件不存在")
        cur.execute(
            "INSERT INTO feedback (event_id, is_false_alarm, note, reporter) VALUES (%s,%s,%s,%s)",
            (body.event_id, 1 if body.is_false_alarm else 0, body.note, body.reporter),
        )
        return {"feedback_id": cur.lastrowid}


# --------------------------------------------------------------------------- 家属摘要
def _mask_name(name: str) -> str:
    return (name[:1] + "**") if name else "老人"


@app.get(
    "/api/elderly/{elderly_id}/daily-report",
    tags=["家属端"],
    summary="安心日报（脱敏）",
    description="家属端日报：统计当日活动与异常、生成中文摘要、姓名脱敏。老人 consent=0（未授权）时只返回受控提示，不返回事件明细。",
    response_description="脱敏姓名、当日中文摘要、事件明细（未授权则为空）",
)
def daily_report(
    elderly_id: int = Path(..., description="老人档案 ID"),
    day: str | None = Query(None, description="统计日期 YYYY-MM-DD；默认今天"),
):
    d = parse_date(day)
    with tx() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM elderly WHERE id=%s", (elderly_id,))
        person = cur.fetchone()
        if not person:
            raise HTTPException(status_code=404, detail="老人档案不存在")
        cur.execute(
            "SELECT event_type, level, area, occurred_at, static_seconds FROM event "
            "WHERE elderly_id=%s AND DATE(occurred_at)=%s ORDER BY occurred_at",
            (elderly_id, d),
        )
        events = cur.fetchall()
        cur.execute(
            """SELECT COUNT(*) AS total,
                      SUM(CASE WHEN t.status='closed' THEN 1 ELSE 0 END) AS closed,
                      AVG(TIMESTAMPDIFF(SECOND, t.created_at, t.accepted_at)) AS avg_accept_seconds
               FROM ticket t JOIN event e ON e.id=t.event_id
               WHERE e.elderly_id=%s AND DATE(t.created_at)=%s""",
            (elderly_id, d),
        )
        tk = cur.fetchone() or {}

    total = len(events)
    alarms = [e for e in events if (e.get("level") or 0) >= 1]
    emergencies = [e for e in alarms if (e.get("level") or 0) >= 3]
    latest = alarms[-1] if alarms else None

    if latest:
        when = latest["occurred_at"].strftime("%H:%M")
        desc = f"今日 {when} {AREA_CN.get(latest['area'], '室内')}发生{TYPE_CN.get(latest['event_type'], '异常')}，社区已联动确认"
    else:
        desc = "今日未发生异常事件"

    summary = (
        f"{d.isoformat()} 共记录 {total} 条活动，异常提醒 {len(alarms)} 次"
        f"（紧急 {len(emergencies)} 次），已处置 {int(tk.get('closed') or 0)} 条。{desc}。"
    )
    # 授权开关：未授权不返回明细，只给"今日状态平稳"
    authorized = bool(person.get("consent"))
    return {
        "elderly_id": elderly_id,
        "display_name": _mask_name(person["name"]),
        "room": person["room"],
        "date": d.isoformat(),
        "authorized": authorized,
        "summary": summary if authorized else "该老人未授权共享，仅提供范围内提醒。",
        "total_events": total,
        "alarm_count": len(alarms),
        "emergency_count": len(emergencies),
        "avg_accept_seconds": _f(tk.get("avg_accept_seconds")),
        "detail": [
            {
                "time": e["occurred_at"].strftime("%H:%M"),
                "type": TYPE_CN.get(e["event_type"], e["event_type"]),
                "area": AREA_CN.get(e["area"], e["area"]),
                "level": e["level"],
            }
            for e in events
        ]
        if authorized
        else [],
    }


# --------------------------------------------------------------------------- 看板 & 基线
@app.get("/api/metrics/response", tags=["社区看板"], summary="响应时效统计（社区看板）")
def response_metrics(day: str | None = Query(None, description="统计日期 YYYY-MM-DD；默认今天")):
    d = parse_date(day)
    with tx() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT COUNT(*) AS total,
                      SUM(CASE WHEN status='closed' THEN 1 ELSE 0 END) AS closed,
                      SUM(CASE WHEN status='pending' THEN 1 ELSE 0 END) AS pending,
                      AVG(TIMESTAMPDIFF(SECOND, created_at, accepted_at)) AS avg_accept_seconds,
                      AVG(TIMESTAMPDIFF(SECOND, created_at, closed_at)) AS avg_close_seconds
               FROM ticket WHERE DATE(created_at)=%s""",
            (d,),
        )
        row = cur.fetchone() or {}
        cur.execute(
            """SELECT level, COUNT(*) AS c FROM event
               WHERE DATE(occurred_at)=%s GROUP BY level ORDER BY level""",
            (d,),
        )
        levels = {int(r["level"]): int(r["c"]) for r in cur.fetchall()}
    return {
        "date": d.isoformat(),
        "tickets": {
            "total": int(row.get("total") or 0),
            "closed": int(row.get("closed") or 0),
            "pending": int(row.get("pending") or 0),
            "avg_accept_seconds": _f(row.get("avg_accept_seconds")),
            "avg_close_seconds": _f(row.get("avg_close_seconds")),
        },
        "events_by_level": {k: levels.get(k, 0) for k in range(4)},
    }


@app.post(
    "/api/baseline/rebuild",
    tags=["社区看板"],
    summary="重建行为基线",
    description="按天统计每位老人的活动时长、常用区域、最长静止时长，写入 baseline 表。生产环境用每天 02:00 定时任务调用。",
)
def baseline_rebuild(day: str | None = Query(None, description="统计哪一天的数据；默认昨天")):
    """重建行为基线：统计指定日期（默认昨天）每位老人的活动时长/常用区域/最长静止。"""
    d = parse_date(day) if day else (date.today() - timedelta(days=1))
    built = []
    with tx() as conn, conn.cursor() as cur:
        cur.execute("SELECT DISTINCT elderly_id FROM event WHERE DATE(occurred_at)=%s", (d,))
        ids = [int(r["elderly_id"]) for r in cur.fetchall()]
        for eid in ids:
            cur.execute(
                """SELECT COUNT(DISTINCT FLOOR(UNIX_TIMESTAMP(occurred_at)/60)) AS active_minutes,
                          COALESCE(MAX(static_seconds),0) AS max_static
                   FROM event WHERE elderly_id=%s AND DATE(occurred_at)=%s""",
                (eid, d),
            )
            agg = cur.fetchone() or {}
            cur.execute(
                """SELECT area, COUNT(*) AS c FROM event
                   WHERE elderly_id=%s AND DATE(occurred_at)=%s
                   GROUP BY area ORDER BY c DESC LIMIT 1""",
                (eid, d),
            )
            area_row = cur.fetchone()
            cur.execute(
                """INSERT INTO baseline (elderly_id, stat_date, active_minutes, usual_area, max_static_minutes)
                   VALUES (%s,%s,%s,%s,%s)
                   ON DUPLICATE KEY UPDATE active_minutes=VALUES(active_minutes),
                                           usual_area=VALUES(usual_area),
                                           max_static_minutes=VALUES(max_static_minutes)""",
                (
                    eid,
                    d,
                    int(agg.get("active_minutes") or 0),
                    (area_row or {}).get("area"),
                    int(agg.get("max_static") or 0) // 60,
                ),
            )
            built.append(
                {
                    "elderly_id": eid,
                    "active_minutes": int(agg.get("active_minutes") or 0),
                    "usual_area": (area_row or {}).get("area"),
                    "max_static_minutes": int(agg.get("max_static") or 0) // 60,
                }
            )
    return {"stat_date": d.isoformat(), "built": built}


# --------------------------------------------------------------------------- 运维
def _is_placeholder(value: Any) -> bool:
    """环境变量还是占位符（<RDS内网地址> / CHANGE_ME_xxx）。

    直接拿占位符去连会把中文当主机名，报 'latin-1 codec can't encode'，
    新手完全看不懂，所以这里先拦一下给可读提示。
    """
    if not isinstance(value, str):
        return False
    v = value.strip()
    return (v.startswith("<") and v.endswith(">")) or v.startswith(("CHANGE_ME", "REPLACE_ME"))


@app.get("/healthz", tags=["运维"], summary="健康检查（MySQL / Redis 连通性）")
def healthz():
    out: dict[str, Any] = {
        "status": "ok",
        "mysql": False,
        "redis": False,
        "now": datetime.now().isoformat(timespec="seconds"),
    }
    if _is_placeholder(MYSQL_HOST):
        out["mysql_error"] = "MYSQL_HOST 未配置（还是占位符）：编辑 /etc/elder-care.env 填入 RDS 内网地址"
    else:
        try:
            with tx() as conn, conn.cursor() as cur:
                cur.execute("SELECT 1 AS x")
                out["mysql"] = cur.fetchone()["x"] == 1
        except Exception as exc:  # noqa: BLE001 - 健康检查要吞异常并报告
            out["mysql_error"] = str(exc)[:200]
    if _is_placeholder(REDIS_HOST):
        out["redis_error"] = "REDIS_HOST 未配置（还是占位符）：编辑 /etc/elder-care.env 填入 DCS 内网地址"
    else:
        try:
            out["redis"] = bool(REDIS_CLIENT.ping())
        except Exception as exc:  # noqa: BLE001
            out["redis_error"] = str(exc)[:200]
    out["status"] = "ok" if out["mysql"] and out["redis"] else "degraded"
    return out


@app.get("/api/rules", tags=["运维"], summary="查看当前告警阈值配置")
def get_rules():
    return {
        "source": RULES_PATH if os.path.exists(RULES_PATH) else "内置默认值（rules.json 不存在）",
        "rules": dict(RULES),
    }


@app.post("/api/rules/reload", tags=["运维"], summary="热加载 rules.json（调阈值不用重启服务）")
def reload_rules():
    global RULES
    RULES = _load_rules()
    return {"ok": True, "rules": dict(RULES)}


@app.post(
    "/api/demo/reset",
    tags=["运维"],
    summary="重置演示数据（演示前调用）",
    description="清空事件 / 工单 / 反馈表和 Redis 待办与去重键，保留老人档案与基线。DEMO_MODE=0 时禁用。",
)
def demo_reset():
    """演示前一键复位：清空事件/工单/反馈和 Redis 待办，保留老人档案与基线。

    注意：这里只 DELETE 不 ALTER TABLE。业务账号只有 DML 权限（没 DDL），
    用 ALTER 重置自增会被 MySQL 拒绝（1142 ALTER command denied），演示前一崩就难看。
    自增 ID 不重置完全不影响演示。
    """
    if not DEMO_MODE:
        raise HTTPException(status_code=403, detail="DEMO_MODE 未开启，禁止重置")
    with tx() as conn, conn.cursor() as cur:
        for table in ("event", "ticket", "feedback"):
            cur.execute(f"DELETE FROM {table}")
    try:
        for key in REDIS_CLIENT.scan_iter("dedup:*"):
            REDIS_CLIENT.delete(key)
        REDIS_CLIENT.delete("pending:list")
    except redis.RedisError:
        pass
    return {"ok": True, "message": "演示数据已重置（老人档案与基线保留）"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
