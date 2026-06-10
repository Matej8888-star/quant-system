"""CROWS 过拟合检测器 — 样本内外分割 + 滚动窗口 + 参数敏感性"""
import numpy as np
import pandas as pd
from typing import Dict, List, Callable
from dataclasses import dataclass

from .engine import BacktestEngine, Trade
from .performance import PerformanceAnalyzer


@dataclass
class OverfitReport:
    is_overfit: bool
    severity: str           # NONE | MILD | SEVERE
    in_sample_sharpe: float
    out_sample_sharpe: float
    sharpe_ratio: float     # out_sample / in_sample
    rolling_consistency: float
    sensitivity_score: float
    details: str


class OverfitDetector:
    """过拟合检测 — 4维度评估"""

    def __init__(self, train_ratio: float = 0.7, min_trades_out: int = 100,
                 sharpe_threshold: float = 0.5, sensitivity_range: float = 0.20,
                 sensitivity_threshold: float = 0.30):
        self.train_ratio = train_ratio
        self.min_trades_out = min_trades_out
        self.sharpe_threshold = sharpe_threshold
        self.sensitivity_range = sensitivity_range
        self.sensitivity_threshold = sensitivity_threshold

    def check_split(self, strategy_fn: Callable, data: Dict[str, pd.DataFrame],
                    config: dict = None) -> OverfitReport:
        """样本内/样本外7:3分割检测"""
        # Determine split point
        all_times = []
        for df in data.values():
            if "time" in df.columns:
                all_times.extend(df["time"].tolist())
        if not all_times:
            return OverfitReport(False, "NONE", 0, 0, 1, 1, 0, "无数据")
        split_time = sorted(set(all_times))[int(len(set(all_times)) * self.train_ratio)]

        # In-sample
        train_data = {c: df[df["time"] <= split_time] for c, df in data.items()}
        engine_in = BacktestEngine(config=config)
        engine_in.load_data(train_data)
        engine_in.register_strategy(strategy_fn)
        engine_in.run()
        perf_in = PerformanceAnalyzer(engine_in.trades).sharpe_ratio()

        # Out-sample
        test_data = {c: df[df["time"] > split_time] for c, df in data.items()}
        engine_out = BacktestEngine(config=config)
        engine_out.load_data(test_data)
        engine_out.register_strategy(strategy_fn)
        engine_out.run()

        if len(engine_out.trades) < self.min_trades_out:
            return OverfitReport(False, "MILD", perf_in, 0, 0, 1, 0,
                                 f"样本外交易不足({len(engine_out.trades)}<{self.min_trades_out})")

        perf_out = PerformanceAnalyzer(engine_out.trades).sharpe_ratio()
        ratio = perf_out / max(perf_in, 0.01)
        is_overfit = ratio < self.sharpe_threshold
        severity = "SEVERE" if ratio < 0.3 else ("MILD" if is_overfit else "NONE")

        return OverfitReport(
            is_overfit=is_overfit,
            severity=severity,
            in_sample_sharpe=round(perf_in, 3),
            out_sample_sharpe=round(perf_out, 3),
            sharpe_ratio=round(ratio, 3),
            rolling_consistency=1.0,
            sensitivity_score=0.0,
            details=f"样本内SR={perf_in:.3f}, 样本外SR={perf_out:.3f}, 比值={ratio:.3f}"
        )

    def check_rolling(self, data: Dict[str, pd.DataFrame], strategy_fn: Callable,
                      window_years: int = 2, step_months: int = 1,
                      config: dict = None) -> float:
        """滚动窗口回测 — 评估策略表现一致性"""
        all_times = sorted(set(t for df in data.values() for t in df["time"]))
        if len(all_times) < 365 * window_years:
            return 1.0

        sharpe_list = []
        window_days = 365 * window_years
        step_days = 30 * step_months

        start_idx = 0
        while start_idx + window_days < len(all_times):
            end_idx = start_idx + window_days
            window_start = all_times[start_idx]
            window_end = all_times[min(end_idx, len(all_times) - 1)]

            window_data = {
                c: df[(df["time"] >= window_start) & (df["time"] <= window_end)]
                for c, df in data.items()
            }

            engine = BacktestEngine(config=config)
            engine.load_data(window_data)
            engine.register_strategy(strategy_fn)
            engine.run()

            if len(engine.trades) >= 10:
                sr = PerformanceAnalyzer(engine.trades).sharpe_ratio()
                sharpe_list.append(max(0, sr))

            start_idx += step_days

        if len(sharpe_list) < 3:
            return 1.0

        # Consistency = 1 - CV of Sharpe ratios
        mean_sr = np.mean(sharpe_list)
        std_sr = np.std(sharpe_list)
        cv = std_sr / max(mean_sr, 0.01)
        return max(0.0, 1.0 - cv)

    def check_sensitivity(self, strategy_fn: Callable, data: Dict[str, pd.DataFrame],
                          param_name: str, base_value: float,
                          config: dict = None) -> float:
        """参数敏感性分析：±20%扰动"""
        variations = [
            base_value * (1 - self.sensitivity_range),
            base_value,
            base_value * (1 + self.sensitivity_range),
        ]
        sharpe_results = []

        for val in variations:
            # Create modified config
            mod_config = (config or {}).copy()
            mod_config[param_name] = val

            engine = BacktestEngine(config=mod_config)
            engine.load_data(data)
            engine.register_strategy(strategy_fn)
            engine.run()

            if engine.trades:
                sr = PerformanceAnalyzer(engine.trades).sharpe_ratio()
                sharpe_results.append(max(0, sr))

        if len(sharpe_results) < 2:
            return 0.0

        # Sensitivity = max SR variation / mean SR
        mean_sr = np.mean(sharpe_results)
        max_change = max(abs(s - mean_sr) for s in sharpe_results)
        score = max_change / max(mean_sr, 0.01)
        return score

    def comprehensive_check(self, strategy_fn: Callable, data: Dict[str, pd.DataFrame],
                            strategy_name: str = "unnamed", config: dict = None) -> dict:
        """综合过拟合检测"""
        split_result = self.check_split(strategy_fn, data, config)
        rolling_consistency = self.check_rolling(data, strategy_fn, config=config)

        is_overfit = (
            split_result.is_overfit or
            rolling_consistency < 0.5 or
            split_result.sharpe_ratio < self.sharpe_threshold
        )

        return {
            "strategy_name": strategy_name,
            "is_overfit": is_overfit,
            "severity": split_result.severity,
            "in_sample_sharpe": split_result.in_sample_sharpe,
            "out_sample_sharpe": split_result.out_sample_sharpe,
            "sharpe_ratio": split_result.sharpe_ratio,
            "rolling_consistency": round(rolling_consistency, 3),
            "min_trades_out": self.min_trades_out,
            "recommendation": "禁止实盘使用" if is_overfit else ("谨慎使用" if split_result.severity == "MILD" else "可以使用"),
            "details": split_result.details,
        }
