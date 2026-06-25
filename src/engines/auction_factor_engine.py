# -*- coding: utf-8 -*-
"""AuctionFactorEngine — 集合竞价因子引擎。

Computes auction quality factors from QMT real-time tick data.
Degrades gracefully when L2 data unavailable:
  - cancel_ratio ← price stability proxy
Python 3.6 compatible.
"""
from typing import Dict, List, Optional, Tuple


class AuctionFactorEngine:
    """竞价因子计算引擎。

    Factors:
      1. gap_pct: 高开幅度 (open vs prev_close)
      2. vol_ratio: 竞价量比 (auction_vol / 5-day avg vol)
      3. cancel_ratio: 撤单率 (L2) / 价格稳定性 (no L2 fallback)
      4. price_stability: 竞价价格波动率
      5. auction_strength: 竞价强度综合评分
    """

    def __init__(self):
        self._prev_close_cache = {}  # {code: float}
        self._vol_history = {}       # {code: [vol1, vol2, ...]}

    def compute(self, code: str, tick_data: Dict,
                prev_close: float = 0.0,
                vol_5d_avg: float = 0.0) -> Dict:
        """Compute auction factors for a single stock.

        Args:
            code: 6-digit stock code.
            tick_data: QMT tick dict from xtdata.get_full_tick().
            prev_close: Previous day close price.
            vol_5d_avg: 5-day average volume.

        Returns:
            Dict with gap_pct, vol_ratio, cancel_ratio (proxy),
            price_stability, auction_strength, composite_score.
        """
        last_price = tick_data.get('lastPrice', 0)
        open_price = tick_data.get('open', last_price)
        high = tick_data.get('high', last_price)
        low = tick_data.get('low', last_price)
        volume = tick_data.get('volume', 0)

        # 1. Gap percentage
        gap_pct = 0.0
        if prev_close > 0 and open_price > 0:
            gap_pct = (open_price - prev_close) / prev_close

        # 2. Volume ratio
        vol_ratio = 0.0
        if vol_5d_avg > 0:
            vol_ratio = volume / vol_5d_avg

        # 3. Cancel ratio proxy (no L2 data)
        # Use price stability as fallback: smaller range = higher stability
        price_range = high - low
        price_stability = 1.0 - min(price_range / max(last_price, 0.01), 1.0)
        cancel_ratio_proxy = price_stability  # Higher stability = lower cancel risk

        # 4. Auction strength composite (0-100) with strict veto gates
        veto = False
        score = 0.0

        # Factor 1: Gap quality (max 20)
        gap_score, gap_veto = self._score_auction_gain(gap_pct)
        score += gap_score
        veto = veto or gap_veto

        # Factor 2: Amount ratio (max 20) (using volume*price as proxy)
        amt_score, amt_veto = self._score_auction_amount_ratio(vol_ratio)
        score += amt_score
        veto = veto or amt_veto

        # Factor 3: Volume ratio (max 15)
        vol_score, vol_veto = self._score_auction_volume_ratio(vol_ratio)
        score += vol_score
        veto = veto or vol_veto

        # Factor 4: Price stability / cancel proxy (max 10)
        if price_stability > 0.95:
            score += 10
        elif price_stability > 0.90:
            score += 5

        # Veto override: any factor veto → total=0
        if veto:
            score = 0.0

        return {
            'gap_pct': round(gap_pct, 4),
            'vol_ratio': round(vol_ratio, 2),
            'cancel_ratio_proxy': round(cancel_ratio_proxy, 3),
            'price_stability': round(price_stability, 3),
            'composite_score': round(min(score, 100.0), 1),
            'veto': veto,
            'has_l2': False,
        }

    # ── Sub-scoring (strict veto) ──

    @staticmethod
    def _score_auction_gain(gap_pct):
        """Score gap: 3-6%=20, 2-3%=15, 6-7%=12. <2% or >7% = veto."""
        gap_pct_abs = abs(gap_pct) * 100 if gap_pct else 0
        if 3.0 <= gap_pct_abs <= 6.0:
            return 20, False
        elif 2.0 <= gap_pct_abs < 3.0:
            return 15, False
        elif 6.0 < gap_pct_abs <= 7.0:
            return 12, False
        else:
            return 0, True  # veto

    @staticmethod
    def _score_auction_amount_ratio(vol_ratio):
        """Score amount ratio (volume proxy): >=15%=20, >=10%=15, >=5%=8. <5% = veto."""
        pct = vol_ratio * 5  # Convert vol_ratio to approximate percentage
        if pct >= 15:
            return 20, False
        elif pct >= 10:
            return 15, False
        elif pct >= 5:
            return 8, False
        else:
            return 0, True

    @staticmethod
    def _score_auction_volume_ratio(vol_ratio):
        """Score volume ratio: 4-7=15, 2.5-4 or 7-9=10. <2.5 or >9 = veto."""
        if 4 <= vol_ratio <= 7:
            return 15, False
        elif (2.5 <= vol_ratio < 4) or (7 < vol_ratio <= 9):
            return 10, False
        else:
            return 0, True

    def batch_compute(self, codes: List[str],
                      prev_closes: Dict[str, float],
                      vol_avgs: Dict[str, float],
                      ticks: Dict) -> Dict[str, Dict]:
        """Compute auction factors for multiple stocks.

        Args:
            codes: List of stock codes.
            prev_closes: {code: prev_close}.
            vol_avgs: {code: 5d_avg_vol}.
            ticks: Full tick data from QMT.

        Returns:
            {code: factor_dict}
        """
        results = {}
        for code in codes:
            qmt_code = code + ('.SH' if code.startswith(('6','5','9')) else '.SZ')
            tick = ticks.get(qmt_code, {})
            if not tick:
                tick = ticks.get(code, {})
            results[code] = self.compute(
                code, tick,
                prev_close=prev_closes.get(code, 0.0),
                vol_5d_avg=vol_avgs.get(code, 0.0),
            )
        return results
