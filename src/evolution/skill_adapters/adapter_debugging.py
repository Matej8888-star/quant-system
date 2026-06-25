"""DebuggingAdapter — error diagnosis and fix suggestions.

Falls back when `claude --skill systematic-debugging` is unavailable.
Analyzes error logs and suggests fixes / patches.
"""

import logging
from typing import Dict, List, Any
from pathlib import Path

logger = logging.getLogger("evolution.skills.debugging")

ROOT = Path(__file__).resolve().parent.parent.parent.parent


class DebuggingAdapter:
    """Analyze errors and propose fixes for failing DNAs.

    Input context: {
        "errors": [{"dna_id": str, "error": str, "traceback": str}],
        "generation": int,
    }
    """

    # Known error patterns → suggested fixes
    _KNOWN_FIXES = {
        "AttributeError": "Missing attribute — check gene library API compatibility",
        "KeyError": "Missing key in gene dict — verify gene names match library v2",
        "ValueError": "Invalid parameter value — check gene bounds",
        "TypeError": "Type mismatch — verify parameter types",
        "FileNotFoundError": "Missing data file — run data-sync",
        "MemoryError": "Out of memory — reduce stock pool or n_workers",
        "timeout": "Backtest timeout — reduce stock pool or date range",
        "ZeroDivisionError": "Division by zero — check for empty data",
        "ImportError": "Missing dependency — install required package",
        "OverfittingWarning": "Sharpe > 3.0 with < 30 trades — likely overfit, terminate this DNA",
    }

    def run(self, context: dict) -> dict:
        errors = context.get("errors", [])
        generation = context.get("generation", 0)

        if not errors:
            return {"status": "OK", "fixes": [], "summary": "No errors to debug"}

        fixes: List[Dict[str, Any]] = []

        for err in errors:
            dna_id = err.get("dna_id", "?")
            error_msg = err.get("error", "")
            traceback = err.get("traceback", "")

            fix = {
                "dna_id": dna_id,
                "error": error_msg,
                "action": "skip_dna",
                "suggestion": "Unknown error — skip this DNA and log defect",
            }

            for pattern, suggestion in self._KNOWN_FIXES.items():
                if pattern.lower() in error_msg.lower() or pattern.lower() in traceback.lower():
                    fix["suggestion"] = suggestion
                    if "Overfitting" in pattern:
                        fix["action"] = "terminate_dna"
                    else:
                        fix["action"] = "retry_with_fix"
                    break

            fixes.append(fix)
            logger.warning("Debug [%s]: %s → %s", dna_id, error_msg[:80], fix["action"])

        return {
            "status": "ISSUES_FOUND",
            "fixes": fixes,
            "summary": f"{len(fixes)} errors analyzed for generation {generation}",
        }
