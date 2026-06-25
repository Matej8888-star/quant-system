"""ExecutingPlansAdapter — batch backtest execution wrapper.

Falls back when `claude --skill executing-plans` is unavailable.
Wraps the existing batch_backtest to provide the standard interface.
"""

import logging
from pathlib import Path

logger = logging.getLogger("evolution.skills.executing-plans")

ROOT = Path(__file__).resolve().parent.parent.parent.parent


class ExecutingPlansAdapter:
    """Execution adapter for batch backtesting.

    Input context: {
        "dna_count": int,
        "stock_count": int,
        "start_date": str,
        "end_date": str,
        "n_workers": int,
    }
    """

    def run(self, context: dict) -> dict:
        dna_count = context.get("dna_count", 30)
        stock_count = context.get("stock_count", 1000)
        start = context.get("start_date", "20250901")
        end = context.get("end_date", "20260618")
        n_workers = context.get("n_workers", 4)

        logger.info(
            "ExecutingPlans: %d DNAs × %d stocks, %s → %s, workers=%d",
            dna_count, stock_count, start, end, n_workers,
        )

        # The actual backtest is run by EvolutionEngine._evaluate_population().
        # This adapter provides the execution plan metadata.
        return {
            "execution_plan": {
                "dna_count": dna_count,
                "stock_count": stock_count,
                "start_date": start,
                "end_date": end,
                "n_workers": n_workers,
                "estimated_batches": dna_count,
                "estimated_time_minutes": dna_count * 20,
            },
            "status": "ready",
        }
