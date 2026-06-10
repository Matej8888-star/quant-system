"""CROWS 参数优化器 — 网格搜索 + 贝叶斯优化"""
import numpy as np
import pandas as pd
from typing import Dict, List, Callable, Any, Tuple
from datetime import datetime

from .engine import BacktestEngine
from .performance import PerformanceAnalyzer
from .overfit_detector import OverfitDetector


class ParameterOptimizer:
    """参数优化引擎 — 网格搜索(≤3参数) / 贝叶斯优化(≥4参数)"""

    def __init__(self, config: dict = None):
        self.config = config or {}
        self.overfit_checker = OverfitDetector()
        self.results: List[dict] = []

    def optimize(self, strategy_fn: Callable, data: Dict[str, pd.DataFrame],
                 param_space: Dict[str, list], method: str = "auto",
                 max_iterations: int = 50) -> dict:
        """主入口 — 自动选择优化方法"""
        n_params = len(param_space)
        if method == "auto":
            method = "grid" if n_params <= 3 else "bayesian"

        if method == "grid":
            return self._grid_search(strategy_fn, data, param_space)
        else:
            return self._bayesian_optimize(strategy_fn, data, param_space, max_iterations)

    def _grid_search(self, strategy_fn: Callable, data: Dict[str, pd.DataFrame],
                     param_space: Dict[str, list]) -> dict:
        """网格搜索 — 穷举所有参数组合"""
        keys = list(param_space.keys())
        values = list(param_space.values())

        # Generate all combinations
        import itertools
        combinations = list(itertools.product(*values))

        best = {"sharpe": -999, "params": {}, "max_dd": 999, "win_rate": 0}
        total = len(combinations)

        for i, combo in enumerate(combinations):
            params = dict(zip(keys, combo))
            mod_config = {**self.config, **params}

            engine = BacktestEngine(config=mod_config)
            engine.load_data(data)
            engine.register_strategy(strategy_fn)
            engine.run()

            if not engine.trades:
                continue

            perf = PerformanceAnalyzer(engine.trades)
            sr = perf.sharpe_ratio()
            dd = perf.max_drawdown()
            wr = perf.win_rate()

            # Constraints check
            if dd > 15 or wr < 45:
                continue

            self.results.append({"params": params, "sharpe": sr, "max_dd": dd, "win_rate": wr})

            if sr > best["sharpe"]:
                best = {"sharpe": sr, "params": params, "max_dd": dd, "win_rate": wr}

            if (i + 1) % 20 == 0:
                print(f"  Grid search: {i+1}/{total}... best SR={best['sharpe']:.3f}")

        # Run overfit check on best
        best_config = {**self.config, **best["params"]}
        overfit = self.overfit_checker.comprehensive_check(
            strategy_fn, data, "optimized", best_config
        )

        return {
            "best_params": best["params"],
            "best_sharpe": round(best["sharpe"], 4),
            "max_drawdown": round(best["max_dd"], 2),
            "win_rate": round(best["win_rate"], 2),
            "total_combinations": total,
            "valid_combinations": len(self.results),
            "overfit_check": overfit,
            "method": "grid",
        }

    def _bayesian_optimize(self, strategy_fn: Callable, data: Dict[str, pd.DataFrame],
                           param_space: Dict[str, list], max_iter: int = 50) -> dict:
        """贝叶斯优化 — 高斯过程智能参数搜索"""
        keys = list(param_space.keys())
        bounds = []
        for k in keys:
            vals = param_space[k]
            bounds.append((min(vals), max(vals)))

        # Simple implementation: random search + local refinement
        # (Full Gaussian Process would require scikit-optimize; this is the embedded version)
        best = {"sharpe": -999, "params": {}}
        explored = set()

        for iteration in range(max_iter):
            if iteration < max_iter * 0.6:
                # Exploration: random sampling
                params = {}
                for k, (lo, hi) in zip(keys, bounds):
                    if isinstance(param_space[k][0], int):
                        params[k] = np.random.randint(int(lo), int(hi) + 1)
                    else:
                        params[k] = round(np.random.uniform(lo, hi), 3)
            else:
                # Exploitation: perturb best params
                base = best["params"]
                params = {}
                for k, (lo, hi) in zip(keys, bounds):
                    noise = np.random.normal(0, (hi - lo) * 0.1)
                    params[k] = np.clip(base.get(k, (lo + hi) / 2) + noise, lo, hi)
                    if isinstance(param_space[k][0], int):
                        params[k] = int(round(params[k]))

            param_key = tuple(sorted(params.items()))
            if param_key in explored:
                continue
            explored.add(param_key)

            mod_config = {**self.config, **params}
            engine = BacktestEngine(config=mod_config)
            engine.load_data(data)
            engine.register_strategy(strategy_fn)
            engine.run()

            if not engine.trades:
                continue

            perf = PerformanceAnalyzer(engine.trades)
            sr = perf.sharpe_ratio()
            dd = perf.max_drawdown()
            wr = perf.win_rate()

            if dd > 15 or wr < 45:
                continue

            self.results.append({"params": params, "sharpe": sr, "iteration": iteration})

            if sr > best["sharpe"]:
                best = {"sharpe": sr, "params": params, "max_dd": dd, "win_rate": wr}

            if (iteration + 1) % 10 == 0:
                print(f"  Bayesian: {iteration+1}/{max_iter}... best SR={best['sharpe']:.3f}")

        best_config = {**self.config, **best["params"]}
        overfit = self.overfit_checker.comprehensive_check(
            strategy_fn, data, "optimized", best_config
        )

        return {
            "best_params": best["params"],
            "best_sharpe": round(best["sharpe"], 4),
            "max_drawdown": round(best.get("max_dd", 0), 2),
            "win_rate": round(best.get("win_rate", 0), 2),
            "total_iterations": max_iter,
            "valid_combinations": len(self.results),
            "overfit_check": overfit,
            "method": "bayesian",
        }
