"""Auction Shadow Promotion boundary tests.

Run: python -m pytest tests/test_auction_shadow_promotion.py -v
"""
import sys
import os
import json
import tempfile
import shutil
from datetime import datetime, timedelta
from unittest.mock import MagicMock, Mock, patch

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.simulation.auction_shadow_runner import AuctionShadowRunner


# ═══════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════

def _make_cumulative_stats(total=25, wins=16, losses=9,
                             avg_profit=3.0, avg_loss=-2.0,
                             max_loss=-3.5, sharpe=0.8,
                             start_date="2026-05-20", last_date="2026-06-19"):
    """Create a cumulative stats dict for testing."""
    return {
        "start_date": start_date,
        "last_date": last_date,
        "total_signals": total,
        "win_signals": wins,
        "loss_signals": losses,
        "avg_profit_pct": avg_profit,
        "avg_loss_pct": avg_loss,
        "profit_loss_ratio": abs(avg_profit / avg_loss) if avg_loss != 0 else 0,
        "max_single_loss_pct": max_loss,
        "sharpe": sharpe,
        "daily_records": [],
    }


# ═══════════════════════════════════════════════════════════════
# _check_promotion_eligibility tests
# ═══════════════════════════════════════════════════════════════

class TestPromotionEligibility:
    """Verify the 5-condition promotion check."""

    def test_all_conditions_met_returns_eligible(self):
        """All 5 conditions met → eligible."""
        runner = AuctionShadowRunner()
        stats = _make_cumulative_stats(
            total=25, wins=16, losses=9,  # 64% win rate
            avg_profit=3.0, avg_loss=-1.8,  # PL ratio = 3.0/1.8 = 1.67
            max_loss=-3.5, sharpe=0.8)
        result = runner._check_promotion_eligibility(stats)
        assert result is not None
        assert result["eligible"] is True
        assert result["window_days"] > 0
        assert result["win_rate"] >= 0.55
        assert result["pl_ratio"] >= 1.5
        assert result["max_loss"] >= -5.0  # technically max_loss is negative, >= -0.05
        assert result["sharpe"] >= 0.5

    def test_insufficient_signals_returns_none(self):
        """Fewer than 20 signals → not eligible."""
        runner = AuctionShadowRunner()
        stats = _make_cumulative_stats(
            total=19, wins=15, losses=4,
            avg_profit=3.0, avg_loss=-1.0,
            max_loss=-3.0, sharpe=1.0)
        result = runner._check_promotion_eligibility(stats)
        assert result is None

    def test_win_rate_below_55_pct_returns_none(self):
        """Win rate < 55% → not eligible."""
        runner = AuctionShadowRunner()
        stats = _make_cumulative_stats(
            total=25, wins=13, losses=12,  # 52%
            avg_profit=4.0, avg_loss=-2.0,
            max_loss=-3.0, sharpe=0.8)
        result = runner._check_promotion_eligibility(stats)
        assert result is None

    def test_pl_ratio_below_1_5_returns_none(self):
        """PL ratio < 1.5 → not eligible."""
        runner = AuctionShadowRunner()
        stats = _make_cumulative_stats(
            total=25, wins=16, losses=9,
            avg_profit=1.5, avg_loss=-1.5,  # PL = 1.0
            max_loss=-3.0, sharpe=0.8)
        result = runner._check_promotion_eligibility(stats)
        assert result is None

    def test_max_loss_exceeds_5pct_returns_none(self):
        """Max single loss < -5% → not eligible."""
        runner = AuctionShadowRunner()
        stats = _make_cumulative_stats(
            total=25, wins=16, losses=9,
            avg_profit=3.0, avg_loss=-2.0,
            max_loss=-5.5, sharpe=0.8)
        result = runner._check_promotion_eligibility(stats)
        assert result is None

    def test_sharpe_below_0_5_returns_none(self):
        """Sharpe < 0.5 → not eligible."""
        runner = AuctionShadowRunner()
        stats = _make_cumulative_stats(
            total=25, wins=16, losses=9,
            avg_profit=3.0, avg_loss=-2.0,
            max_loss=-3.0, sharpe=0.3)
        result = runner._check_promotion_eligibility(stats)
        assert result is None

    def test_boundary_win_rate_55_exact_eligible(self):
        """Win rate = 55% exactly → eligible (boundary)."""
        runner = AuctionShadowRunner()
        # 20 signals, 11 wins = 55%
        stats = _make_cumulative_stats(
            total=20, wins=11, losses=9,
            avg_profit=3.0, avg_loss=-1.8,
            max_loss=-3.0, sharpe=0.8)
        result = runner._check_promotion_eligibility(stats)
        assert result is not None
        assert result["eligible"] is True

    def test_boundary_pl_ratio_1_5_exact_eligible(self):
        """PL ratio = 1.5 exactly → eligible (boundary)."""
        runner = AuctionShadowRunner()
        stats = _make_cumulative_stats(
            total=20, wins=11, losses=9,
            avg_profit=3.0, avg_loss=-2.0,  # PL = 3.0/2.0 = 1.5
            max_loss=-3.0, sharpe=0.8)
        result = runner._check_promotion_eligibility(stats)
        assert result is not None
        assert result["eligible"] is True

    def test_boundary_max_loss_5_exact_eligible(self):
        """Max loss = -5.0% exactly → eligible (boundary, <= used)."""
        runner = AuctionShadowRunner()
        stats = _make_cumulative_stats(
            total=20, wins=11, losses=9,
            avg_profit=3.0, avg_loss=-1.8,
            max_loss=-5.0, sharpe=0.8)
        result = runner._check_promotion_eligibility(stats)
        assert result is not None
        assert result["eligible"] is True

    def test_boundary_sharpe_0_5_exact_eligible(self):
        """Sharpe = 0.5 exactly → eligible (boundary)."""
        runner = AuctionShadowRunner()
        stats = _make_cumulative_stats(
            total=20, wins=11, losses=9,
            avg_profit=3.0, avg_loss=-1.8,
            max_loss=-3.0, sharpe=0.5)
        result = runner._check_promotion_eligibility(stats)
        assert result is not None
        assert result["eligible"] is True

    def test_reason_contains_all_metrics(self):
        """Eligibility reason contains win_rate, PL ratio, Sharpe."""
        runner = AuctionShadowRunner()
        stats = _make_cumulative_stats(
            total=25, wins=16, losses=9,
            avg_profit=3.0, avg_loss=-1.8,
            max_loss=-3.5, sharpe=0.8)
        result = runner._check_promotion_eligibility(stats)
        reason = result["reason"]
        assert "25" in reason or "信号" in reason
        assert "55" in reason or "64" in reason  # win rate displayed
        assert "1.6" in reason or "1.67" in reason  # PL ratio


# ═══════════════════════════════════════════════════════════════
# Cumulative stats update tests
# ═══════════════════════════════════════════════════════════════

class TestCumulativeStats:
    """Cumulative stats file read/write."""

    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()

    def teardown_method(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_load_empty_returns_fresh_stats(self):
        """No cumulative file → return fresh stats dict."""
        runner = AuctionShadowRunner()
        path = os.path.join(self.tmpdir, "nonexistent.json")
        stats = runner._load_cumulative_stats(path)
        assert stats["total_signals"] == 0
        assert stats["win_signals"] == 0
        assert stats["start_date"] is not None

    def test_update_adds_daily_record(self):
        """Updating cumulative stats increments counts."""
        runner = AuctionShadowRunner()
        path = os.path.join(self.tmpdir, "cumulative.json")
        stats = runner._load_cumulative_stats(path)

        # Simulate 5 signals: 3 wins (+2%, +3%, +1%), 2 losses (-2%, -4%)
        daily_pnl = [2.0, -2.0, 3.0, -4.0, 1.0]
        runner._update_cumulative_stats(stats, daily_pnl, "20260619", save_path=path)

        assert stats["total_signals"] == 5
        assert stats["win_signals"] == 3
        assert stats["loss_signals"] == 2
        assert stats["max_single_loss_pct"] == -4.0
        assert len(stats["daily_records"]) == 1

    def test_update_persists_to_file(self):
        """Stats are saved to JSON file."""
        runner = AuctionShadowRunner()
        path = os.path.join(self.tmpdir, "cumulative.json")
        stats = runner._load_cumulative_stats(path)
        runner._update_cumulative_stats(stats, [2.0, -1.0], "20260619", save_path=path)

        # Reload
        with open(path, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        assert loaded["total_signals"] == 2

    def test_update_accumulates_across_days(self):
        """Multiple days accumulate correctly."""
        runner = AuctionShadowRunner()
        path = os.path.join(self.tmpdir, "cumulative.json")
        stats = runner._load_cumulative_stats(path)

        runner._update_cumulative_stats(stats, [2.0, -1.0, 3.0], "20260617", save_path=path)
        runner._update_cumulative_stats(stats, [1.0, -2.0], "20260618", save_path=path)

        assert stats["total_signals"] == 5
        assert stats["win_signals"] == 3
        assert len(stats["daily_records"]) == 2

    def test_sharpe_calculation(self):
        """Sharpe ratio computed from daily P&L series."""
        runner = AuctionShadowRunner()
        path = os.path.join(self.tmpdir, "cumulative.json")
        stats = runner._load_cumulative_stats(path)

        # 5 days of consistent positive returns
        runner._update_cumulative_stats(stats, [2.0, 1.5], "20260615", save_path=path)
        runner._update_cumulative_stats(stats, [1.0], "20260616", save_path=path)
        runner._update_cumulative_stats(stats, [2.5, 1.0], "20260617", save_path=path)
        runner._update_cumulative_stats(stats, [1.5], "20260618", save_path=path)
        runner._update_cumulative_stats(stats, [2.0], "20260619", save_path=path)

        # With all positive returns, Sharpe should be positive
        assert stats["sharpe"] >= 0
        # PL ratio should be reasonable
        assert stats["profit_loss_ratio"] >= 0

    def test_profit_loss_ratio_calculation(self):
        """Profit/Loss ratio = avg_profit / abs(avg_loss)."""
        runner = AuctionShadowRunner()
        path = os.path.join(self.tmpdir, "cumulative.json")
        stats = runner._load_cumulative_stats(path)

        # 3 wins: +2%, +3%, +4% → avg_profit = 3%
        # 2 losses: -1%, -2% → avg_loss = -1.5%
        # PL ratio = 3.0 / 1.5 = 2.0
        runner._update_cumulative_stats(stats, [2.0, -1.0, 3.0, -2.0, 4.0], "20260619", save_path=path)
        assert stats["profit_loss_ratio"] == pytest.approx(2.0, rel=0.1)

    def test_max_single_loss_tracked(self):
        """max_single_loss_pct tracks worst single-signal loss."""
        runner = AuctionShadowRunner()
        path = os.path.join(self.tmpdir, "cumulative.json")
        stats = runner._load_cumulative_stats(path)

        runner._update_cumulative_stats(stats, [2.0, -1.0], "20260617", save_path=path)
        assert stats["max_single_loss_pct"] == -1.0

        runner._update_cumulative_stats(stats, [-4.5, 3.0], "20260618", save_path=path)
        assert stats["max_single_loss_pct"] == -4.5

    def test_empty_pnl_list_does_not_crash(self):
        """Updating with empty P&L list is a no-op."""
        runner = AuctionShadowRunner()
        path = os.path.join(self.tmpdir, "cumulative.json")
        stats = runner._load_cumulative_stats(path)
        runner._update_cumulative_stats(stats, [], "20260619", save_path=path)
        assert stats["total_signals"] == 0  # unchanged


# ═══════════════════════════════════════════════════════════════
# Config loading tests
# ═══════════════════════════════════════════════════════════════

class TestConfigLoading:
    """Promotion config defaults and loading."""

    def test_promotion_disabled_by_default(self):
        """promotion_auto_eval.enabled defaults to False."""
        runner = AuctionShadowRunner()
        assert runner.promotion_enabled is False

    def test_min_signals_default(self):
        """Default min_signals = 20."""
        runner = AuctionShadowRunner()
        assert runner.promotion_cfg["min_signals"] == 20

    def test_threshold_defaults(self):
        """All thresholds have reasonable defaults."""
        runner = AuctionShadowRunner()
        cfg = runner.promotion_cfg
        assert cfg["min_win_rate"] == 0.55
        assert cfg["min_pl_ratio"] == 1.5
        assert cfg["max_single_loss"] == -0.05
        assert cfg["min_sharpe"] == 0.5
        assert cfg["reset_after_idle_days"] == 60


# ═══════════════════════════════════════════════════════════════
# Feishu message format tests
# ═══════════════════════════════════════════════════════════════

class TestPromotionMessage:
    """Verify promotion push message format."""

    def test_message_title_contains_promotion(self):
        """Title: 【影子模式晋升申请】."""
        runner = AuctionShadowRunner()
        msg = runner._format_promotion_message({
            "eligible": True, "window_days": 30, "total_signals": 25,
            "win_rate": 0.64, "pl_ratio": 1.67, "max_loss": -3.5,
            "sharpe": 0.8, "start_date": "2026-05-20", "last_date": "2026-06-19",
        })
        assert "影子模式" in msg
        assert "晋升" in msg

    def test_message_contains_all_metrics(self):
        """All 5 metrics present in message."""
        runner = AuctionShadowRunner()
        msg = runner._format_promotion_message({
            "eligible": True, "window_days": 30, "total_signals": 25,
            "win_rate": 0.64, "pl_ratio": 1.67, "max_loss": -3.5,
            "sharpe": 0.8, "start_date": "2026-05-20", "last_date": "2026-06-19",
        })
        assert "25" in msg
        assert "64" in msg or "64.0" in msg
        assert "1.67" in msg or "1.7" in msg
        assert "3.5" in msg
        assert "0.8" in msg

    def test_message_no_auto_promotion(self):
        """Message explicitly says no auto-promotion."""
        runner = AuctionShadowRunner()
        msg = runner._format_promotion_message({
            "eligible": True, "window_days": 30, "total_signals": 25,
            "win_rate": 0.64, "pl_ratio": 1.67, "max_loss": -3.5,
            "sharpe": 0.8, "start_date": "2026-05-20", "last_date": "2026-06-19",
        })
        assert "不会自动" in msg or "手动" in msg or "人工" in msg


# ═══════════════════════════════════════════════════════════════
# Idle reset tests
# ═══════════════════════════════════════════════════════════════

class TestIdleReset:
    """Cumulative stats reset after idle period."""

    def test_idle_60_days_triggers_reset(self):
        """61 days since last signal → reset."""
        runner = AuctionShadowRunner()
        stats = _make_cumulative_stats(
            total=25, wins=16, losses=9,
            last_date="2026-04-19")  # 61 days before "today" 2026-06-19
        result = runner._check_idle_reset(stats, "20260619", idle_days=60)
        assert result is True  # should reset

    def test_idle_30_days_no_reset(self):
        """30 days since last signal → no reset."""
        runner = AuctionShadowRunner()
        stats = _make_cumulative_stats(
            total=25, wins=16, losses=9,
            last_date="2026-05-20")  # 30 days before
        result = runner._check_idle_reset(stats, "20260619", idle_days=60)
        assert result is False

    def test_no_last_date_no_reset(self):
        """No last_date → no reset."""
        runner = AuctionShadowRunner()
        stats = _make_cumulative_stats(last_date=None)
        result = runner._check_idle_reset(stats, "20260619", idle_days=60)
        assert result is False


# ═══════════════════════════════════════════════════════════════
# Signal outcome evaluation tests
# ═══════════════════════════════════════════════════════════════

class TestSignalOutcome:
    """T+1 signal outcome evaluation."""

    def test_win_when_t1_close_above_t_close(self):
        """T+1 close > T close → win."""
        runner = AuctionShadowRunner()
        pnl = runner._calc_signal_pnl(t_close=10.0, t1_close=10.5)
        assert pnl > 0
        assert runner._is_win(pnl) is True

    def test_loss_when_t1_close_below_t_close(self):
        """T+1 close < T close → loss."""
        runner = AuctionShadowRunner()
        pnl = runner._calc_signal_pnl(t_close=10.0, t1_close=9.8)
        assert pnl < 0
        assert runner._is_win(pnl) is False

    def test_loss_when_t1_close_equal_t_close(self):
        """T+1 close == T close → loss (not a win)."""
        runner = AuctionShadowRunner()
        pnl = runner._calc_signal_pnl(t_close=10.0, t1_close=10.0)
        assert pnl == 0.0
        assert runner._is_win(pnl) is False


# ═══════════════════════════════════════════════════════════════
# Integration: disabled mode
# ═══════════════════════════════════════════════════════════════

class TestDisabledMode:
    """When disabled, no promotion checks run."""

    def test_evaluate_and_push_when_disabled(self):
        """When promotion_enabled=False, evaluate_and_push is no-op."""
        runner = AuctionShadowRunner()
        runner.promotion_enabled = False
        # Should not raise, should not push
        with patch.object(runner, "_push_feishu") as mock_push:
            runner.evaluate_and_push_promotion()
            mock_push.assert_not_called()
