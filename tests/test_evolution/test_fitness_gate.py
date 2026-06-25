"""Tests for FitnessGate — quality gate logic."""
import pytest
from src.evolution.fitness_gate import FitnessGate


class TestFitnessGateCheck:
    def setup_method(self):
        self.gate = FitnessGate()

    def test_all_pass(self):
        result = {"win_rate": 60.0, "sharpe": 0.8, "max_drawdown": 10.0, "trades": 30}
        assert self.gate.check(result) is True

    def test_win_rate_at_boundary_55_passes(self):
        result = {"win_rate": 55.0, "sharpe": 0.8, "max_drawdown": 10.0, "trades": 30}
        assert self.gate.check(result) is True

    def test_win_rate_below_55_fails(self):
        """54.9% must FAIL."""
        result = {"win_rate": 54.9, "sharpe": 0.8, "max_drawdown": 10.0, "trades": 30}
        assert self.gate.check(result) is False

    def test_sharpe_at_boundary_passes(self):
        result = {"win_rate": 60.0, "sharpe": 0.5, "max_drawdown": 10.0, "trades": 30}
        assert self.gate.check(result) is True

    def test_sharpe_below_boundary_fails(self):
        result = {"win_rate": 60.0, "sharpe": 0.49, "max_drawdown": 10.0, "trades": 30}
        assert self.gate.check(result) is False

    def test_max_drawdown_at_boundary_fails(self):
        """max_drawdown >= 15.0 must FAIL (strict less-than)."""
        result = {"win_rate": 60.0, "sharpe": 0.8, "max_drawdown": 15.0, "trades": 30}
        assert self.gate.check(result) is False

    def test_max_drawdown_below_boundary_passes(self):
        result = {"win_rate": 60.0, "sharpe": 0.8, "max_drawdown": 14.99, "trades": 30}
        assert self.gate.check(result) is True

    def test_trades_at_boundary_passes(self):
        result = {"win_rate": 60.0, "sharpe": 0.8, "max_drawdown": 10.0, "trades": 20}
        assert self.gate.check(result) is True

    def test_trades_below_boundary_fails(self):
        result = {"win_rate": 60.0, "sharpe": 0.8, "max_drawdown": 10.0, "trades": 19}
        assert self.gate.check(result) is False

    def test_missing_metric_fails(self):
        result = {"win_rate": 60.0, "sharpe": 0.8, "max_drawdown": 10.0}
        assert self.gate.check(result) is False

    def test_all_fail(self):
        result = {"win_rate": 30.0, "sharpe": -1.0, "max_drawdown": 40.0, "trades": 5}
        assert self.gate.check(result) is False


class TestFitnessGateDetails:
    def test_check_with_details(self):
        gate = FitnessGate()
        result = {"win_rate": 60.0, "sharpe": 0.3, "max_drawdown": 20.0, "trades": 10}
        details = gate.check_with_details(result)

        assert details["win_rate"] is True   # 60 >= 55
        assert details["sharpe"] is False    # 0.3 < 0.5
        assert details["max_drawdown"] is False  # 20 >= 15
        assert details["trades"] is False    # 10 < 20
        assert details["overall"] is False

    def test_all_details_pass(self):
        gate = FitnessGate()
        result = {"win_rate": 65.0, "sharpe": 1.0, "max_drawdown": 8.0, "trades": 50}
        details = gate.check_with_details(result)
        assert details["overall"] is True


class TestFitnessGateRank:
    def test_higher_sharpe_scores_higher(self):
        gate = FitnessGate()
        good = {"win_rate": 60, "sharpe": 2.0, "max_drawdown": 10, "trades": 30}
        bad = {"win_rate": 60, "sharpe": 0.5, "max_drawdown": 10, "trades": 30}
        assert gate.rank_score(good) > gate.rank_score(bad)

    def test_lower_drawdown_scores_higher(self):
        gate = FitnessGate()
        good = {"win_rate": 60, "sharpe": 1.0, "max_drawdown": 5, "trades": 30}
        bad = {"win_rate": 60, "sharpe": 1.0, "max_drawdown": 30, "trades": 30}
        assert gate.rank_score(good) > gate.rank_score(bad)

    def test_rank_score_is_numeric(self):
        gate = FitnessGate()
        result = {"win_rate": 60, "sharpe": 0.8, "max_drawdown": 10, "trades": 30}
        score = gate.rank_score(result)
        assert isinstance(score, float)


class TestCustomThresholds:
    def test_custom_thresholds(self):
        gate = FitnessGate(thresholds={
            "win_rate": 70.0, "sharpe": 1.0, "max_drawdown": 5.0, "trades": 50,
        })
        result = {"win_rate": 65.0, "sharpe": 1.2, "max_drawdown": 3.0, "trades": 60}
        # 65 < 70 → fails
        assert gate.check(result) is False

    def test_requirements_str(self):
        gate = FitnessGate()
        reqs = gate.requirements_str
        assert "win_rate" in reqs
        assert "sharpe" in reqs
        assert "max_drawdown" in reqs
        assert "trades" in reqs
