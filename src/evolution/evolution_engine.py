"""EvolutionEngine — main SAES evolution loop.

Manages population, selection, mutation, crossover, and termination.
"""

import os
import random
import logging
from pathlib import Path
from typing import List, Dict, Optional, Tuple

import yaml

from .strategy_dna import StrategyDNA
from .gene_library import GeneLibrary, ENTRY_GENES, EXIT_GENES as _v1_exit, FILTER_GENES as _v1_filter
from .gene_library_v2 import GeneLibraryV2, ENTRY_GENES_V2, EXIT_GENES_V2, FILTER_GENES_V2
from .fitness_gate import FitnessGate
from .strategy_registry import StrategyRegistry
from .auto_backtest_batch import batch_backtest
from .generation_report import build_report
from .skill_dispatcher import SkillDispatcher

logger = logging.getLogger("evolution.engine")


class EvolutionEngine:
    """Orchestrates the genetic algorithm for strategy optimization.

    Usage:
        engine = EvolutionEngine("config/evolution.yaml")
        engine.load_population()
        while not engine.check_termination():
            engine.run_generation()
        engine.save_population()
    """

    def __init__(self, config_path: str = None):
        if config_path is None:
            root = Path(__file__).resolve().parent.parent.parent
            config_path = str(root / "config" / "evolution.yaml")
        self.config_path = Path(config_path)
        self.cfg = self._load_config()
        self.gate = FitnessGate()
        self.gene_lib = GeneLibrary()
        self.registry = StrategyRegistry()
        self.population: List[StrategyDNA] = []
        self.generation = 0
        self.best_fitness_history: List[float] = []
        self.elite_count = self.cfg.get("evolution", {}).get("elite_count", 3)
        self._use_v2 = False  # Track which gene library is active for mutation
        self.dispatcher = SkillDispatcher()  # SAES v1.1 skill dispatch

    def _load_config(self) -> dict:
        if not self.config_path.exists():
            return _default_config()
        with open(self.config_path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or _default_config()

    # ── Population Management ──

    def init_population(self, use_v2: bool = None):
        """Initialize the first generation from gene library.

        Args:
            use_v2: If True, use audit-corrected GeneLibraryV2.
                    If None, auto-detect: use v2 if audit report exists.
                    If False, use original GeneLibrary (v1).
        """
        if use_v2 is None:
            audit_path = Path(__file__).resolve().parent.parent.parent / "reports" / "audit_defect_2026h1.json"
            use_v2 = audit_path.exists()

        self._use_v2 = use_v2
        lib = GeneLibraryV2 if use_v2 else GeneLibrary
        entry_genes_ref = ENTRY_GENES_V2 if use_v2 else ENTRY_GENES
        logger.info("Using %s gene library", "V2 (audit-corrected)" if use_v2 else "V1 (original)")

        evo_cfg = self.cfg.get("evolution", {})
        pop_size = evo_cfg.get("population_size", 30)

        population = []

        # Seed: default DNA
        population.append(lib.default_dna())
        population[-1].generation = 0
        population[-1].dna_id = "seed_default"

        # Seed: VCP-like
        vcp_like = lib.default_dna()
        vcp_like.dna_id = "seed_vcp"
        vcp_like.generation = 0
        population.append(vcp_like)

        # Seed: OneTwo-like
        ot_like = lib.default_dna()
        ot_like.dna_id = "seed_onetwo"
        ot_like.generation = 0
        for k in ot_like.entry_genes:
            if "limit_up" in k or "next_day_gap" in k or "seal_score" in k or "scoring" in k:
                bounds = entry_genes_ref.get(k, {})
                ot_like.entry_genes[k] = bounds.get("default", ot_like.entry_genes[k])
        population.append(ot_like)

        # Fill remaining with random
        while len(population) < pop_size:
            dna = lib.random_dna()
            dna.generation = 0
            population.append(dna)

        self.population = population
        self.generation = 0
        logger.info("Initialized population: %d DNAs (v%s)", len(self.population), "2" if use_v2 else "1")

    def load_population(self):
        """Load existing population from disk, or initialize if empty."""
        existing = self.registry.load_all()
        if existing:
            self.population = existing
            self.generation = max(d.generation for d in existing)
            logger.info("Loaded %d DNAs from disk (max gen=%d)", len(existing), self.generation)
        else:
            self.init_population()

    def save_population(self):
        """Save all DNAs in current population to disk."""
        for dna in self.population:
            self._sanitize_fitness(dna)
            self.registry.save(dna)
        logger.info("Saved %d DNAs", len(self.population))

    @staticmethod
    def _sanitize_fitness(dna):
        """Convert numpy scalars in fitness dict to native Python types."""
        if not dna.fitness:
            return
        import numpy as np
        for k, v in list(dna.fitness.items()):
            if hasattr(v, 'item'):
                dna.fitness[k] = float(v) if isinstance(v, np.floating) else int(v)

    # ── Evolution Loop ──

    def run_generation(self) -> Tuple[List[StrategyDNA], "GenerationReport"]:
        """Execute one full generation: evaluate → select → breed → replace.

        Returns:
            (passed_dnas, generation_report)
        """
        from .generation_report import GenerationReport
        evo_cfg = self.cfg.get("evolution", {})
        pop_size = evo_cfg.get("population_size", 30)
        mutation_rate = evo_cfg.get("mutation_rate", 0.20)
        crossover_rate = evo_cfg.get("crossover_rate", 0.50)

        logger.info("=== Generation %d ===", self.generation)

        # Track previous best for progress
        prev_best_rank = self.best_fitness_history[-1] if self.best_fitness_history else 0
        prev_best_wr = max((d.fitness.get("win_rate", 0) for d in self.population if d.fitness), default=0)

        # ── Skill Hook 1: writing-plans ──
        self._dispatch_safe("writing-plans", {
            "generation": self.generation,
            "population_size": len(self.population),
            "qualified_last_gen": sum(1 for d in self.population
                                      if d.fitness and self.gate.check(d.fitness)),
            "best_genes": {**self.population[0].entry_genes,
                           **self.population[0].exit_genes,
                           **self.population[0].filter_genes} if self.population else {},
            "stock_pool_size": self.cfg.get("backtest", {}).get("max_stocks", 1000),
        })

        # ── Skill Hook 2: executing-plans ──
        self._dispatch_safe("executing-plans", {
            "dna_count": sum(1 for d in self.population if d.fitness is None),
            "stock_count": self.cfg.get("backtest", {}).get("max_stocks", 1000),
            "start_date": self.cfg.get("backtest", {}).get("start_date", "20250901"),
            "end_date": self.cfg.get("backtest", {}).get("end_date", "20260618"),
            "n_workers": evo_cfg.get("n_workers", 4),
        })

        # ── Skill Hook: memory (pre-eval) ──
        self._dispatch_safe("memory", {
            "phase": "pre_eval",
            "generation": self.generation,
            "dna_ids": [d.dna_id for d in self.population],
            "market_env": "unknown",
        })

        # Step 1: Evaluate fitness
        results = self._evaluate_population()

        # ── Skill Hook 3: verification-before-completion ──
        verify_result = self._dispatch_safe("verification-before-completion", {
            "results": results,
            "dna_count": len(results),
            "generation": self.generation,
        })

        # ── Skill Hook 4: systematic-debugging (if issues found) ──
        if verify_result and verify_result.get("data", {}).get("failed", 0) > 0:
            errors = []
            for issue in verify_result.get("data", {}).get("issues", []):
                errors.append({
                    "dna_id": issue.get("dna_id", "?"),
                    "error": "; ".join(issue.get("issues", [])),
                    "traceback": "",
                })
            self._dispatch_safe("systematic-debugging", {
                "errors": errors,
                "generation": self.generation,
            })

        # Step 2: Assign fitness to DNAs
        passed = []
        for dna, result in zip(self.population, results):
            dna.fitness = result
            self._sanitize_fitness(dna)
            if self.gate.check(result):
                passed.append(dna)
                logger.info("  PASS: %s", dna)

        # Step 3: Check termination
        if self.check_termination():
            report = build_report(self.population, self.generation, passed,
                                  prev_best_rank, prev_best_wr)
            return passed, report

        # Step 4: Sort by rank score
        for dna in self.population:
            if dna.fitness:
                dna._rank = self.gate.rank_score(dna.fitness)
            else:
                dna._rank = -999
        self.population.sort(key=lambda d: getattr(d, '_rank', -999), reverse=True)

        # Record best
        best_rank = getattr(self.population[0], '_rank', -999)
        self.best_fitness_history.append(best_rank)

        # ── Build generation report (before breeding, using current fitness) ──
        report = build_report(self.population, self.generation, passed,
                              prev_best_rank, prev_best_wr)

        # Step 5: Selection — keep elites + tournament selection for rest
        elites = self.population[:self.elite_count]
        next_gen = [e.clone() for e in elites]

        # Tournament selection to fill remaining
        while len(next_gen) < pop_size:
            parent1 = self._tournament_select(3)
            parent2 = self._tournament_select(3)

            if random.random() < crossover_rate:
                child = parent1.crossover(parent2)
            else:
                child = parent1.clone()

            gene_bounds = GeneLibraryV2.all_genes() if self._use_v2 else GeneLibrary.all_genes()
            child = child.mutate(mutation_rate, gene_bounds)
            child.generation = self.generation + 1
            next_gen.append(child)

        self.population = next_gen[:pop_size]
        self.generation += 1

        # ── Skill Hook 5: code-review (new DNAs) ──
        self._dispatch_safe("code-review", {
            "dnas": [
                {
                    "dna_id": d.dna_id,
                    "fitness": d.fitness,
                    "entry_genes": d.entry_genes,
                    "exit_genes": d.exit_genes,
                    "filter_genes": d.filter_genes,
                }
                for d in self.population
                if d.generation == self.generation  # newly bred this gen
            ],
            "train_start": self.cfg.get("backtest", {}).get("start_date", "20250901"),
            "train_end": self.cfg.get("backtest", {}).get("end_date", "20260618"),
            "generation": self.generation,
        })

        # ── Skill Hook 6: git-worktrees ──
        self._dispatch_safe("git-worktrees", {
            "generation": self.generation - 1,
            "source_dirs": [
                "src/evolution",
                "config/strategies/auto",
                "reports/evolution",
                "config/evolution.yaml",
            ],
        })

        # ── Skill Hook 7: spreadsheets ──
        self._dispatch_safe("spreadsheets", {
            "generation": self.generation - 1,
            "results": [
                {
                    "dna_id": d.dna_id,
                    "win_rate": d.fitness.get("win_rate", 0) if d.fitness else 0,
                    "sharpe": float(d.fitness.get("sharpe", 0)) if d.fitness else 0,
                    "max_drawdown": float(d.fitness.get("max_drawdown", 0)) if d.fitness else 0,
                    "trades": int(d.fitness.get("trades", 0)) if d.fitness else 0,
                    "total_return_pct": float(d.fitness.get("total_return_pct", 0)) if d.fitness else 0,
                    "avg_pnl_pct": float(d.fitness.get("avg_pnl_pct", 0)) if d.fitness else 0,
                    "final_value": float(d.fitness.get("final_value", 0)) if d.fitness else 0,
                }
                for d in self.population if d.fitness
            ],
            "qualified_ids": [p.dna_id for p in passed],
        })

        # ── Skill Hook 8: memory (post-gen) ──
        self._dispatch_safe("memory", {
            "phase": "post_gen",
            "generation": self.generation - 1,
            "qualified_count": len(passed),
            "best_sharpe": max((float(d.fitness.get("sharpe", -99)) for d in self.population if d.fitness), default=-99),
            "best_win_rate": max((d.fitness.get("win_rate", 0) for d in self.population if d.fitness), default=0),
        })

        logger.info("Generation %d complete: %d passed, best rank=%.4f",
                     self.generation - 1, len(passed), best_rank)
        return passed, report

    # ── Skill Dispatch ──

    def _dispatch_safe(self, skill_name: str, context: dict) -> dict:
        """Dispatch a skill hook, never raising an exception.

        All failures are logged and returned — the evolution pipeline MUST continue.
        """
        try:
            return self.dispatcher.dispatch(skill_name, context)
        except Exception as e:
            logger.warning("Skill [%s] dispatch failed: %s", skill_name, e)
            return {"status": "FAILED", "data": None, "warnings": [str(e)]}

    # ── Selection ──

    def _tournament_select(self, k: int = 3) -> StrategyDNA:
        """Tournament selection: pick k random, return best-ranked."""
        candidates = random.sample(self.population, min(k, len(self.population)))
        return max(candidates, key=lambda d: getattr(d, '_rank', -999))

    # ── Evaluation ──

    def _evaluate_population(self) -> List[dict]:
        """Run batch backtest for all DNAs without fitness."""
        evo_cfg = self.cfg.get("evolution", {})
        backtest_cfg = self.cfg.get("backtest", {})
        n_workers = evo_cfg.get("n_workers", 4)

        stock_data = self._load_stock_pool(backtest_cfg)

        # Only evaluate DNAs without fitness (fresh ones)
        to_eval = [d for d in self.population if d.fitness is None]
        if not to_eval:
            return [d.fitness for d in self.population]

        logger.info("Evaluating %d DNAs with %d stocks...", len(to_eval), len(stock_data))
        results = batch_backtest(
            to_eval, stock_data,
            backtest_cfg.get("start_date", "20250901"),
            backtest_cfg.get("end_date", "20260618"),
            n_workers=n_workers,
        )

        # Map results back to DNAs
        result_map = {r["dna_id"]: r for r in results}
        output = []
        for dna in self.population:
            if dna.dna_id in result_map:
                output.append(result_map[dna.dna_id])
            elif dna.fitness:
                output.append(dna.fitness)
            else:
                output.append({"win_rate": 0, "sharpe": -10, "max_drawdown": 100, "trades": 0,
                              "total_return_pct": 0, "final_value": 0, "avg_pnl_pct": 0})
        return output

    def _load_stock_pool(self, backtest_cfg: dict) -> Dict:
        """Load stock pool data with intelligent filtering.

        Hard gates (all must pass):
          - Minimum 100 bars of history
          - Data extends to at least 2026-06-01 (recent coverage)
          - Close price >= 3 CNY (no penny stocks)
          - 50-bar avg volume >= 5,000 手 (liquidity)

        Quality scoring (higher = better):
          - History length percentile (0-1): prefers full history
          - Liquidity percentile (0-1): prefers higher volume
          - Recency: bonus for data up to 2026-06-15+

        Top N by score are selected, up to max_stocks.
        """
        import pandas as pd
        import numpy as np

        data_dir = Path(backtest_cfg.get("data_dir", "data/history/daily"))
        if not data_dir.is_absolute():
            data_dir = Path(__file__).resolve().parent.parent.parent / data_dir

        max_stocks = backtest_cfg.get("max_stocks", 500)
        train_start = backtest_cfg.get("start_date", "20250901")
        train_end = backtest_cfg.get("end_date", "20260618")

        # ── Phase 1: Discover candidate codes ──
        candidates = []
        for fpath in sorted(data_dir.glob("*.parquet")):
            code = fpath.stem
            if len(code) == 6 and code.isdigit() and not code.startswith(('8', '4', '9', '2')):
                candidates.append(code)
        candidates = sorted(set(candidates))
        logger.info("Candidate pool: %d stocks", len(candidates))

        # ── Phase 2: Quality filter + score ──
        scored = []
        for code in candidates:
            fpath = data_dir / f"{code}.parquet"
            try:
                df = pd.read_parquet(fpath)
                rows = len(df)
                if rows < 100:
                    continue

                if 'datetime' in df.columns:
                    dates = pd.to_datetime(df['datetime'])
                elif 'date' in df.columns:
                    dates = pd.to_datetime(df['date'])
                else:
                    continue

                last_date = dates.max()
                if last_date < pd.Timestamp("2026-06-01"):
                    continue  # Stale data

                close = df['close_price']
                if close.min() < 3.0:
                    continue  # Penny stock

                avg_vol = df['volume'].tail(50).mean()
                if avg_vol < 5000:
                    continue  # Illiquid

                # Quality score (0-1 each, weighted)
                history_score = min(rows / 500, 1.0)  # 500+ bars = full score
                liquidity_score = min(np.log10(avg_vol) / 5, 1.0)  # log scale, 100k vol = 1.0
                recency_score = 1.0 if last_date >= pd.Timestamp("2026-06-15") else 0.5
                price_score = min(close.iloc[-1] / 50, 1.0)  # Higher price = more stable

                composite = (
                    history_score * 0.30 +
                    liquidity_score * 0.35 +
                    recency_score * 0.15 +
                    price_score * 0.20
                )

                scored.append((code, composite, rows, avg_vol, last_date))

            except Exception:
                pass

        # ── Phase 3: Select top N by quality score ──
        scored.sort(key=lambda x: x[1], reverse=True)
        selected = scored[:max_stocks]
        selected_codes = [s[0] for s in selected]

        logger.info("Quality-filtered: %d passed, selected top %d", len(scored), len(selected))
        if selected:
            logger.info("  Score range: %.3f ~ %.3f", selected[-1][1], selected[0][1])
            logger.info("  History: %d ~ %d bars", min(s[2] for s in selected), max(s[2] for s in selected))
            logger.info("  Volume: %.0f ~ %.0f 手", min(s[3] for s in selected), max(s[3] for s in selected))
            logger.info("  Latest date: %s ~ %s",
                        min(s[4] for s in selected).strftime("%Y-%m-%d"),
                        max(s[4] for s in selected).strftime("%Y-%m-%d"))

        # Save selection log
        try:
            sel_path = Path(__file__).resolve().parent.parent.parent / "reports" / "stock_pool_selection.csv"
            pd.DataFrame([
                {"code": s[0], "score": round(s[1], 4), "bars": s[2],
                 "avg_vol": int(s[3]), "last_date": str(s[4])[:10]}
                for s in selected
            ]).to_csv(sel_path, index=False)
        except Exception:
            pass

        # ── Phase 4: Load actual data ──
        data = {}
        for c in selected_codes:
            fpath = data_dir / f"{c}.parquet"
            try:
                df = pd.read_parquet(fpath)
                if 'datetime' in df.columns:
                    df['datetime'] = pd.to_datetime(df['datetime'])
                    df = df.set_index('datetime')
                elif 'date' in df.columns:
                    df['date'] = pd.to_datetime(df['date'])
                    df = df.set_index('date')
                for col in ['open_price', 'high_price', 'low_price', 'close_price', 'volume', 'amount']:
                    if col not in df.columns:
                        df[col] = np.nan
                data[c] = df
            except Exception:
                pass
        return data

    # ── Termination ──

    def check_termination(self) -> bool:
        """Check if evolution should stop.

        Conditions:
          1. >= 5 DNAs pass fitness gate
          2. Generation >= 100
          3. No improvement for 10 consecutive generations
        """
        evo_cfg = self.cfg.get("evolution", {})
        target_count = evo_cfg.get("target_count", 5)
        max_generations = evo_cfg.get("max_generations", 100)
        stagnation_limit = evo_cfg.get("stagnation_limit", 10)

        # Count qualifying DNAs
        qualified = sum(1 for d in self.population
                       if d.fitness and self.gate.check(d.fitness))
        if qualified >= target_count:
            logger.info("TERMINATION: %d qualified DNAs (target=%d)", qualified, target_count)
            return True

        if self.generation >= max_generations:
            logger.info("TERMINATION: reached max generations (%d)", max_generations)
            return True

        if len(self.best_fitness_history) >= stagnation_limit:
            recent = self.best_fitness_history[-stagnation_limit:]
            if max(recent) <= max(self.best_fitness_history[:-stagnation_limit] or [-999]):
                logger.info("TERMINATION: %d generations without improvement", stagnation_limit)
                return True

        return False

    # ── Reporting ──

    def get_qualified(self) -> List[StrategyDNA]:
        """Return all DNAs that pass the fitness gate, sorted by rank."""
        qualified = [d for d in self.population
                    if d.fitness and self.gate.check(d.fitness)]
        qualified.sort(key=lambda d: self.gate.rank_score(d.fitness), reverse=True)
        return qualified

    def status(self) -> dict:
        """Return current evolution status."""
        qualified = self.get_qualified()
        return {
            "generation": self.generation,
            "population_size": len(self.population),
            "qualified_count": len(qualified),
            "best_rank": max((self.gate.rank_score(d.fitness)
                            for d in self.population if d.fitness), default=-999),
            "best_fitness_history": self.best_fitness_history[-10:],
            "target_count": self.cfg.get("evolution", {}).get("target_count", 5),
            "max_generations": self.cfg.get("evolution", {}).get("max_generations", 100),
        }


def _default_config() -> dict:
    return {
        "evolution": {
            "enabled": False,
            "population_size": 30,
            "max_generations": 100,
            "target_count": 5,
            "stagnation_limit": 10,
            "mutation_rate": 0.20,
            "crossover_rate": 0.50,
            "elite_count": 3,
            "n_workers": 4,
        },
        "backtest": {
            "start_date": "20250901",
            "end_date": "20260618",
            "data_dir": "data/history/daily",
            "max_stocks": 500,
            "capital": 1_000_000.0,
        },
        "fitness": {
            "win_rate_min": 55.0,
            "sharpe_min": 0.5,
            "max_drawdown_max": 15.0,
            "trades_min": 20,
        },
    }
