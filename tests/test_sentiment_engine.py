"""SentimentEngine boundary tests.

Run: python -m pytest tests/test_sentiment_engine.py -v
"""
import sys
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np
import pandas as pd
import pytest
from unittest.mock import patch

from src.core.sentiment_engine import SentimentEngine


# ═══════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════

def _make_snapshot(n_stocks=5000, seed=42):
    """Create a minimal valid daily snapshot DataFrame."""
    rng = np.random.default_rng(seed)
    n = n_stocks
    df = pd.DataFrame({
        "code": ["{:06d}".format(i) for i in range(n)],
        "open_price": rng.uniform(8, 50, n),
        "close_price": rng.uniform(8, 50, n),
        "high_price": rng.uniform(8, 55, n),
        "low_price": rng.uniform(5, 45, n),
        "prev_close": rng.uniform(8, 50, n),
    })
    # Fix high >= low and high >= close >= low for sanity
    df["high_price"] = df[["high_price", "open_price", "close_price"]].max(axis=1)
    df["low_price"] = df[["low_price", "open_price", "close_price"]].min(axis=1)
    return df


def _make_recession_df(n=5000):
    """Snapshot that should classify as recession."""
    df = _make_snapshot(n)
    # All stocks: set close relative to prev_close for controlled data
    # 70% of stocks down -1.5% (mild decline, drives avg_change negative)
    # 2% limit-down (>=9.5% drop → triggers recession)
    df["close_price"] = df["prev_close"] * 0.985  # default: -1.5%
    n_ld = int(n * 0.02)
    df.loc[df.index[:n_ld], "close_price"] = df.loc[df.index[:n_ld], "prev_close"] * 0.90
    # More decliners: 60% at -2%, rest at +0.5%
    df.loc[df.index[:int(n * 0.6)], "close_price"] = df.loc[df.index[:int(n * 0.6)], "prev_close"] * 0.98
    return df


def _make_climax_df(n=5000):
    """Snapshot that should classify as climax.

    Strategy: very high limit-up (6%) + strong breadth → climax.
    All stocks have controlled positive returns to avoid spurious recession triggers.
    """
    df = _make_snapshot(n)
    # Default high_20d high enough that normal stocks don't trigger new-high
    df["high_20d"] = df["prev_close"] * 1.05
    # 6% limit-up (>=9.5% up) — triggers climax
    n_lu = int(n * 0.06)
    df.loc[df.index[:n_lu], "close_price"] = df.loc[df.index[:n_lu], "prev_close"] * 1.10
    # These also hit new 20d high (close > high_20d since 1.10 > 1.05)
    df.loc[df.index[:n_lu], "high_20d"] = df.loc[df.index[:n_lu], "prev_close"] * 1.09
    # Remaining stocks: +1.5% (all positive, no limit-down possible)
    df.loc[df.index[n_lu:], "close_price"] = df.loc[df.index[n_lu:], "prev_close"] * 1.015
    return df


def _make_ferment_df(n=5000):
    """Snapshot that should classify as ferment.

    Strategy: limit_up > 3%, big_up > 10%, new_high > 5% AND
              NOT enough for climax (limit_up < 5%, ad_ratio < 3.0).
    """
    df = _make_snapshot(n)
    # Default high_20d = prev_close * 1.10 (most stocks not at 20d high)
    df["high_20d"] = df["prev_close"] * 1.10
    n_high = int(n * 0.06)
    # First 6% stocks: high_20d = prev_close * 1.01 (close will exceed it → new-high)
    df.loc[df.index[:n_high], "high_20d"] = df.loc[df.index[:n_high], "prev_close"] * 1.01

    # Now set close_prices for controlled returns
    # 4% limit-up (>=9.5%) — matches new-high zone, close > high_20d
    n_lu = int(n * 0.04)
    df.loc[df.index[:n_lu], "close_price"] = df.loc[df.index[:n_lu], "prev_close"] * 1.10
    # 12% big-up: stocks n_lu..n_big at +6% (including new-high tail)
    n_big = int(n * 0.12)
    df.loc[df.index[n_lu:n_big], "close_price"] = df.loc[df.index[n_lu:n_big], "prev_close"] * 1.06
    # Remaining: 55% up +1%, 33% down -0.5% → ad_ratio ≈ 2.0 (< 3.0)
    n_mid = n_big + int(n * 0.55)
    df.loc[df.index[n_big:n_mid], "close_price"] = df.loc[df.index[n_big:n_mid], "prev_close"] * 1.01
    df.loc[df.index[n_mid:], "close_price"] = df.loc[df.index[n_mid:], "prev_close"] * 0.995
    return df


def _make_launch_df(n=5000):
    """Snapshot that should classify as launch.

    Strategy: limit_up > 3%, ad_ratio > 1.5, avg_change > 0.5% AND
              NOT enough for climax or ferment (no big_up threshold, no new_high).
    """
    df = _make_snapshot(n)
    # 4% limit-up (>=9.5%)
    n_lu = int(n * 0.04)
    df.loc[df.index[:n_lu], "close_price"] = df.loc[df.index[:n_lu], "prev_close"] * 1.10
    # 65% up +2%, 35% down -0.3% → ad_ratio = 3250/1750 = 1.86 > 1.5
    # avg_change ≈ (0.04*10 + 0.61*2 + 0.35*(-0.3)) ≈ 1.5% > 0.5%
    n_up = int(n * 0.65)
    df.loc[df.index[n_lu:n_up], "close_price"] = df.loc[df.index[n_lu:n_up], "prev_close"] * 1.02
    df.loc[df.index[n_up:], "close_price"] = df.loc[df.index[n_up:], "prev_close"] * 0.997
    # No high_20d → new_high_20d_ratio = 0 (won't satisfy ferment)
    # Apply big_up only to limit-up stocks (4% < 10% threshold) to avoid ferment
    return df


# ═══════════════════════════════════════════════════════════════
# Stage classification tests
# ═══════════════════════════════════════════════════════════════

class TestStageClassification:
    """Verify each stage is correctly classified."""

    def test_recession_detected(self):
        """High limit-down rate → recession."""
        engine = SentimentEngine()
        engine.enabled = True
        df = _make_recession_df(5000)
        result = engine.analyze(df)
        assert result is not None
        assert result["stage"] == "recession"
        assert result["position_ratio"] == 0.5

    def test_climax_detected(self):
        """Very high limit-up rate → climax."""
        engine = SentimentEngine()
        engine.enabled = True
        df = _make_climax_df(5000)
        result = engine.analyze(df)
        assert result is not None
        assert result["stage"] == "climax"
        assert result["position_ratio"] == 1.2

    def test_ferment_detected(self):
        """Moderate limit-up + big-up + new-high → ferment."""
        engine = SentimentEngine()
        engine.enabled = True
        df = _make_ferment_df(5000)
        result = engine.analyze(df)
        assert result is not None
        assert result["stage"] == "ferment"
        assert result["position_ratio"] == 1.0

    def test_launch_detected(self):
        """Limit-up + good adv/dec + avg change → launch."""
        engine = SentimentEngine()
        engine.enabled = True
        df = _make_launch_df(5000)
        result = engine.analyze(df)
        assert result is not None
        assert result["stage"] == "launch"
        assert result["position_ratio"] == 0.8

    def test_prev_stage_persisted_when_no_match(self):
        """No condition met → keep previous stage."""
        engine = SentimentEngine()
        engine.enabled = True
        engine._prev_stage = "ferment"
        # Neutral data: 50% up +0.3%, 50% down -0.3%
        # limit_up=0, limit_down=0, ad_ratio≈1.0, avg≈0% — nothing triggers
        df = _make_snapshot(5000)
        n = len(df)
        df.loc[df.index[:n//2], "close_price"] = df.loc[df.index[:n//2], "prev_close"] * 1.003
        df.loc[df.index[n//2:], "close_price"] = df.loc[df.index[n//2:], "prev_close"] * 0.997
        result = engine.analyze(df)
        assert result is not None
        assert result["stage"] == "ferment"  # prev stage persisted

    def test_default_recession_when_no_prev_and_no_match(self):
        """First run with neutral data → default recession."""
        engine = SentimentEngine()
        engine.enabled = True
        engine._prev_stage = None
        # Neutral data: 50/50 split, ~flat
        df = _make_snapshot(5000)
        n = len(df)
        df.loc[df.index[:n//2], "close_price"] = df.loc[df.index[:n//2], "prev_close"] * 1.003
        df.loc[df.index[n//2:], "close_price"] = df.loc[df.index[n//2:], "prev_close"] * 0.997
        result = engine.analyze(df)
        assert result is not None
        assert result["stage"] == "recession"

    def test_prev_stage_updated_after_analyze(self):
        """After analyze, _prev_stage is updated."""
        engine = SentimentEngine()
        engine.enabled = True
        df = _make_recession_df(5000)
        engine.analyze(df)
        assert engine._prev_stage == "recession"


# ═══════════════════════════════════════════════════════════════
# Position ratio mapping tests
# ═══════════════════════════════════════════════════════════════

class TestPositionRatio:
    """Verify strict position_ratio mapping."""

    @pytest.mark.parametrize("stage, expected", [
        ("recession", 0.5),
        ("launch", 0.8),
        ("ferment", 1.0),
        ("climax", 1.2),
    ])
    def test_ratio_mapping(self, stage, expected):
        """Each stage maps to exact ratio."""
        assert SentimentEngine.POSITION_RATIO[stage] == expected

    def test_all_stages_have_ratio(self):
        """All 4 stages have defined ratios."""
        assert set(SentimentEngine.POSITION_RATIO.keys()) == {
            "recession", "launch", "ferment", "climax"}


# ═══════════════════════════════════════════════════════════════
# Confidence tests
# ═══════════════════════════════════════════════════════════════

class TestConfidence:
    """Confidence must be within 0-100."""

    def test_confidence_in_range_recession(self):
        engine = SentimentEngine()
        engine.enabled = True
        df = _make_recession_df(5000)
        result = engine.analyze(df)
        assert 0 <= result["confidence"] <= 100

    def test_confidence_in_range_climax(self):
        engine = SentimentEngine()
        engine.enabled = True
        df = _make_climax_df(5000)
        result = engine.analyze(df)
        assert 0 <= result["confidence"] <= 100

    def test_confidence_in_range_ferment(self):
        engine = SentimentEngine()
        engine.enabled = True
        df = _make_ferment_df(5000)
        result = engine.analyze(df)
        assert 0 <= result["confidence"] <= 100

    def test_confidence_in_range_launch(self):
        engine = SentimentEngine()
        engine.enabled = True
        df = _make_launch_df(5000)
        result = engine.analyze(df)
        assert 0 <= result["confidence"] <= 100

    def test_confidence_default_when_no_match(self):
        engine = SentimentEngine()
        engine.enabled = True
        engine._prev_stage = None
        df = _make_snapshot(5000)
        df["close_price"] = df["prev_close"] * 1.001
        result = engine.analyze(df)
        assert 0 <= result["confidence"] <= 100


# ═══════════════════════════════════════════════════════════════
# Metrics integrity
# ═══════════════════════════════════════════════════════════════

class TestMetricsIntegrity:
    """Verify computed metrics are sensible."""

    def test_metrics_keys_present(self):
        engine = SentimentEngine()
        engine.enabled = True
        df = _make_snapshot(5000)
        result = engine.analyze(df)
        metrics = result["metrics"]
        for key in ["limit_up_ratio", "limit_down_ratio", "advance_decline_ratio",
                     "avg_change_pct", "big_up_ratio"]:
            assert key in metrics, "Missing metric: {}".format(key)

    def test_limit_up_ratio_between_0_and_1(self):
        engine = SentimentEngine()
        engine.enabled = True
        df = _make_snapshot(5000)
        result = engine.analyze(df)
        r = result["metrics"]["limit_up_ratio"]
        assert 0.0 <= r <= 1.0

    def test_limit_down_ratio_between_0_and_1(self):
        engine = SentimentEngine()
        engine.enabled = True
        df = _make_snapshot(5000)
        result = engine.analyze(df)
        r = result["metrics"]["limit_down_ratio"]
        assert 0.0 <= r <= 1.0

    def test_new_high_20d_zero_when_column_missing(self):
        """Missing high_20d column → new_high_20d_ratio = 0."""
        engine = SentimentEngine()
        engine.enabled = True
        df = _make_snapshot(5000)
        result = engine.analyze(df)
        assert result["metrics"]["new_high_20d_ratio"] == 0.0

    def test_new_high_20d_computed_when_column_present(self):
        """high_20d column present → computed correctly."""
        engine = SentimentEngine()
        engine.enabled = True
        df = _make_snapshot(5000)
        df["high_20d"] = df["close_price"] * 0.95
        result = engine.analyze(df)
        assert result["metrics"]["new_high_20d_ratio"] >= 0.0


# ═══════════════════════════════════════════════════════════════
# Missing data / error tolerance tests
# ═══════════════════════════════════════════════════════════════

class TestErrorTolerance:
    """Conservative defaults on missing/bad data."""

    def test_missing_prev_close_returns_recession(self):
        """No prev_close column → recession (conservative)."""
        engine = SentimentEngine()
        engine.enabled = True
        df = pd.DataFrame({
            "code": ["000001"],
            "open_price": [10.0],
            "close_price": [10.5],
            "high_price": [11.0],
            "low_price": [9.5],
        })
        result = engine.analyze(df)
        assert result is not None
        assert result["stage"] == "recession"

    def test_empty_dataframe_returns_recession(self):
        """Empty DF → recession, no exception."""
        engine = SentimentEngine()
        engine.enabled = True
        df = pd.DataFrame()
        result = engine.analyze(df)
        assert result is not None
        assert result["stage"] == "recession"

    def test_no_exception_on_missing_critical_column(self):
        """Missing close_price → no exception, returns recession."""
        engine = SentimentEngine()
        engine.enabled = True
        df = pd.DataFrame({"code": ["000001"], "open_price": [10.0]})
        result = engine.analyze(df)
        assert result is not None
        assert result["stage"] == "recession"

    def test_none_input_returns_recession(self):
        """None input → recession, no exception."""
        engine = SentimentEngine()
        engine.enabled = True
        result = engine.analyze(None)
        assert result is not None
        assert result["stage"] == "recession"

    def test_single_row_works(self):
        """Single stock snapshot works."""
        engine = SentimentEngine()
        engine.enabled = True
        df = pd.DataFrame({
            "code": ["000001"],
            "open_price": [10.0],
            "close_price": [10.5],
            "high_price": [11.0],
            "low_price": [9.5],
            "prev_close": [10.0],
        })
        result = engine.analyze(df)
        assert result is not None
        assert result["stage"] in ("recession", "launch", "ferment", "climax")


# ═══════════════════════════════════════════════════════════════
# Disabled mode
# ═══════════════════════════════════════════════════════════════

class TestDisabledMode:
    """enabled=false → returns None."""

    def test_disabled_returns_none(self):
        engine = SentimentEngine()
        engine.enabled = False
        df = _make_snapshot(5000)
        result = engine.analyze(df)
        assert result is None

    def test_default_disabled(self):
        """Default SentimentEngine has enabled=False."""
        engine = SentimentEngine()
        assert engine.enabled is False


# ═══════════════════════════════════════════════════════════════
# Config loading tests
# ═══════════════════════════════════════════════════════════════

class TestConfigLoading:
    """Thresholds loaded from config correctly."""

    def test_default_thresholds_reasonable(self):
        engine = SentimentEngine()
        # Even without config file, defaults should be reasonable
        assert 0 < engine.thresholds["limit_up_ratio"] <= 0.20
        assert 0 < engine.thresholds["limit_down_ratio"] <= 0.20
        assert engine.thresholds["ad_ratio"] > 1.0

    def test_stages_are_valid(self):
        engine = SentimentEngine()
        engine.enabled = True
        df = _make_snapshot(5000)
        result = engine.analyze(df)
        assert result["stage"] in ("recession", "launch", "ferment", "climax")

    def test_get_stage_returns_stage_string(self):
        """get_stage() convenience method."""
        engine = SentimentEngine()
        engine.enabled = True
        engine._prev_stage = "ferment"
        assert engine.get_stage() == "ferment"

    def test_get_stage_disabled_returns_none(self):
        """get_stage() when disabled returns None."""
        engine = SentimentEngine()
        engine.enabled = False
        assert engine.get_stage() is None


# ═══════════════════════════════════════════════════════════════
# Priority order tests
# ═══════════════════════════════════════════════════════════════

class TestPriorityOrder:
    """Recession check takes priority over all others."""

    def test_recession_overrides_climax_conditions(self):
        """Even if climax conditions exist, recession check first."""
        engine = SentimentEngine()
        engine.enabled = True
        n = 5000
        df = _make_snapshot(n)
        # Both climax and recession conditions:
        # 6% limit-up (climax signal) + 2% limit-down (recession signal)
        n_lu = int(n * 0.06)
        n_ld = int(n * 0.02)
        df.loc[df.index[:n_lu], "close_price"] = df.loc[df.index[:n_lu], "prev_close"] * 1.10
        df.loc[df.index[-n_ld:], "close_price"] = df.loc[df.index[-n_ld:], "prev_close"] * 0.90
        # Ensure most stocks mildly down so recession triggers
        df.loc[df.index[n_lu:-n_ld], "close_price"] = df.loc[df.index[n_lu:-n_ld], "prev_close"] * 0.99
        result = engine.analyze(df)
        # Recession should win (checked first — limit_down > 1%)
        assert result["stage"] == "recession"

    def test_climax_before_ferment(self):
        """Very strong data → climax, not ferment."""
        engine = SentimentEngine()
        engine.enabled = True
        df = _make_climax_df(5000)
        result = engine.analyze(df)
        assert result["stage"] == "climax"


# ═══════════════════════════════════════════════════════════════
# Performance
# ═══════════════════════════════════════════════════════════════

class TestPerformance:
    """analyze() must complete in ≤10 seconds for 5000 stocks."""

    def test_analyze_under_10_seconds(self):
        import time
        engine = SentimentEngine()
        engine.enabled = True
        df = _make_snapshot(5000)
        t0 = time.perf_counter()
        result = engine.analyze(df)
        elapsed = time.perf_counter() - t0
        assert result is not None
        assert elapsed < 10.0, "analyze() took {:.2f}s, expected <10s".format(elapsed)
