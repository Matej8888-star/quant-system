"""FitnessGate — quality checkpoint for evolved strategies.

HARD gates (all must pass):
  - win_rate >= 55%
  - sharpe >= 0.5
  - max_drawdown < 15%
  - trades >= 20

SOFT metrics (for ranking, not gating):
  - total_return
  - profit_factor
  - avg_pnl_pct
"""

from typing import Dict


REQUIRED_METRICS = ["win_rate", "sharpe", "max_drawdown", "trades"]

GATE_THRESHOLDS = {
    "win_rate": 55.0,       # percent
    "sharpe": 0.5,
    "max_drawdown": 15.0,   # percent (as positive number)
    "trades": 20,
}


class FitnessGate:
    """Quality gate that evolved strategies must pass.

    Usage:
        gate = FitnessGate()
        result = {"win_rate": 58.2, "sharpe": 0.72, "max_drawdown": 11.3, "trades": 45}
        if gate.check(result):
            print("PASS")
    """

    def __init__(self, thresholds: Dict[str, float] = None):
        self.thresholds = thresholds or dict(GATE_THRESHOLDS)

    def check(self, result: Dict[str, float]) -> bool:
        """Check if a backtest result passes all minimum thresholds.

        Args:
            result: dict with keys win_rate, sharpe, max_drawdown, trades.

        Returns:
            True if ALL gates pass.
        """
        for metric, threshold in self.thresholds.items():
            value = result.get(metric)
            if value is None:
                return False

            if metric == "max_drawdown":
                # max_drawdown is stored as a positive percentage (e.g. 14.87 for 14.87%)
                if value >= threshold:
                    return False
            else:
                if value < threshold:
                    return False

        return True

    def check_with_details(self, result: Dict[str, float]) -> Dict[str, bool]:
        """Return per-metric pass/fail details.

        Returns:
            {metric: True/False, "overall": True/False}
        """
        details = {}
        for metric, threshold in self.thresholds.items():
            value = result.get(metric)
            if value is None:
                details[metric] = False
            elif metric == "max_drawdown":
                details[metric] = value < threshold
            else:
                details[metric] = value >= threshold

        details["overall"] = all(details.values())
        return details

    def rank_score(self, result: Dict[str, float]) -> float:
        """Compute a composite fitness score for ranking (higher is better).

        Weighted: sharpe × 40% + win_rate × 30% - max_drawdown × 20% + trades_bonus × 10%

        Returns:
            float score (unbounded, higher = better).
        """
        wr = result.get("win_rate", 0) / 100
        sr = result.get("sharpe", 0)
        dd = result.get("max_drawdown", 50) / 100
        trades = min(result.get("trades", 0) / 50, 1.0)  # cap at 50 trades

        score = (
            sr * 0.40 +
            wr * 0.30 -
            dd * 0.20 +
            trades * 0.10
        )
        return round(score, 4)

    @property
    def requirements_str(self) -> str:
        """Human-readable requirements string."""
        parts = []
        for metric, threshold in self.thresholds.items():
            op = "<" if metric == "max_drawdown" else ">="
            parts.append(f"{metric} {op} {threshold}")
        return ", ".join(parts)
