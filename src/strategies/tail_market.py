"""尾盘选股 — 3-mode end-of-day stock selection.

Mode 1: Volume surge breakout near close
Mode 2: Volume shrink + pullback to MA support
Mode 3: All-day high-level tight consolidation
"""

import pandas as pd
from typing import Dict, List, Optional
import numpy as np

from stock_monitor.strategy.base import BaseStrategy, StrategyConfig, Signal


class TailMarketStrategy(BaseStrategy):
    """尾盘选股：3种尾盘异动模式。

    All modes exit next day at open (T+1 overnight).
    """

    def __init__(self, config: Optional[StrategyConfig] = None):
        super().__init__(config or StrategyConfig(name="tail_market"))

    # ── Lifecycle ──

    def init(self, context: dict) -> None:
        super().init(context)
        self._codes: List[str] = context.get("data_codes", [])

    def on_bar(self, code: str, bar: dict) -> List[Signal]:
        return []

    # ── Mode 1: Volume Surge Breakout ──

    def mode1_volume_spike(self, df: pd.DataFrame) -> Optional[dict]:
        """尾盘放量拉升：volume surge + close near high + moderate gain.

        Conditions:
          - Daily gain 1.5% ~ 7%
          - Volume > 5-day avg × 1.5
          - Close >= high × 0.98 (not fading from peak)
        """
        if len(df) < 5:
            return None

        latest = df.iloc[-1]
        prev = df.iloc[-2]

        pct = (latest['close_price'] - prev['close_price']) / prev['close_price']
        if not (0.015 <= pct <= 0.07):
            return None

        avg_vol = df['volume'].tail(5).mean()
        if latest['volume'] <= avg_vol * 1.5:
            return None

        if latest['close_price'] < latest['high_price'] * 0.98:
            return None

        return {'mode': 1, 'score': 70 + pct * 100,
                'reason': f'M1_volume_spike gain={pct:.1%}'}

    # ── Mode 2: Shrink + MA Bounce ──

    def mode2_ma_bounce(self, df: pd.DataFrame) -> Optional[dict]:
        """尾盘缩量回踩均线：volume shrink + low touches MA + MA5 rising.

        Conditions:
          - Volume < 5-day avg × 0.8
          - Low within ±2% of MA5 or MA10
          - MA5 rising (last 3 values increasing)
        """
        if len(df) < 10:
            return None

        latest = df.iloc[-1]

        avg_vol = df['volume'].tail(5).mean()
        if latest['volume'] >= avg_vol * 0.8:
            return None

        ma5 = df['close_price'].rolling(5).mean()
        ma10 = df['close_price'].rolling(10).mean()

        low = latest['low_price']
        ma5_touch = abs(low - ma5.iloc[-1]) / ma5.iloc[-1] <= 0.02
        ma10_touch = abs(low - ma10.iloc[-1]) / ma10.iloc[-1] <= 0.02
        if not (ma5_touch or ma10_touch):
            return None

        ma5_trend = ma5.iloc[-3:].values
        if not (ma5_trend[2] > ma5_trend[1] > ma5_trend[0]):
            return None

        return {'mode': 2, 'score': 65, 'reason': 'M2_ma_bounce'}

    # ── Mode 3: High-Level Consolidation ──

    def mode3_high_consolidation(self, df: pd.DataFrame) -> Optional[dict]:
        """全天高位横盘：tight range + close in upper zone + volume shrink.

        Conditions:
          - Intraday amplitude < 3%
          - Close in upper 60% of day's range
          - Volume < 5-day avg (quiet consolidation)
        """
        if len(df) < 5:
            return None

        latest = df.iloc[-1]

        high, low = latest['high_price'], latest['low_price']
        amplitude = (high - low) / low
        if amplitude >= 0.03:
            return None

        mid = (high + low) / 2
        if latest['close_price'] < mid + (high - low) * 0.1:
            return None

        avg_vol = df['volume'].tail(5).mean()
        if latest['volume'] >= avg_vol:
            return None

        return {'mode': 3, 'score': 60, 'reason': 'M3_consolidation'}

    # ── Pre-filter ──

    def _prefilter(self, code: str, df: pd.DataFrame) -> bool:
        if len(df) < 10:
            return False
        if df['close_price'].iloc[-1] < 3:
            return False
        return True

    # ── Batch Scan ──

    def scan(self, data: Dict[str, pd.DataFrame]) -> List[Signal]:
        signals: List[Signal] = []
        for code, df in data.items():
            if not self._prefilter(code, df):
                continue

            for detector in [self.mode1_volume_spike,
                             self.mode2_ma_bounce,
                             self.mode3_high_consolidation]:
                result = detector(df)
                if result is None:
                    continue
                sig = Signal(
                    code=code, name="", strategy="tail_market",
                    signal_type=f"M{result['mode']}_ENTRY",
                    score=result['score'],
                    confidence=0.6,
                    entry_price=float(df['close_price'].iloc[-1]),
                    stop_loss=float(df['close_price'].iloc[-1] * 0.97),
                    target=float(df['close_price'].iloc[-1] * 1.03),
                    reason=result['reason'],
                )
                signals.append(sig)
                self._signals.append(sig)
                break  # One signal per stock

        return signals
