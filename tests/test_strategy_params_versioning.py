"""Strategy parameter versioning and fallback tests.

Run: python -m pytest tests/test_strategy_params_versioning.py -v
"""
import sys
import os
import tempfile
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pytest
import pandas as pd
import numpy as np

from src.core.strategy_param_loader import StrategyParamLoader


# ═══════════════════════════════════════════════════════════════
# Version switching tests
# ═══════════════════════════════════════════════════════════════

class TestVersionSwitching:
    """enabled=true → YAML values; enabled=false → fallback defaults."""

    def _make_yaml_config(self, tmp, name, content):
        path = os.path.join(tmp, "{}_params_v2.0.yaml".format(name))
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return path

    def test_enabled_false_uses_fallback(self):
        """When enabled=false, get() always returns fallback."""
        with tempfile.TemporaryDirectory() as tmp:
            self._make_yaml_config(tmp, "vcp", """
strategy: vcp
version: '2.0'
enabled: false
cup_detection:
  window_min: 999
""")
            loader = StrategyParamLoader("vcp", config_dir=tmp)
            loader.load()
            # enabled=false → data empty → fallback always used
            assert loader.get("cup_detection.window_min", 20) == 20

    def test_enabled_true_uses_yaml(self):
        """When enabled=true, get() returns YAML value."""
        with tempfile.TemporaryDirectory() as tmp:
            self._make_yaml_config(tmp, "vcp", """
strategy: vcp
version: '2.0'
enabled: true
cup_detection:
  window_min: 25
""")
            loader = StrategyParamLoader("vcp", config_dir=tmp)
            loader.load()
            assert loader.get("cup_detection.window_min", 20) == 25

    def test_yaml_value_matches_code_default(self):
        """Verify YAML values match intended defaults when enabled."""
        with tempfile.TemporaryDirectory() as tmp:
            self._make_yaml_config(tmp, "vcp", """
strategy: vcp
version: '2.0'
enabled: true
cup_detection:
  window_min: 20
  window_max: 120
  drawdown_min: 0.10
""")
            loader = StrategyParamLoader("vcp", config_dir=tmp)
            loader.load()
            # When YAML values match the hardcoded defaults, behavior is identical
            assert loader.get("cup_detection.window_min", 20) == 20
            assert loader.get("cup_detection.window_max", 120) == 120
            assert loader.get("cup_detection.drawdown_min", 0.10) == 0.10

    def test_partial_yaml_missing_keys_fallback(self):
        """Missing keys in YAML → fallback to defaults."""
        with tempfile.TemporaryDirectory() as tmp:
            self._make_yaml_config(tmp, "vcp", """
strategy: vcp
version: '2.0'
enabled: true
cup_detection:
  window_min: 30
""")
            loader = StrategyParamLoader("vcp", config_dir=tmp)
            loader.load()
            # window_min from YAML
            assert loader.get("cup_detection.window_min", 20) == 30
            # window_max NOT in YAML → fallback
            assert loader.get("cup_detection.window_max", 120) == 120


# ═══════════════════════════════════════════════════════════════
# VCP parameter consistency tests
# ═══════════════════════════════════════════════════════════════

class TestVCPParamConsistency:
    """VCP strategy: parameter values preserved through loader."""

    def test_prefilter_params(self):
        """Prefilter thresholds from code are valid fallbacks."""
        loader = StrategyParamLoader("vcp")
        assert loader.get("prefilter.min_close_price", 5.0) == 5.0
        assert loader.get("prefilter.min_avg_volume", 10000) == 10000
        assert loader.get("prefilter.min_data_length", 40) == 40

    def test_cup_detection_params(self):
        """Cup detection window and thresholds preserved."""
        loader = StrategyParamLoader("vcp")
        assert loader.get("cup_detection.window_min", 20) == 20
        assert loader.get("cup_detection.window_max", 120) == 120
        assert loader.get("cup_detection.drawdown_min", 0.10) == 0.10
        assert loader.get("cup_detection.drawdown_max", 0.42) == 0.42
        assert loader.get("cup_detection.bottom_volume_ratio", 0.65) == 0.65
        assert loader.get("cup_detection.round_bottom_tolerance", 1.05) == 1.05

    def test_handle_detection_params(self):
        """Handle detection parameters preserved."""
        loader = StrategyParamLoader("vcp")
        assert loader.get("handle_detection.length_min", 10) == 10
        assert loader.get("handle_detection.length_max", 50) == 50
        assert loader.get("handle_detection.max_height_ratio", 1.02) == 1.02
        assert loader.get("handle_detection.min_local_troughs", 2) == 2
        assert loader.get("handle_detection.volume_ratio", 0.80) == 0.80

    def test_exit_params(self):
        """Exit thresholds preserved."""
        loader = StrategyParamLoader("vcp")
        assert loader.get("exit.hard_stop_loss", -0.08) == -0.08
        assert loader.get("exit.take_profit_1", 0.25) == 0.25
        assert loader.get("exit.take_profit_1_ratio", 0.50) == 0.50
        assert loader.get("exit.trailing_stop_drawdown", -0.15) == -0.15


# ═══════════════════════════════════════════════════════════════
# OneTwo parameter consistency tests
# ═══════════════════════════════════════════════════════════════

class TestOneTwoParamConsistency:
    """OneTwo strategy: parameter values preserved."""

    def test_limit_up_params(self):
        loader = StrategyParamLoader("onetwo")
        assert loader.get("limit_up.threshold_pct", 0.095) == 0.095

    def test_gap_params(self):
        loader = StrategyParamLoader("onetwo")
        assert loader.get("next_day_gap.min_pct", 0.01) == 0.01
        assert loader.get("next_day_gap.max_pct", 0.07) == 0.07

    def test_seal_score_params(self):
        loader = StrategyParamLoader("onetwo")
        assert loader.get("seal_score.one_word_board", 30) == 30
        assert loader.get("seal_score.t_bar", 20) == 20
        assert loader.get("seal_score.solid_body", 10) == 10
        assert loader.get("seal_score.late_session", 5) == 5

    def test_ma_alignment_params(self):
        loader = StrategyParamLoader("onetwo")
        assert loader.get("ma_alignment.bullish_alignment", 10) == 10
        assert loader.get("ma_alignment.ma5_above_ma20", 5) == 5

    def test_exit_params(self):
        loader = StrategyParamLoader("onetwo")
        assert loader.get("exit.stop_loss_ratio", 0.95) == 0.95
        assert loader.get("exit.target_ratio", 1.10) == 1.10


# ═══════════════════════════════════════════════════════════════
# Chokepoint parameter consistency tests
# ═══════════════════════════════════════════════════════════════

class TestChokepointParamConsistency:
    """Chokepoint strategy: parameter values preserved."""

    def test_prefilter_params(self):
        loader = StrategyParamLoader("chokepoint")
        assert loader.get("prefilter.min_data_length", 20) == 20
        assert loader.get("prefilter.min_close_price", 3.0) == 3.0

    def test_scoring_gm_tiers(self):
        loader = StrategyParamLoader("chokepoint")
        assert loader.get("scoring.gross_margin_tier_1", 0.40) == 0.40
        assert loader.get("scoring.gross_margin_score_1", 30) == 30
        assert loader.get("scoring.gross_margin_tier_2", 0.30) == 0.30
        assert loader.get("scoring.gross_margin_score_2", 25) == 25

    def test_scoring_roe_tiers(self):
        loader = StrategyParamLoader("chokepoint")
        assert loader.get("scoring.roe_tier_1", 0.20) == 0.20
        assert loader.get("scoring.roe_score_1", 25) == 25

    def test_scoring_rg_tiers(self):
        loader = StrategyParamLoader("chokepoint")
        assert loader.get("scoring.revenue_growth_tier_1", 0.30) == 0.30
        assert loader.get("scoring.revenue_growth_score_1", 20) == 20

    def test_grade_thresholds(self):
        loader = StrategyParamLoader("chokepoint")
        assert loader.get("ratings.S", 85) == 85
        assert loader.get("ratings.A", 70) == 70
        assert loader.get("ratings.B", 55) == 55
        assert loader.get("ratings.C", 40) == 40

    def test_safety_params(self):
        loader = StrategyParamLoader("chokepoint")
        assert loader.get("safety.tail_pump_threshold", 0.05) == 0.05
        assert loader.get("safety.data_stale_days", 5) == 5
        assert loader.get("safety.stale_rank_relax", 0.05) == 0.05
        assert loader.get("safety.min_score", 55) == 55


# ═══════════════════════════════════════════════════════════════
# Strategy behavior preservation
# ═══════════════════════════════════════════════════════════════

class TestStrategyBehaviorPreserved:
    """VCP scan behavior unchanged with loader (using fallback defaults)."""

    def test_vcp_prefilter_with_loader(self):
        """VCP prefilter rejects penny stocks when loader is disabled."""
        from src.strategies.vcp import VCPStrategy
        from stock_monitor.strategy.base import StrategyConfig

        strategy = VCPStrategy(StrategyConfig(name="vcp", min_score=55))
        # Loader is disabled by default → uses fallback values (original hardcoded)
        df = pd.DataFrame({
            "close_price": [10.0] * 50,
            "volume": [20000] * 50,
        })
        assert strategy._prefilter("000001", df) is True

        # Penny stock rejected (close < 5)
        df_low = pd.DataFrame({
            "close_price": [3.0] * 50,
            "volume": [20000] * 50,
        })
        assert strategy._prefilter("000002", df_low) is False

    def test_onetwo_limit_up_with_loader(self):
        """OneTwo is_limit_up unchanged with loader disabled."""
        from src.strategies.one_two import OneTwoStrategy
        from stock_monitor.strategy.base import StrategyConfig

        strategy = OneTwoStrategy(StrategyConfig(name="one_two", min_score=55))
        bar = pd.Series({"open_price": 10.0, "close_price": 10.96})  # +9.6%
        assert strategy.is_limit_up(bar) == True

        bar_no = pd.Series({"open_price": 10.0, "close_price": 10.5})  # +5%
        assert strategy.is_limit_up(bar_no) == False

    def test_chokepoint_grade_map_with_loader(self):
        """Chokepoint grade_map unchanged with loader disabled."""
        from src.strategies.chokepoint import ChokepointStrategy
        from stock_monitor.strategy.base import StrategyConfig

        strategy = ChokepointStrategy(StrategyConfig(name="chokepoint"))
        assert strategy.grade_map(90) == "S"
        assert strategy.grade_map(75) == "A"
        assert strategy.grade_map(60) == "B"
        assert strategy.grade_map(45) == "C"
        assert strategy.grade_map(30) == "D"
