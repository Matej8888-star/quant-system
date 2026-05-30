"""Backtest wrapper with Top-K daily-rebalance strategy for A-stocks."""
import pickle
import warnings
from datetime import datetime
from pathlib import Path

import pandas as pd

from quant.config import RESULTS_DIR, init_qlib


def run_backtest(
    pred_dfs: list[pd.DataFrame],
    top_k: int = 30,
    n_drop: int = 5,
    benchmark_code: str = "000300.SH",
    cost: float = 0.0003,
    name: str = "strategy",
):
    """Run backtest with TopkDropoutStrategy on daily predictions.

    Args:
        pred_dfs: list of prediction DataFrames from walk-forward training.
        top_k: number of stocks to hold.
        n_drop: minimum number of stocks to keep from previous day.
        benchmark_code: Qlib-format benchmark (CSI 300).
        cost: per-trade commission rate (0.03% default for A-shares).

    Returns:
        dict with portfolio_metrics, indicators, analysis
    """
    init_qlib()
    from qlib.contrib.strategy import TopkDropoutStrategy
    from qlib.backtest import backtest, executor
    from qlib.contrib.evaluate import risk_analysis

    pred_all = pd.concat(pred_dfs, ignore_index=True)

    strategy = TopkDropoutStrategy(
        topk=top_k,
        n_drop=n_drop,
        signal=pred_all,
    )

    freq = "day"
    account_config = {
        "benchmark": f"SH{benchmark_code.split('.')[0]}",
        "freq": freq,
    }
    executor_config = {
        "class": "SimulatorExecutor",
        "module_path": "qlib.backtest.executor",
        "kwargs": {
            "time_per_step": freq,
            "generate_portfolio_metrics": True,
        },
    }
    backtest_config = {
        "start_time": str(pred_all["datetime"].min()) if "datetime" in pred_all.columns else None,
        "end_time": str(pred_all["datetime"].max()) if "datetime" in pred_all.columns else None,
        "account": account_config,
        "strategy": {
            "class": "TopkDropoutStrategy",
            "module_path": "qlib.contrib.strategy",
            "kwargs": {
                "topk": top_k,
                "n_drop": n_drop,
                "signal": pred_all,
            },
        },
        "executor": executor_config,
    }

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            portfolio_metric_dict, indicator_dict = backtest.backtest_daily(
                start_time=backtest_config["start_time"],
                end_time=backtest_config["end_time"],
                strategy=strategy,
                executor=executor_config,
                benchmark=benchmark_code,
                account=account_config,
                cost=cost,
            )
        except Exception as e:
            print(f"Backtest failed: {e}")
            return None

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    result_dir = RESULTS_DIR / f"backtest_{timestamp}"
    result_dir.mkdir(parents=True, exist_ok=True)

    with open(result_dir / "portfolio_metric.pkl", "wb") as f:
        pickle.dump(portfolio_metric_dict, f)
    with open(result_dir / "indicator.pkl", "wb") as f:
        pickle.dump(indicator_dict, f)

    analysis = {}
    if portfolio_metric_dict and "portfolio" in portfolio_metric_dict:
        analysis["excess_return"] = risk_analysis(portfolio_metric_dict["portfolio"])

    print(f"Backtest results saved to {result_dir}")
    if analysis.get("excess_return") is not None:
        print(analysis["excess_return"])

    return {
        "portfolio_metrics": portfolio_metric_dict,
        "indicators": indicator_dict,
        "analysis": analysis,
        "result_dir": str(result_dir),
    }
