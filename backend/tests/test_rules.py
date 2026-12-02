"""backend/main.py 纯函数单元测试。

覆盖目标（不依赖真实 MySQL / Redis）：
- grade()          三类/二级/一级/0 级判定，以及个人基线缺失/生效
- parse_ts()       空值、naive、带时区、Z 后缀、非法串
- _is_placeholder() 占位符/非字符串/普通值
- _load_rules()    默认值、环境变量覆盖、非法环境变量、rules.json 覆盖与读取失败

从项目根目录直接运行：py -m pytest tests/test_rules.py -q
"""
import os
import sys
from datetime import datetime, timedelta, timezone
from unittest.mock import mock_open, patch

import pytest

# ---------------------------------------------------------------------------
# 让测试可直接 `import main`（backend 目录加入 sys.path），不修改 main.py。
# conftest.py 已做同样的事，这里再兜底一次，保证单独运行本文件也可用。
# ---------------------------------------------------------------------------
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import main  # noqa: E402  （需在 sys.path 处理之后导入）


# ===========================================================================
# 公共 fixture / 工具
# ===========================================================================
RULE_ENV_NAMES = list(main._RULE_ENV.values())

FIXED_RULES = {
    "fall_conf_high": 0.80,
    "fall_conf_mid": 0.60,
    "static_seconds_emergency": 600,
    "static_minutes_level1": 20,
    "dedup_window_seconds": 300,
}


@pytest.fixture
def rules(monkeypatch):
    """固定 main.RULES，避免受环境变量 / rules.json 影响，保证分级断言稳定。"""
    monkeypatch.setattr(main, "RULES", dict(FIXED_RULES))
    return FIXED_RULES


def _clear_rule_env(monkeypatch):
    """清除所有规则相关环境变量，保证 _load_rules 起点是内置默认值。"""
    for name in RULE_ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


# ===========================================================================
# grade() —— 跌倒事件（三级 / 二级 / 一级）
# ===========================================================================
def test_grade_fall_level3_high_conf_and_static(rules):
    level, reason = main.grade(
        {"event_type": "fall_detected", "confidence": 0.90, "static_seconds": 600},
        baseline=None,
    )
    assert level == 3
    assert "跌倒" in reason
    assert "0.90" in reason          # 置信度被格式化进理由
    assert "600s" in reason          # 静止时长被写入理由


def test_grade_fall_level3_boundary_exact_thresholds(rules):
    # 置信度与静止时长都恰好等于阈值（>= 判定）仍应为三级
    level, _ = main.grade(
        {"event_type": "fall_detected", "confidence": 0.80, "static_seconds": 600},
        baseline=None,
    )
    assert level == 3


def test_grade_fall_high_conf_but_short_static_is_level2(rules):
    # 复合条件：置信度达标但静止不足 → 不满足三级，落到二级
    level, reason = main.grade(
        {"event_type": "fall_detected", "confidence": 0.85, "static_seconds": 100},
        baseline=None,
    )
    assert level == 2
    assert "疑似跌倒" in reason
    assert "0.85" in reason


def test_grade_fall_mid_conf_is_level2(rules):
    level, reason = main.grade(
        {"event_type": "fall_detected", "confidence": 0.60, "static_seconds": 0},
        baseline=None,
    )
    assert level == 2
    assert "关注区间" in reason


def test_grade_fall_low_conf_is_level1(rules):
    level, reason = main.grade(
        {"event_type": "fall_detected", "confidence": 0.30, "static_seconds": 0},
        baseline=None,
    )
    assert level == 1
    assert "低置信度" in reason
    assert "0.30" in reason


def test_grade_fall_low_conf_ignores_large_static(rules):
    # 跌倒分支只看置信度分档；静止再大，置信度低仍是 1 级
    level, _ = main.grade(
        {"event_type": "fall_detected", "confidence": 0.10, "static_seconds": 9999},
        baseline=None,
    )
    assert level == 1


def test_grade_fall_missing_confidence_and_static_defaults_to_level1(rules):
    # 缺失 confidence / static_seconds 时应按 0 处理 → 低置信度 1 级
    level, _ = main.grade({"event_type": "fall_detected"}, baseline=None)
    assert level == 1


# ===========================================================================
# grade() —— 静止类事件（个人基线缺失 / 生效 / 边界）
# ===========================================================================
def test_grade_static_no_baseline_below_threshold_is_level0(rules):
    level, reason = main.grade(
        {"event_type": "static_too_long", "static_seconds": 20 * 60 - 1},
        baseline=None,
    )
    assert level == 0
    assert "未超过个人基线" in reason


def test_grade_static_no_baseline_boundary_equal_is_level1(rules):
    # 恰好等于 20 分钟（limit_min*60）→ 一级
    level, reason = main.grade(
        {"event_type": "static_too_long", "static_seconds": 20 * 60},
        baseline=None,
    )
    assert level == 1
    assert "20 分钟" in reason
    assert "个人阈值 20 分钟" in reason


def test_grade_static_personal_baseline_raises_threshold(rules):
    # 基线最长静止 40 分钟 → 阈值取 max(20, 40*1.5=60) = 60 分钟 = 3600s
    level, reason = main.grade(
        {"event_type": "static_too_long", "static_seconds": 3600},
        baseline={"max_static_minutes": 40},
    )
    assert level == 1
    assert "60 分钟" in reason
    assert "个人阈值 60 分钟" in reason


def test_grade_static_personal_baseline_just_below_is_level0(rules):
    level, _ = main.grade(
        {"event_type": "static_too_long", "static_seconds": 3599},
        baseline={"max_static_minutes": 40},
    )
    assert level == 0


def test_grade_static_low_baseline_does_not_lower_threshold(rules):
    # 基线 5 分钟 → 5*1.5=7.5→7，max(20,7)=20，阈值不降到 7
    level, _ = main.grade(
        {"event_type": "no_motion", "static_seconds": 20 * 60},
        baseline={"max_static_minutes": 5},
    )
    assert level == 1


def test_grade_static_zero_baseline_uses_default_threshold(rules):
    # baseline.max_static_minutes == 0 为假值 → 走默认 20 分钟阈值
    level, _ = main.grade(
        {"event_type": "abnormal_static", "static_seconds": 20 * 60 - 1},
        baseline={"max_static_minutes": 0},
    )
    assert level == 0


@pytest.mark.parametrize("etype", ["static_too_long", "no_motion", "abnormal_static"])
def test_grade_all_static_event_types_trigger_level1(rules, etype):
    level, reason = main.grade(
        {"event_type": etype, "static_seconds": 20 * 60},
        baseline=None,
    )
    assert level == 1
    assert "静止" in reason


# ===========================================================================
# grade() —— 夜间离床 / 其它事件
# ===========================================================================
def test_grade_night_wander_is_level1(rules):
    level, reason = main.grade({"event_type": "night_wander"}, baseline=None)
    assert level == 1
    assert "夜间离床" in reason


def test_grade_unknown_event_is_level0(rules):
    level, reason = main.grade({"event_type": "activity"}, baseline=None)
    assert level == 0
    assert reason == "非告警事件"


# ===========================================================================
# parse_ts()
# ===========================================================================
def _now_window():
    before = datetime.now() - timedelta(seconds=1)
    after = datetime.now() + timedelta(seconds=1)
    return before, after


def test_parse_ts_none_returns_current_time():
    before, after = _now_window()
    result = main.parse_ts(None)
    assert isinstance(result, datetime)
    assert result.tzinfo is None
    assert before <= result <= after


def test_parse_ts_empty_string_returns_current_time():
    before, after = _now_window()
    result = main.parse_ts("")
    assert before <= result <= after


def test_parse_ts_naive_iso_returns_same_naive_datetime():
    result = main.parse_ts("2026-12-01T10:23:00")
    assert result == datetime(2026, 12, 1, 10, 23, 0)
    assert result.tzinfo is None


def test_parse_ts_strips_surrounding_whitespace():
    result = main.parse_ts("  2026-12-01T10:23:00  ")
    assert result == datetime(2026, 12, 1, 10, 23, 0)


def test_parse_ts_z_suffix_equals_explicit_utc_offset():
    # 'Z' 应被替换为 +00:00，两者解析结果一致
    with_z = main.parse_ts("2026-12-01T10:23:00Z")
    with_offset = main.parse_ts("2026-12-01T10:23:00+00:00")
    assert with_z == with_offset
    assert with_z.tzinfo is None


def test_parse_ts_tz_aware_is_converted_to_local_naive():
    # 带 +08:00 的输入须转换为本地时区并去掉 tzinfo
    result = main.parse_ts("2026-12-01T10:23:00+08:00")
    expected = (
        datetime(2026, 12, 1, 10, 23, tzinfo=timezone(timedelta(hours=8)))
        .astimezone()
        .replace(tzinfo=None)
    )
    assert result == expected
    assert result.tzinfo is None


def test_parse_ts_invalid_string_returns_current_time():
    before, after = _now_window()
    result = main.parse_ts("not-a-timestamp")
    assert before <= result <= after


# ===========================================================================
# _is_placeholder()
# ===========================================================================
@pytest.mark.parametrize(
    "value, expected",
    [
        ("<RDS内网地址>", True),      # 尖括号包裹的占位符
        ("  <abc>  ", True),          # 前后空白应被 strip 后判定
        ("CHANGE_ME_xxx", True),      # CHANGE_ME 前缀
        ("REPLACE_ME", True),         # REPLACE_ME 前缀
        ("127.0.0.1", False),         # 正常地址
        ("", False),                  # 空串
        ("<unclosed", False),         # 有 < 无 >
        ("unclosed>", False),         # 有 > 无 <
        (123, False),                 # 非字符串
        (None, False),                # None
        (["<x>"], False),             # 非字符串容器
    ],
)
def test_is_placeholder(value, expected):
    assert main._is_placeholder(value) is expected


# ===========================================================================
# _load_rules()
# ===========================================================================
def test_load_rules_defaults_when_no_env_and_no_file(monkeypatch):
    _clear_rule_env(monkeypatch)
    with patch("main.os.path.exists", return_value=False):
        result = main._load_rules()
    assert result == main.DEFAULT_RULES
    assert result is not main.DEFAULT_RULES  # 返回的是副本，不能就地改默认值


def test_load_rules_env_overrides_and_casts(monkeypatch):
    _clear_rule_env(monkeypatch)
    monkeypatch.setenv("FALL_CONF_HIGH", "0.90")
    monkeypatch.setenv("STATIC_SECONDS_EMERGENCY", "900")
    monkeypatch.setenv("STATIC_MINUTES_LEVEL1", "30")
    with patch("main.os.path.exists", return_value=False):
        result = main._load_rules()
    assert result["fall_conf_high"] == 0.90
    assert isinstance(result["fall_conf_high"], float)
    assert result["static_seconds_emergency"] == 900
    assert isinstance(result["static_seconds_emergency"], int)
    assert result["static_minutes_level1"] == 30


def test_load_rules_empty_env_value_is_ignored(monkeypatch):
    _clear_rule_env(monkeypatch)
    monkeypatch.setenv("FALL_CONF_MID", "")
    with patch("main.os.path.exists", return_value=False):
        result = main._load_rules()
    assert result["fall_conf_mid"] == main.DEFAULT_RULES["fall_conf_mid"]


def test_load_rules_invalid_env_value_falls_back_and_warns(monkeypatch, capsys):
    _clear_rule_env(monkeypatch)
    monkeypatch.setenv("STATIC_SECONDS_EMERGENCY", "abc")
    with patch("main.os.path.exists", return_value=False):
        result = main._load_rules()
    assert result["static_seconds_emergency"] == main.DEFAULT_RULES["static_seconds_emergency"]
    out = capsys.readouterr().out
    assert "STATIC_SECONDS_EMERGENCY" in out
    assert "非法" in out


def test_load_rules_json_overrides_and_casts(monkeypatch):
    _clear_rule_env(monkeypatch)
    data = {
        "fall_conf_high": "0.95",
        "static_minutes_level1": "35",
        "unknown_key": 1,          # 未知键应被忽略
    }
    with patch("main.os.path.exists", return_value=True), \
            patch("builtins.open", mock_open(read_data="{}")), \
            patch("main.json.load", return_value=data):
        result = main._load_rules()
    assert result["fall_conf_high"] == 0.95
    assert isinstance(result["fall_conf_high"], float)
    assert result["static_minutes_level1"] == 35
    assert isinstance(result["static_minutes_level1"], int)
    assert "unknown_key" not in result
    # data 中未出现的键保持默认
    assert result["fall_conf_mid"] == main.DEFAULT_RULES["fall_conf_mid"]


def test_load_rules_json_read_error_falls_back_and_warns(monkeypatch, capsys):
    _clear_rule_env(monkeypatch)
    with patch("main.os.path.exists", return_value=True), \
            patch("builtins.open", mock_open(read_data="{bad json")), \
            patch("main.json.load", side_effect=ValueError("bad json")):
        result = main._load_rules()
    assert result == main.DEFAULT_RULES
    out = capsys.readouterr().out
    assert "读取" in out
    assert "失败" in out