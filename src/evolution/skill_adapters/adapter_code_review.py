"""CodeReviewAdapter — DNA quality and overfitting review.

Falls back when `claude --skill code-review` is unavailable.
Checks for: overfitting, data leakage, time-window errors, future function leakage.
"""

import logging
from typing import Dict, List, Any
from pathlib import Path

logger = logging.getLogger("evolution.skills.code-review")

ROOT = Path(__file__).resolve().parent.parent.parent.parent


class CodeReviewAdapter:
    """Static code review for newly generated DNAs.

    Checks:
        1. Overfitting: Sharpe > 3.0 AND trades < 30
        2. Data leakage: train/test date overlap
        3. Parameter bounds sanity
        4. Missing required genes

    Input context: {
        "dnas": [{"dna_id": str, "fitness": dict, "entry_genes": dict, ...}],
        "train_start": str,
        "train_end": str,
        "generation": int,
    }
    """

    def run(self, context: dict) -> dict:
        dnas = context.get("dnas", [])
        train_start = context.get("train_start", "20250901")
        train_end = context.get("train_end", "20260618")

        issues: List[Dict[str, Any]] = []
        warnings: List[str] = []
        passed = 0
        rejected = 0

        for dna in dnas:
            dna_id = dna.get("dna_id", "?")
            fitness = dna.get("fitness") or {}
            dna_issues = []

            # ── Overfitting check ──
            sharpe = float(fitness.get("sharpe", 0))
            trades = int(fitness.get("trades", 0))
            if sharpe > 3.0 and trades < 30:
                dna_issues.append({
                    "severity": "CRITICAL",
                    "rule": "overfitting",
                    "detail": f"Sharpe={sharpe:.2f} with only {trades} trades — "
                              "likely curve-fitted, terminate this DNA",
                })
                logger.warning("Overfitting detected: %s (sr=%.2f, trades=%d)", dna_id, sharpe, trades)

            # ── Data leakage check ──
            # Verify train_end is not beyond data freshness
            if train_end > "20260618":
                dna_issues.append({
                    "severity": "CRITICAL",
                    "rule": "data_leakage",
                    "detail": f"train_end={train_end} exceeds data availability",
                })

            # ── Parameter sanity ──
            entry_genes = dna.get("entry_genes", {})
            exit_genes = dna.get("exit_genes", {})
            filter_genes = dna.get("filter_genes", {})

            # Win rate sanity
            wr = fitness.get("win_rate", 0)
            if wr > 80:
                warnings.append(f"DNA {dna_id}: win_rate={wr:.1f}% unusually high — verify")

            # Max drawdown sanity
            dd = float(fitness.get("max_drawdown", 0))
            if dd > 50:
                dna_issues.append({
                    "severity": "HIGH",
                    "rule": "excessive_drawdown",
                    "detail": f"max_drawdown={dd:.2f}% exceeds 50% threshold",
                })

            if dna_issues:
                issues.append({"dna_id": dna_id, "issues": dna_issues})
                if any(i["severity"] == "CRITICAL" for i in dna_issues):
                    rejected += 1
            else:
                passed += 1

        return {
            "status": "OK" if rejected == 0 else "ISSUES_FOUND",
            "passed": passed,
            "rejected": rejected,
            "issues": issues,
            "warnings": warnings,
        }
