# -*- coding: utf-8 -*-
"""DualFactorSignalEngine — 竞价+龙虎双因子信号引擎。

Integrates auction scoring + Dragon-Tiger valuation + sentiment boost.
Outputs unified bid-list signals.
Python 3.6 compatible.
"""
from typing import Dict, List, Optional, Tuple

from src.engines.auction_factor_engine import AuctionFactorEngine
from src.engines.lhj_valuation_engine import LHJValuationEngine


class DualFactorSignalEngine:
    """双因子信号生成引擎。

    Auction score (70%) + LHJ score (30%) → composite → sentiment boost.
    """

    def __init__(self):
        self.auction_engine = AuctionFactorEngine()
        self.lhj_engine = LHJValuationEngine()
        self._min_composite = 55.0  # Minimum composite score for signal

    def generate_signals(self, candidates: List[Dict],
                         lhj_date: str = '') -> List[Dict]:
        """Generate buy signals from candidate stocks.

        Args:
            candidates: List from FirstBoardFilter with:
                - code, prev_close, vol_5d_avg, tick_data
            lhj_date: Previous trading day for LHJ data.

        Returns:
            List of signal dicts with: code, auction_score, lhj_score,
            composite, sentiment_boost, final_score, position_pct.
        """
        if not candidates:
            return []

        # Batch auction computation
        codes = [c['code'] for c in candidates]
        prev_closes = {c['code']: c.get('prev_close', 0) for c in candidates}
        vol_avgs = {c['code']: c.get('vol_5d_avg', 0) for c in candidates}

        # Get ticks
        ticks = {}
        for c in candidates:
            ticks[c['code']] = c.get('tick_data', {})

        auction_results = self.auction_engine.batch_compute(
            codes, prev_closes, vol_avgs, ticks
        )

        # LHJ evaluation
        lhj_data = self.lhj_engine._finance_cache  # Use cached data directly

        signals = []
        for c in candidates:
            code = c['code']
            auction = auction_results.get(code, {})
            lhj = self.lhj_engine.evaluate(code, lhj_date, lhj_data)

            # Composite score
            auction_weight = 0.70  # Auction is primary
            lhj_weight = 0.30      # LHJ is secondary

            composite = (
                auction.get('composite_score', 0) * auction_weight +
                lhj.get('score', 0) * lhj_weight
            )

            # Sentiment boost
            sentiment_mult = c.get('sentiment_mult', 1.0)
            final_score = round(composite * sentiment_mult, 1)

            if final_score >= self._min_composite:
                signals.append({
                    'code': code,
                    'auction_score': auction.get('composite_score', 0),
                    'lhj_score': lhj.get('score', 0),
                    'composite': round(composite, 1),
                    'sentiment_boost': round(sentiment_mult, 2),
                    'final_score': final_score,
                    'position_pct': self._calc_position(final_score),
                    'gap_pct': auction.get('gap_pct', 0),
                    'vol_ratio': auction.get('vol_ratio', 0),
                })

        # Sort by final score descending
        signals.sort(key=lambda x: -x['final_score'])
        return signals

    @staticmethod
    def _calc_position(score):
        """Score → position percentage mapping."""
        if score >= 85:
            return 0.15
        elif score >= 75:
            return 0.10
        elif score >= 65:
            return 0.08
        else:
            return 0.05
