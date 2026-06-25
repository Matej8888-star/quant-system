"""Signal Aggregator — combine signals from all strategies, apply Chokepoint
enhancement, and resolve conflicts when a single stock triggers multiple strategies.
"""

from pathlib import Path
import pandas as pd
from typing import Dict, List
import yaml

from stock_monitor.strategy.base import Signal
from src.strategies.registry import StrategyRegistry
from src.strategies.chokepoint import ChokepointStrategy


class SignalAggregator:
    """Unified signal pipeline: scan → enhance → resolve → report.

    Usage:
        agg = SignalAggregator()
        signals = agg.scan_all(data)
        print(agg.generate_report(signals))
    """

    def __init__(self):
        StrategyRegistry.auto_register()
        self.config = self._load_config()
        self.chokepoint = ChokepointStrategy()
        self._strategy_cache = {}  # Reuse strategy instances across scan_all calls

        # Priority: lower number = higher priority (short-term > long-term)
        self.priority = {
            'one_two': 1,       # T+1 overnight, fastest
            'retreat': 2,       # Short-term
            'tail_market': 3,   # T+1 overnight
            'vcp': 4,           # Medium/long-term
        }

    # ── Config ──

    def _load_config(self) -> dict:
        config_path = Path("config/strategy_weights.yaml")
        with open(config_path, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f)

    # ── Scan All ──

    def scan_all(self, data: Dict[str, pd.DataFrame]) -> List[Signal]:
        """Run all enabled strategies, enhance with Chokepoint, resolve conflicts.

        Args:
            data: {code: DataFrame} from DataAPI.

        Returns:
            Sorted list of Signals (highest score first).
        """
        all_signals: List[Signal] = []

        # Step 1: Run each enabled strategy
        for name in StrategyRegistry.list_all():
            cfg = self.config['strategies'].get(name, {})
            if not cfg.get('enabled', False):
                continue

            cls = StrategyRegistry.get(name)
            if cls is None:
                continue

            # Reuse cached instance to avoid reloading data (e.g. Chokepoint financials)
            if name not in self._strategy_cache:
                self._strategy_cache[name] = cls()
            strategy = self._strategy_cache[name]
            signals = strategy.scan(data)

            # Filter by min_score
            min_score = cfg.get('min_score', 60)
            signals = [s for s in signals if s.score >= min_score]

            all_signals.extend(signals)

        if not all_signals:
            return []

        # Step 2: Fetch Chokepoint ratings
        choke_ratings: Dict[str, float] = {}
        cp_cfg = self.config['strategies'].get('chokepoint', {})
        if cp_cfg.get('enabled', False):
            for code in data:
                try:
                    cp_sigs = self.chokepoint.scan({code: data[code]})
                    if cp_sigs:
                        choke_ratings[code] = cp_sigs[0].score
                except Exception:
                    pass

        # Step 3: Apply Chokepoint enhancement multiplier
        enhanced: List[Signal] = []
        enhancement = self.config.get('chokepoint_enhancement', {})
        if enhancement.get('enabled', False) and choke_ratings:
            multipliers = enhancement.get('multiplier', {})
            for signal in all_signals:
                if signal.code in choke_ratings:
                    grade = self._score_to_grade(choke_ratings[signal.code])
                    mult = multipliers.get(grade, 1.0)
                    signal.score = round(signal.score * mult, 1)
                enhanced.append(signal)
        else:
            enhanced = all_signals

        # Step 4: Resolve conflicts (same stock, multiple strategies)
        return self._resolve_conflicts(enhanced)

    # ── Helpers ──

    def _score_to_grade(self, score: float) -> str:
        if score >= 85: return 'S'
        if score >= 70: return 'A'
        if score >= 55: return 'B'
        if score >= 40: return 'C'
        return 'D'

    def _resolve_conflicts(self, signals: List[Signal]) -> List[Signal]:
        """Resolve multi-signal conflicts per stock.

        Rules:
          1. One stock → one signal (highest priority strategy)
          2. Priority: one_two > retreat > tail_market > vcp
          3. Sort final list by score descending
        """
        by_code: Dict[str, list[Signal]] = {}
        for s in signals:
            by_code.setdefault(s.code, []).append(s)

        final: List[Signal] = []
        for code, sigs in by_code.items():
            if len(sigs) == 1:
                final.append(sigs[0])
            else:
                sigs.sort(key=lambda x: self.priority.get(x.strategy, 99))
                winner = sigs[0]
                losers = [s.strategy for s in sigs[1:]]
                winner.reason += f" [beat: {','.join(losers)}]"
                final.append(winner)

        final.sort(key=lambda x: -x.score)
        return final

    # ── Report ──

    def generate_report(self, signals: List[Signal]) -> str:
        lines = [
            f"## Daily Signal Report",
            f"Total: {len(signals)} signals",
            "",
        ]
        for i, s in enumerate(signals[:20], 1):
            lines.append(
                f"{i}. {s.code} | {s.strategy} | {s.score:.1f} pts "
                f"| {s.action} | {s.reason}"
            )
        return "\n".join(lines)
