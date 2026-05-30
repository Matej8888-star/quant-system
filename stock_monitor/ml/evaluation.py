"""Backtest evaluation and visualization data preparation."""
import numpy as np
import pandas as pd


def compute_ic(predictions: pd.DataFrame, labels: pd.DataFrame) -> dict:
    """Compute Information Coefficient metrics."""
    if predictions.empty or labels.empty:
        return {"ic": 0, "icir": 0, "rank_ic": 0}
    merged = predictions.merge(labels, on=["datetime", "instrument"], how="inner")
    if merged.empty:
        return {"ic": 0, "icir": 0, "rank_ic": 0}
    ic = merged["score"].corr(merged.iloc[:, -1])
    rank_ic = merged["score"].corr(merged.iloc[:, -1], method="spearman")
    return {
        "ic": round(ic, 4),
        "icir": round(ic / max(merged["score"].std(), 1e-8), 4),
        "rank_ic": round(rank_ic, 4),
    }


def prepare_visualization_data(backtest_result: dict) -> dict:
    """Convert backtest result to visualization-friendly format for UI layer."""
    trades = backtest_result.get("trades", [])
    equity = backtest_result.get("equity_curve")
    metrics = backtest_result.get("metrics", {})
    equity_json = []
    if equity is not None and not equity.empty:
        equity_json = equity.to_dict(orient="records")
    monthly = {}
    for t in trades:
        month = str(t.get("entry_date", ""))[:7]
        if month:
            monthly[month] = monthly.get(month, 0) + t.get("pnl_pct", 0)
    return {
        "equity_curve": equity_json,
        "monthly_returns": [{"month": k, "return": round(v, 2)} for k, v in sorted(monthly.items())],
        "metrics": {k: v for k, v in metrics.items() if k != "by_strategy"},
        "by_strategy": metrics.get("by_strategy", {}),
    }
