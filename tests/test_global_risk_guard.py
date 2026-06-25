"""GlobalRiskGuard boundary tests.

Run: python -m pytest tests/test_global_risk_guard.py -v
"""
import sys
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pytest
from src.core.global_risk_guard import (
    GlobalStopLoss,
    DailyLossCircuit,
    OvernightGapGuard,
    GlobalRiskGuard,
)


# ═══════════════════════════════════════════════════════════════
# GlobalStopLoss — single-position -5% hard cut
# ═══════════════════════════════════════════════════════════════

class TestGlobalStopLoss:
    """-5% hard stop with boundary precision."""

    @pytest.fixture
    def guard(self):
        g = GlobalStopLoss()
        g.enabled = True
        return g

    def test_boundary_above_threshold_holds(self, guard):
        """-4.99% → HOLD (above threshold, no trigger)."""
        result = guard.evaluate(buy_price=100.0, current_price=95.01)
        assert result["action"] == "HOLD"
        assert result["exit_price"] is None

    def test_boundary_at_threshold_forces_exit(self, guard):
        """-5.00% → FORCE_EXIT (exact boundary, must trigger)."""
        result = guard.evaluate(buy_price=100.0, current_price=95.00)
        assert result["action"] == "FORCE_EXIT"
        assert result["exit_price"] == 95.00
        assert "硬止损" in result["reason"]

    def test_boundary_below_threshold_forces_exit(self, guard):
        """-5.01% → FORCE_EXIT."""
        result = guard.evaluate(buy_price=100.0, current_price=94.99)
        assert result["action"] == "FORCE_EXIT"
        assert result["exit_price"] == 94.99

    def test_4_decimal_places_trigger(self, guard):
        """-5.0012% rounds to -5.00% → FORCE_EXIT."""
        # buy=10.00, current=9.49988 → pnl = -5.0012% → rounds to -5.00% → trigger
        result = guard.evaluate(buy_price=10.0, current_price=9.49988)
        assert result["action"] == "FORCE_EXIT"

    def test_4_decimal_places_no_trigger(self, guard):
        """-4.99% stays -4.99% → HOLD (not below -5.00%)."""
        # buy=10.00, current=9.501 → pnl = -4.99% → HOLD
        result = guard.evaluate(buy_price=10.0, current_price=9.501)
        assert result["action"] == "HOLD"

    def test_exact_95_percent_trigger(self, guard):
        """buy=10.00, current=9.50 → exact -5% → FORCE_EXIT."""
        result = guard.evaluate(buy_price=10.0, current_price=9.50)
        assert result["action"] == "FORCE_EXIT"
        assert abs(result["exit_price"] - 9.50) < 0.0001

    def test_disabled_never_triggers(self):
        """When disabled, always HOLD."""
        g = GlobalStopLoss()
        g.enabled = False
        result = g.evaluate(buy_price=100.0, current_price=90.0)
        assert result["action"] == "HOLD"

    def test_profit_holds(self, guard):
        """+5% profit → HOLD."""
        result = guard.evaluate(buy_price=100.0, current_price=105.0)
        assert result["action"] == "HOLD"

    def test_small_loss_holds(self, guard):
        """-1% loss → HOLD."""
        result = guard.evaluate(buy_price=100.0, current_price=99.0)
        assert result["action"] == "HOLD"

    def test_default_threshold_is_negative_5_percent(self):
        """Default threshold is -0.05."""
        g = GlobalStopLoss()
        assert g.threshold == -0.05

    def test_custom_threshold(self):
        """Custom threshold respected."""
        g = GlobalStopLoss(threshold=-0.03)
        g.enabled = True
        result = g.evaluate(buy_price=100.0, current_price=96.5)
        assert result["action"] == "FORCE_EXIT"  # -3.5% < -3%
        result2 = g.evaluate(buy_price=100.0, current_price=97.5)
        assert result2["action"] == "HOLD"  # -2.5% > -3%


# ═══════════════════════════════════════════════════════════════
# OvernightGapGuard — open price vs buy price gap check
# ═══════════════════════════════════════════════════════════════

class TestOvernightGapGuard:
    """Gap-open -5% immediate exit at open_price."""

    @pytest.fixture
    def guard(self):
        g = OvernightGapGuard()
        g.enabled = True
        return g

    def test_gap_at_threshold_forces_exit(self, guard):
        """open=95, buy=100 → -5% gap → FORCE_EXIT at open_price."""
        result = guard.evaluate(buy_price=100.0, open_price=95.0)
        assert result["action"] == "FORCE_EXIT"
        assert result["exit_price"] == 95.0
        assert "跳空" in result["reason"]

    def test_gap_below_threshold_forces_exit(self, guard):
        """open=94, buy=100 → -6% gap → FORCE_EXIT at open_price."""
        result = guard.evaluate(buy_price=100.0, open_price=94.0)
        assert result["action"] == "FORCE_EXIT"
        assert result["exit_price"] == 94.0

    def test_gap_above_threshold_holds(self, guard):
        """open=95.01, buy=100 → -4.99% gap → HOLD."""
        result = guard.evaluate(buy_price=100.0, open_price=95.01)
        assert result["action"] == "HOLD"
        assert result["exit_price"] is None

    def test_no_gap_holds(self, guard):
        """open=100, buy=100 → no gap → HOLD."""
        result = guard.evaluate(buy_price=100.0, open_price=100.0)
        assert result["action"] == "HOLD"

    def test_gap_up_holds(self, guard):
        """open=105, buy=100 → +5% gap up → HOLD."""
        result = guard.evaluate(buy_price=100.0, open_price=105.0)
        assert result["action"] == "HOLD"

    def test_disabled_never_triggers(self):
        """When disabled, even -10% gap → HOLD."""
        g = OvernightGapGuard()
        g.enabled = False
        result = g.evaluate(buy_price=100.0, open_price=90.0)
        assert result["action"] == "HOLD"

    def test_float_precision_gap(self, guard):
        """buy=10.00, open=9.50 → exact -5% → FORCE_EXIT."""
        result = guard.evaluate(buy_price=10.0, open_price=9.50)
        assert result["action"] == "FORCE_EXIT"

    def test_default_threshold(self):
        """Default is -0.05."""
        g = OvernightGapGuard()
        assert g.threshold == -0.05


# ═══════════════════════════════════════════════════════════════
# DailyLossCircuit — daily total P&L -3% position reduction
# ═══════════════════════════════════════════════════════════════

class TestDailyLossCircuit:
    """Single-day -3% circuit breaker → reduce positions."""

    @pytest.fixture
    def guard(self):
        g = DailyLossCircuit()
        g.enabled = True
        return g

    def test_at_threshold_reduces(self, guard):
        """-3.00% exact → REDUCE_POSITION."""
        result = guard.evaluate(daily_total_pnl_pct=-0.03)
        assert result["action"] == "REDUCE_POSITION"
        assert "降仓" in result["reason"]

    def test_below_threshold_reduces(self, guard):
        """-3.50% → REDUCE_POSITION."""
        result = guard.evaluate(daily_total_pnl_pct=-0.035)
        assert result["action"] == "REDUCE_POSITION"

    def test_above_threshold_holds(self, guard):
        """-2.99% → HOLD."""
        result = guard.evaluate(daily_total_pnl_pct=-0.0299)
        assert result["action"] == "HOLD"

    def test_neutral_holds(self, guard):
        """0% → HOLD."""
        result = guard.evaluate(daily_total_pnl_pct=0.0)
        assert result["action"] == "HOLD"

    def test_profit_holds(self, guard):
        """+5% → HOLD."""
        result = guard.evaluate(daily_total_pnl_pct=0.05)
        assert result["action"] == "HOLD"

    def test_disabled_never_triggers(self):
        """Disabled → always HOLD."""
        g = DailyLossCircuit()
        g.enabled = False
        result = g.evaluate(daily_total_pnl_pct=-0.10)
        assert result["action"] == "HOLD"

    def test_none_pnl_holds(self, guard):
        """None P&L → HOLD (no data)."""
        result = guard.evaluate(daily_total_pnl_pct=None)
        assert result["action"] == "HOLD"

    def test_default_threshold(self):
        """Default is -0.03."""
        g = DailyLossCircuit()
        assert g.threshold == -0.03

    def test_default_reduce_ratio(self):
        """Default reduce_to_ratio is 0.30."""
        g = DailyLossCircuit()
        assert g.reduce_to_ratio == 0.30

    def test_reduce_ratio_in_reason(self, guard):
        """Reason includes target ratio."""
        result = guard.evaluate(daily_total_pnl_pct=-0.04)
        assert "30%" in result["reason"] or "0.3" in result["reason"]


# ═══════════════════════════════════════════════════════════════
# GlobalRiskGuard — orchestrator with priority
# ═══════════════════════════════════════════════════════════════

class TestGlobalRiskGuard:
    """Orchestrator: priority OvernightGap > GlobalStop > DailyLossCircuit."""

    @pytest.fixture
    def guard(self):
        g = GlobalRiskGuard()
        g.stop_loss.enabled = True
        g.daily_circuit.enabled = True
        g.gap_guard.enabled = True
        return g

    # ── Priority: Gap > StopLoss > DailyCircuit ──

    def test_gap_priority_over_stoploss(self, guard):
        """Gap + stop both triggered → gap wins."""
        # open_price already indicates -6% gap, current_price also at -6%
        position = {
            "code": "000001", "buy_price": 100.0,
            "current_price": 94.0, "open_price": 94.0, "holding_days": 3,
            "pnl_pct": -6.0,
        }
        result = guard.evaluate(position, daily_total_pnl_pct=-0.01)
        assert result["action"] == "FORCE_EXIT"
        assert result["exit_price"] == 94.0  # open_price, not current_price
        assert "跳空" in result["reason"]

    def test_stoploss_priority_over_daily_circuit(self, guard):
        """Stop loss + daily circuit both triggered → stop loss wins."""
        position = {
            "code": "000001", "buy_price": 100.0,
            "current_price": 94.5, "open_price": 100.0, "holding_days": 3,
            "pnl_pct": -5.5,
        }
        result = guard.evaluate(position, daily_total_pnl_pct=-0.04)
        assert result["action"] == "FORCE_EXIT"
        assert "硬止损" in result["reason"]

    def test_daily_circuit_when_stoploss_not_triggered(self, guard):
        """No gap, no stop → daily circuit triggers REDUCE."""
        position = {
            "code": "000001", "buy_price": 100.0,
            "current_price": 99.0, "open_price": 100.0, "holding_days": 3,
            "pnl_pct": -1.0,
        }
        result = guard.evaluate(position, daily_total_pnl_pct=-0.04)
        assert result["action"] == "REDUCE_POSITION"
        assert "降仓" in result["reason"]

    def test_no_triggers_all_hold(self, guard):
        """All checks pass → HOLD."""
        position = {
            "code": "000001", "buy_price": 100.0,
            "current_price": 101.0, "open_price": 100.5, "holding_days": 3,
            "pnl_pct": 1.0,
        }
        result = guard.evaluate(position, daily_total_pnl_pct=0.01)
        assert result["action"] == "HOLD"
        assert result["exit_price"] is None

    # ── Partial disable scenarios ──

    def test_only_stoploss_enabled(self, guard):
        """Only stop loss active."""
        guard.gap_guard.enabled = False
        guard.daily_circuit.enabled = False
        position = {
            "code": "000001", "buy_price": 100.0,
            "current_price": 93.0, "open_price": 90.0, "holding_days": 3,
            "pnl_pct": -7.0,
        }
        result = guard.evaluate(position, daily_total_pnl_pct=-0.04)
        assert result["action"] == "FORCE_EXIT"
        assert "硬止损" in result["reason"]

    def test_all_disabled(self):
        """All modules disabled → always HOLD (explicitly disable for test isolation)."""
        g = GlobalRiskGuard()
        g.stop_loss.enabled = False
        g.daily_circuit.enabled = False
        g.gap_guard.enabled = False
        position = {
            "code": "000001", "buy_price": 100.0,
            "current_price": 80.0, "open_price": 85.0, "holding_days": 3,
            "pnl_pct": -20.0,
        }
        result = g.evaluate(position, daily_total_pnl_pct=-0.10)
        assert result["action"] == "HOLD"

    # ── Reason field quality ──

    def test_reason_contains_code(self, guard):
        """Reason includes stock code."""
        position = {
            "code": "000001", "buy_price": 100.0,
            "current_price": 94.0, "open_price": 100.0, "holding_days": 3,
            "pnl_pct": -6.0,
        }
        result = guard.evaluate(position, daily_total_pnl_pct=-0.01)
        assert "000001" in result["reason"]

    def test_reason_contains_pnl(self, guard):
        """Reason includes P&L percentage."""
        position = {
            "code": "000001", "buy_price": 100.0,
            "current_price": 94.5, "open_price": 100.0, "holding_days": 3,
            "pnl_pct": -5.5,
        }
        result = guard.evaluate(position, daily_total_pnl_pct=-0.01)
        assert "-5.5" in result["reason"] or "5.5" in result["reason"]

    # ── Edge: missing optional fields ──

    def test_missing_open_price_uses_current(self, guard):
        """No open_price in position → gap guard cannot trigger, fallback to stop loss."""
        position = {
            "code": "000002", "buy_price": 100.0,
            "current_price": 94.0, "holding_days": 3,
            "pnl_pct": -6.0,
        }
        result = guard.evaluate(position, daily_total_pnl_pct=-0.01)
        # open_price defaults to current_price → gap won't trigger
        # but stop loss should catch -6%
        assert result["action"] == "FORCE_EXIT"
        assert "硬止损" in result["reason"]

    def test_missing_pnl_pct_computed(self, guard):
        """If pnl_pct not given, compute from buy/current price."""
        position = {
            "code": "000003", "buy_price": 100.0,
            "current_price": 94.0, "open_price": 100.0, "holding_days": 3,
        }
        result = guard.evaluate(position, daily_total_pnl_pct=-0.01)
        # pnl_pct auto-computed: (94-100)/100 = -6% → stop loss
        assert result["action"] == "FORCE_EXIT"

    def test_default_position_values(self, guard):
        """Minimal position dict gets sensible defaults."""
        position = {"code": "000004", "buy_price": 100.0, "current_price": 110.0}
        result = guard.evaluate(position)
        assert result["action"] == "HOLD"
