"""WritingPlansAdapter — Gen N execution plan generator.

Falls back when `claude --skill writing-plans` is unavailable.
Generates a default execution plan from audit results and gene library v2.
"""

import json
import logging
from pathlib import Path
from datetime import datetime

logger = logging.getLogger("evolution.skills.writing-plans")

ROOT = Path(__file__).resolve().parent.parent.parent.parent


class WritingPlansAdapter:
    """Generate a generation-level execution plan from current population state.

    Input context: {
        "generation": int,
        "population_size": int,
        "qualified_last_gen": int,
        "best_genes": dict,
        "stock_pool_size": int,
    }
    """

    def run(self, context: dict) -> dict:
        gen = context.get("generation", 0)
        pop_size = context.get("population_size", 30)
        stock_pool = context.get("stock_pool_size", 1000)

        plan_md = self._build_plan(gen, pop_size, stock_pool, context)
        plan_path = ROOT / "reports" / "evolution" / f"plan_gen_{gen:03d}.md"
        plan_path.parent.mkdir(parents=True, exist_ok=True)
        with open(plan_path, "w", encoding="utf-8") as f:
            f.write(plan_md)

        logger.info("Generated execution plan → %s", plan_path)
        return {
            "plan_markdown": plan_md,
            "plan_path": str(plan_path),
            "timestamp": datetime.now().isoformat(),
        }

    def _build_plan(self, gen: int, pop_size: int, stock_pool: int,
                    context: dict) -> str:
        best_genes = context.get("best_genes", {})
        qualified = context.get("qualified_last_gen", 0)

        lines = [
            f"# SAES Generation {gen} — Execution Plan",
            f"\n**Generated**: {datetime.now().isoformat()[:19]}",
            f"**Population**: {pop_size} DNA",
            f"**Stock Pool**: {stock_pool} stocks",
            f"**Last Gen Qualified**: {qualified}",
            "",
            "## Parameter Sweep Ranges",
            "",
            "| Gene | Range | Step |",
            "|------|-------|------|",
        ]

        for gene, value in list(best_genes.items())[:15]:
            if isinstance(value, (int, float)):
                lo = max(value * 0.7, 1)
                hi = value * 1.3
                step = round((hi - lo) / 5, 4)
                lines.append(f"| {gene} | [{lo:.3f}, {hi:.3f}] | {step} |")

        lines.extend([
            "",
            "## Position Sizing Gradient",
            "",
            "- Entry: 10% capital per signal (hard cap)",
            "- Add: no pyramiding (single entry per stock)",
            "- Max concurrent positions: 10",
            "",
            "## Stop-Loss / Take-Profit Steps",
            "",
            "- Hard stop: dynamic from exit.hard_stop_multiplier gene",
            "- Take-profit 1: sell 50% at exit.take_profit_1_multiplier",
            "- Trailing stop: activate after tp1, trail at exit.trailing_stop_multiplier",
            "- Time stop: exit.max_hold_days",
            "",
            "## Rollback / Recovery Rules",
            "",
            "- Drawdown > 15%: halt new positions, close all",
            "- Single stock loss > 8%: hard stop override",
            "- Consecutive losses >= 5: pause 5 trading days",
            "",
            "## Execution Order (by priority)",
            "",
            "1. Load stock pool → quality filter → select top N",
            "2. Evaluate all DNAs without fitness",
            "3. Apply fitness gate → rank → select parents",
            "4. Crossover + mutate → new population",
            "5. Generate report → save DNAs → snapshot",
        ])

        return "\n".join(lines)
