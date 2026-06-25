"""SpreadsheetsAdapter — per-generation performance table export.

Falls back when `claude --skill spreadsheets` is unavailable.
Exports generation-level metrics as CSV and Markdown.
"""

import csv
import logging
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Any

logger = logging.getLogger("evolution.skills.spreadsheets")

ROOT = Path(__file__).resolve().parent.parent.parent.parent


class SpreadsheetsAdapter:
    """Export generation performance data as CSV/Markdown tables.

    Input context: {
        "generation": int,
        "results": [{"dna_id": str, "win_rate": float, "sharpe": float, ...}],
        "qualified_ids": [str, ...],
    }
    """

    def run(self, context: dict) -> dict:
        gen = context.get("generation", 0)
        results = context.get("results", [])
        qualified_ids = set(context.get("qualified_ids", []))

        if not results:
            return {"status": "OK", "rows": 0, "message": "No results to export"}

        # Sort by sharpe descending
        sorted_results = sorted(results, key=lambda r: r.get("sharpe", -99), reverse=True)

        # ── CSV export ──
        csv_path = ROOT / "reports" / "evolution" / f"gen_{gen:03d}_results.csv"
        csv_path.parent.mkdir(parents=True, exist_ok=True)

        fieldnames = [
            "rank", "dna_id", "qualified", "win_rate", "sharpe",
            "max_drawdown", "trades", "total_return_pct", "avg_pnl_pct", "final_value",
        ]

        with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            for i, r in enumerate(sorted_results, 1):
                row = {
                    "rank": i,
                    "dna_id": r.get("dna_id", "?"),
                    "qualified": "Y" if r.get("dna_id") in qualified_ids else "N",
                    "win_rate": r.get("win_rate", 0),
                    "sharpe": r.get("sharpe", 0),
                    "max_drawdown": r.get("max_drawdown", 0),
                    "trades": r.get("trades", 0),
                    "total_return_pct": r.get("total_return_pct", 0),
                    "avg_pnl_pct": r.get("avg_pnl_pct", 0),
                    "final_value": r.get("final_value", 0),
                }
                writer.writerow(row)

        # ── Markdown table ──
        md_lines = [
            f"# Gen {gen} — 绩效总表",
            f"\n**时间**: {datetime.now().isoformat()[:19]}",
            f"**达标**: {len(qualified_ids)} / {len(results)}",
            "",
            "| 排名 | DNA | 达标 | 胜率% | 夏普 | 最大回撤% | 交易数 | 总收益% | 均盈% |",
            "|:---:|------|:---:|:---:|:---:|:---:|:---:|:---:|:---:|",
        ]

        for i, r in enumerate(sorted_results, 1):
            q = "✅" if r.get("dna_id") in qualified_ids else "❌"
            md_lines.append(
                f"| {i} | {r.get('dna_id', '?')} | {q} | "
                f"{r.get('win_rate', 0):.1f} | {r.get('sharpe', 0):.2f} | "
                f"{r.get('max_drawdown', 0):.2f} | {r.get('trades', 0)} | "
                f"{r.get('total_return_pct', 0):.2f} | {r.get('avg_pnl_pct', 0):.2f} |"
            )

        md_path = ROOT / "reports" / "evolution" / f"gen_{gen:03d}_summary.md"
        with open(md_path, "w", encoding="utf-8") as f:
            f.write("\n".join(md_lines))

        logger.info("Exported %d rows → %s, %s", len(sorted_results), csv_path, md_path)

        return {
            "status": "OK",
            "rows": len(sorted_results),
            "csv_path": str(csv_path),
            "md_path": str(md_path),
        }
