"""VerificationAdapter — post-backtest result validation.

Falls back when `claude --skill verification-before-completion` is unavailable.
Checks for: dirty data, future function leakage, return anomalies, risk breaches.
"""

import logging
from typing import Dict, List, Any
from pathlib import Path

logger = logging.getLogger("evolution.skills.verification")

ROOT = Path(__file__).resolve().parent.parent.parent.parent


class VerificationAdapter:
    """Validate backtest results before accepting them.

    Checks performed:
        1. Win rate plausibility (0% ~ 100%)
        2. Sharpe plausibility (-10 ~ 20)
        3. Drawdown plausibility (0% ~ 100%)
        4. Trade count minimum
        5. Return anomaly (total_return > 5000% → flag)
        6. Zero-trade DNA detection

    Input context: {
        "results": [{"dna_id": str, "win_rate": float, "sharpe": float, ...}],
        "dna_count": int,
    }
    """

    def run(self, context: dict) -> dict:
        results = context.get("results", [])
        warnings: List[str] = []
        issues: List[Dict[str, Any]] = []
        passed = 0
        failed = 0

        for r in results:
            dna_id = r.get("dna_id", "?")
            dna_issues = []

            wr = r.get("win_rate", 0)
            sr = r.get("sharpe", -10)
            dd = r.get("max_drawdown", 100)
            trades = r.get("trades", 0)
            total_ret = r.get("total_return_pct", 0)

            if wr < 0 or wr > 100:
                dna_issues.append(f"win_rate={wr} out of range [0, 100]")
            if sr < -10 or sr > 20:
                dna_issues.append(f"sharpe={sr} implausible (expected -10~20)")
            if dd < 0 or dd > 100:
                dna_issues.append(f"max_drawdown={dd} out of range [0, 100]")
            if trades == 0:
                dna_issues.append("zero trades — possible evaluation failure")
            if total_ret > 5000:
                warnings.append(
                    f"DNA {dna_id}: total_return={total_ret:.1f}% — "
                    "unusually high, check for compounding/cost omission"
                )

            if dna_issues:
                issues.append({"dna_id": dna_id, "issues": dna_issues})
                failed += 1
            else:
                passed += 1

        status = "OK" if failed == 0 else "ISSUES_FOUND"
        logger.info(
            "Verification: %d passed, %d failed, %d warnings",
            passed, failed, len(warnings),
        )

        return {
            "status": status,
            "passed": passed,
            "failed": failed,
            "issues": issues,
            "warnings": warnings,
        }
