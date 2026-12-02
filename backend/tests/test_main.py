"""backend/main.py 纯函数与核心分级逻辑的单元测试。

覆盖目标（不依赖外部 DB/Redis 服务的纯函数与关键分支）：
- parse_ts / parse_date          时间、日期解析（含非法输入兜底）
- _i / _f                        整数、浮点安全转换
- _mask_name                     姓名脱敏
- _is_placeholder                占位符判断
- dedup_hit                      去重命中（Redis 通过 mock 隔离）
- grade                          三级告警分级（全部关键分支）
- _load_rules                    规则三层合并加载

说明：dedup_hit 通过 patch main.REDIS_CLIENT.set 隔离 Redis；
其余函数均为纯函数，无导入副作用。main 模块顶层仅构造 FastAPI app 与
redis.Redis 客户端（不发起连接），因此可安全 import。
"""
from __future__ import annotations

import json
from datetime import date, datetime

import pytest
import redis
from unittest.mock import patch
from fastapi import HTTPException

import main


# --------------------------------------------------------------------------- 固定 RULES
FIXED_RULES = {
    "fall_conf_high": 0.80,
    "fall_conf_mid": 0.60,
    "static_seconds_emergency": 600,
    "static_minutes_level1": 20,
    "dedup_window_seconds": 300,
}


@pytest.fixture
def rules(monkeypatch):
    """把全局 RULES 固定为已知值，避免测试结果受 rules.json / 环境变量影响。"""
    monkeypatch.setattr(main, "RULES", dict(FIXED_RULES))
    return FIXED_RULES


def _ev(**kw):
    """构造一个事件 dict，未指定的字段给出默认值。"""
    base = {"event_type": "fall_detected", "confidence": 0.0, "static_seconds": 0}
    base.update(kw)
    return base


# --------------------------------------------------------------------------- parse_ts
def test_parse_ts_none_returns_now():
    before = datetime.now()
    result = main.parse_ts(None)
    after = datetime.now()
    assert before <= result <= after
    assert result.tzinfo is None


def test_parse_ts_empty_string_returns_now():
    before = datetime.now()
    result = main.parse_ts("")
    after = datetime.now()
    assert before <= result <= after
    assert result.tzinfo is None


def test_parse_ts_naive_iso():
    assert main.parse_ts("2026-12-01T10:23:00") == datetime(2026, 12, 1, 10, 23, 0)


def test_parse_ts_strips_whitespace():
    assert main.parse_ts("  2026-12-01T10:23:00  ") == datetime(2026, 12, 1, 10, 23, 0)


def test_parse_ts_timezone_converted_to_local_naive():
    raw = "2026-12-01T10:23:00+08:00"
    expected = datetime.fromisoformat(raw).astimezone().replace(tzinfo=None)
    result = main.parse_ts(raw)
    assert result == expected
    assert result.tzinfo is None


def test_parse_ts_z_suffix_treated_as_utc():
    raw = "2026-12-01T10:23:00Z"
    expected = datetime.fromisoformat("2026-12-01T10:23:00+00:00").astimezone().replace(tzinfo=None)
    assert main.parse_ts(raw) == expected


def test_parse_ts_invalid_returns_now():
    before = datetime.now()
    result = main.parse_ts("not-a-date")
    after = datetime.now()
    assert before <= result <= after
    assert result.tzinfo is None


# --------------------------------------------------------------------------- parse_date
def test_parse_date_none_returns_today():
    assert main.parse_date(None) == date.today()


def test_parse_date_empty_returns_today():
    assert main.parse_date("") == date.today()


def test_parse_date_valid():
    assert main.parse_date("2026-12-01") == date(2026, 12, 1)


@pytest.mark.parametrize("bad", ["2026/12/01", "abc", "2026-13-01", "2026-12-32"])
def test_parse_date_invalid_raises_http_400(bad):
    with pytest.raises(HTTPException) as exc:
        main.parse_date(bad)
    assert exc.value.status_code == 400
    assert exc.value.detail == f"日期格式应为 YYYY-MM-DD: {bad}"


# --------------------------------------------------------------------------- _i / _f
@pytest.mark.parametrize(
    "value,expected",
    [(None, None), (0, 0), (5, 5), ("42", 42), ("0", 0), (-3, -3), (7.9, 7)],
)
def test__i(value, expected):
    assert main._i(value) == expected


def test__i_invalid_raises():
    with pytest.raises((TypeError, ValueError)):
        main._i("abc")


@pytest.mark.parametrize(
    "value,expected",
    [(None, None), (0, 0.0), (2, 2.0), ("3.14159", 3.142), ("2.0004", 2.0), (1.2345, 1.234)],
)
def test__f(value, expected):
    assert main._f(value) == expected


def test__f_invalid_raises():
    with pytest.raises(ValueError):
        main._f("abc")


# --------------------------------------------------------------------------- _mask_name
@pytest.mark.parametrize(
    "name,expected",
    [("张三", "张**"), ("张", "张**"), ("王小明", "王**"), ("", "老人"), (None, "老人")],
)
def test__mask_name(name, expected):
    assert main._mask_name(name) == expected


# --------------------------------------------------------------------------- _is_placeholder
@pytest.mark.parametrize(
    "value,expected",
    [
        ("<RDS内网地址>", True),
        ("<x>", True),
        ("  <x>  ", True),
        ("CHANGE_ME_xxx", True),
        ("REPLACE_ME", True),
        ("REPLACE_ME_HOST", True),
        ("127.0.0.1", False),
        ("", False),
        ("<unclosed", False),
        (123, False),
        (None, False),
    ],
)
def test__is_placeholder(value, expected):
    assert main._is_placeholder(value) is expected


# --------------------------------------------------------------------------- dedup_hit
def test_dedup_hit_returns_false_when_set_succeeds():
    with patch.object(main.REDIS_CLIENT, "set", return_value=True) as m:
        assert main.dedup_hit("dedup:1001:fall_detected", 300) is False
    m.assert_called_once_with("dedup:1001:fall_detected", "1", nx=True, ex=300)


def test_dedup_hit_returns_true_when_key_already_exists():
    # SET NX 未写入（key 已存在）时返回 None -> 视为去重命中
    with patch.object(main.REDIS_CLIENT, "set", return_value=None) as m:
        assert main.dedup_hit("dedup:1002:no_motion", 60) is True
    m.assert_called_once_with("dedup:1002:no_motion", "1", nx=True, ex=60)


def test_dedup_hit_returns_false_on_redis_error():
    with patch.object(main.REDIS_CLIENT, "set", side_effect=redis.RedisError("down")) as m:
        assert main.dedup_hit("k", 120) is False
    m.assert_called_once_with("k", "1", nx=True, ex=120)


# --------------------------------------------------------------------------- grade
def test_grade_fall_emergency_level3(rules):
    level, reason = main.grade(_ev(event_type="fall_detected", confidence=0.9, static_seconds=700), None)
    assert level == 3
    assert "跌倒且置信度 0.90" in reason
    assert "700s" in reason
    assert "600s" in reason


def test_grade_fall_high_conf_but_short_static_is_level2(rules):
    # conf 达 high，但 static 未达 emergency -> 落入 mid 分支
    level, reason = main.grade(_ev(event_type="fall_detected", confidence=0.9, static_seconds=100), None)
    assert level == 2
    assert "疑似跌倒" in reason


def test_grade_fall_mid_conf_level2(rules):
    level, reason = main.grade(_ev(event_type="fall_detected", confidence=0.65, static_seconds=0), None)
    assert level == 2
    assert "疑似跌倒" in reason


def test_grade_fall_low_conf_level1(rules):
    level, reason = main.grade(_ev(event_type="fall_detected", confidence=0.3, static_seconds=1000), None)
    assert level == 1
    assert "跌倒低置信度 0.30" in reason


def test_grade_fall_conf_below_high_but_static_high_goes_mid(rules):
    # 覆盖复合条件 and：(conf>=high)=False 且 (static>=emergency)=True
    level, _ = main.grade(_ev(event_type="fall_detected", confidence=0.7, static_seconds=1000), None)
    assert level == 2


def test_grade_fall_missing_confidence_defaults_zero(rules):
    level, reason = main.grade({"event_type": "fall_detected"}, None)
    assert level == 1
    assert "跌倒低置信度 0.00" in reason


def test_grade_static_over_threshold_level1(rules):
    level, reason = main.grade(_ev(event_type="static_too_long", static_seconds=1300), None)
    assert level == 1
    assert "静止 21 分钟" in reason  # 1300 // 60 == 21
    assert "个人阈值 20 分钟" in reason


def test_grade_static_below_threshold_level0(rules):
    level, reason = main.grade(_ev(event_type="static_too_long", static_seconds=600), None)
    assert level == 0
    assert reason == "静止未超过个人基线"


def test_grade_no_motion_uses_same_branch(rules):
    level, reason = main.grade(_ev(event_type="no_motion", static_seconds=1300), None)
    assert level == 1
    assert "静止 21 分钟" in reason


def test_grade_abnormal_static_uses_same_branch(rules):
    level, _ = main.grade(_ev(event_type="abnormal_static", static_seconds=1300), None)
    assert level == 1


def test_grade_static_baseline_raises_threshold(rules):
    # baseline 最长静止 100 分钟 -> 阈值 max(20, int(100*1.5)) = 150 分钟 = 9000s
    baseline = {"max_static_minutes": 100}
    level, reason = main.grade(_ev(event_type="static_too_long", static_seconds=9000), baseline)
    assert level == 1
    assert "个人阈值 150 分钟" in reason
    # 未达 150 分钟 -> 0
    level2, _ = main.grade(_ev(event_type="static_too_long", static_seconds=8000), baseline)
    assert level2 == 0


def test_grade_static_baseline_zero_falls_back_to_default(rules):
    # baseline 存在但 max_static_minutes 为 0（falsy）-> 仍用默认 20 分钟
    baseline = {"max_static_minutes": 0}
    level, reason = main.grade(_ev(event_type="static_too_long", static_seconds=1200), baseline)
    assert level == 1
    assert "个人阈值 20 分钟" in reason


def test_grade_night_wander_level1(rules):
    level, reason = main.grade(_ev(event_type="night_wander"), object())
    assert level == 1
    assert reason == "夜间离床，提醒关注"


def test_grade_activity_level0(rules):
    level, reason = main.grade(_ev(event_type="activity"), None)
    assert level == 0
    assert reason == "非告警事件"


# --------------------------------------------------------------------------- _load_rules
def _clear_rule_env(monkeypatch):
    for env_name in main._RULE_ENV.values():
        monkeypatch.delenv(env_name, raising=False)


def test_load_rules_defaults_when_no_env_no_file(tmp_path, monkeypatch):
    _clear_rule_env(monkeypatch)
    monkeypatch.setattr(main, "RULES_PATH", str(tmp_path / "missing.json"))
    result = main._load_rules()
    assert result == main.DEFAULT_RULES
    # 返回的应是副本，不能与 DEFAULT_RULES 同一对象
    assert result is not main.DEFAULT_RULES


def test_load_rules_env_override(tmp_path, monkeypatch):
    _clear_rule_env(monkeypatch)
    monkeypatch.setattr(main, "RULES_PATH", str(tmp_path / "missing.json"))
    monkeypatch.setenv("FALL_CONF_HIGH", "0.95")
    monkeypatch.setenv("STATIC_MINUTES_LEVEL1", "35")
    result = main._load_rules()
    assert result["fall_conf_high"] == 0.95
    assert result["static_minutes_level1"] == 35


def test_load_rules_invalid_env_ignored(tmp_path, monkeypatch):
    _clear_rule_env(monkeypatch)
    monkeypatch.setattr(main, "RULES_PATH", str(tmp_path / "missing.json"))
    monkeypatch.setenv("FALL_CONF_HIGH", "not-a-float")
    result = main._load_rules()
    assert result["fall_conf_high"] == main.DEFAULT_RULES["fall_conf_high"]


def test_load_rules_empty_env_ignored(tmp_path, monkeypatch):
    _clear_rule_env(monkeypatch)
    monkeypatch.setattr(main, "RULES_PATH", str(tmp_path / "missing.json"))
    monkeypatch.setenv("FALL_CONF_MID", "")
    result = main._load_rules()
    assert result["fall_conf_mid"] == main.DEFAULT_RULES["fall_conf_mid"]


def test_load_rules_file_overrides(tmp_path, monkeypatch):
    _clear_rule_env(monkeypatch)
    p = tmp_path / "rules.json"
    p.write_text(json.dumps({"fall_conf_high": 0.55, "static_minutes_level1": 30}), encoding="utf-8")
    monkeypatch.setattr(main, "RULES_PATH", str(p))
    result = main._load_rules()
    assert result["fall_conf_high"] == 0.55
    assert result["static_minutes_level1"] == 30
    # 文件中未出现的键保持默认
    assert result["fall_conf_mid"] == main.DEFAULT_RULES["fall_conf_mid"]


def test_load_rules_file_read_error_keeps_defaults(tmp_path, monkeypatch):
    _clear_rule_env(monkeypatch)
    p = tmp_path / "rules.json"
    p.write_text("{ this is not valid json", encoding="utf-8")
    monkeypatch.setattr(main, "RULES_PATH", str(p))
    result = main._load_rules()
    assert result == main.DEFAULT_RULES