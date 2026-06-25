"""Trend Following Strategy — MA alignment + volume confirmation + pullback entry.

Phase 1: Skeleton with core detection functions.
"""
import numpy as np
import pandas as pd
from typing import List, Dict, Optional

from stock_monitor.strategy.base import BaseStrategy, StrategyConfig, Signal


class TrendFollowStrategy(BaseStrategy):
    """趋势跟踪：均线多头 + 放量确认 + 回调入场 + ATR止损。

    Scoring: MA 30pts / Volume 25pts / Pullback 20pts / Sector 15pts / Sentiment 10pts
    """

    def __init__(self, config: Optional[StrategyConfig] = None):
        super().__init__(config or StrategyConfig(name="trend_follow"))
        self._codes: List[str] = []
        self._atr_period = 14
        self._atr_mult = 2.0

    def init(self, context: dict) -> None:
        super().init(context)
        self._codes = context.get("data_codes", [])

    def on_bar(self, code: str, bar: dict) -> List[Signal]:
        return []

    # ── Core Detectors ──

    def trend_identify(self, df: pd.DataFrame) -> bool:
        """MA20 > MA60 > MA120 and all slopes > 0."""
        if len(df) < 120:
            return False
        close = df['close_price']
        ma20 = close.rolling(20).mean()
        ma60 = close.rolling(60).mean()
        ma120 = close.rolling(120).mean()

        # Alignment check
        if not (ma20.iloc[-1] > ma60.iloc[-1] > ma120.iloc[-1]):
            return False

        # Slope check (last 5 bars rising)
        if ma20.iloc[-1] <= ma20.iloc[-5]:
            return False

        return True

    def volume_confirm(self, df: pd.DataFrame) -> bool:
        """Volume > 5-day avg * 1.2 and bullish candle body >= 2%."""
        if len(df) < 10:
            return False
        latest = df.iloc[-1]
        avg_vol = df['volume'].tail(5).mean()
        if latest['volume'] <= avg_vol * 1.2:
            return False

        body_pct = abs(latest['close_price'] - latest['open_price']) / latest['open_price']
        is_bullish = latest['close_price'] > latest['open_price']
        if not is_bullish or body_pct < 0.02:
            return False

        return True

    def pullback_entry(self, df: pd.DataFrame) -> Optional[float]:
        """Check if price pulled back to MA20/MA60 without breaking below."""
        if len(df) < 60:
            return None
        close = df['close_price']
        low = df['low_price'].iloc[-1]
        ma20 = close.rolling(20).mean().iloc[-1]
        ma60 = close.rolling(60).mean().iloc[-1]

        # Pullback low within 2% of MA20
        if abs(low - ma20) / ma20 <= 0.02:
            return close.iloc[-1]  # Entry at current close

        # Or within 2% of MA60
        if abs(low - ma60) / ma60 <= 0.02:
            return close.iloc[-1]

        return None

    def band_stop(self, df: pd.DataFrame, entry_price: float) -> float:
        """ATR(14) * 2 trailing stop."""
        if len(df) < self._atr_period + 1:
            return entry_price * 0.95

        high = df['high_price']
        low = df['low_price']
        close = df['close_price']

        tr = pd.DataFrame({
            'h_l': high - low,
            'h_pc': abs(high - close.shift(1)),
            'l_pc': abs(low - close.shift(1)),
        }).max(axis=1)

        atr = tr.rolling(self._atr_period).mean().iloc[-1]
        return entry_price - atr * self._atr_mult

    # ── Scoring ──

    def trend_score(self, df: pd.DataFrame) -> float:
        """Score: MA 30 + Volume 25 + Pullback 20 + Sector 15 + Sentiment 10 = 100."""
        score = 0.0

        # MA alignment (30 pts)
        if self.trend_identify(df):
            score += 30
        else:
            return 0  # No trend, no trade

        # Volume (25 pts)
        if self.volume_confirm(df):
            score += 25
        else:
            score += 10  # Partial

        # Pullback depth (20 pts) — closer to MA = better
        close = df['close_price']
        ma20 = close.rolling(20).mean().iloc[-1]
        pct_from_ma = abs(close.iloc[-1] - ma20) / ma20
        if pct_from_ma <= 0.02:
            score += 20
        elif pct_from_ma <= 0.05:
            score += 10
        else:
            score += 5

        # Sector strength (15 pts) — placeholder
        score += 10

        # Market sentiment (10 pts) — placeholder
        score += 5

        return round(score, 1)

    # ── Pre-filter ──

    def _prefilter(self, code: str, df: pd.DataFrame) -> bool:
        return len(df) >= 120 and df['close_price'].iloc[-1] >= 5

    # ── Scan ──

    def scan(self, data: Dict[str, pd.DataFrame]) -> List[Signal]:
        signals: List[Signal] = []
        for code, df in data.items():
            if not self._prefilter(code, df):
                continue
            if not self.trend_identify(df):
                continue
            score = self.trend_score(df)
            if score >= self.config.min_score:
                entry = self.pullback_entry(df)
                stop = self.band_stop(df, df['close_price'].iloc[-1]) if entry else 0
                sig = Signal(
                    code=code, name="", strategy="trend_follow",
                    signal_type="TREND_ENTRY", score=score,
                    confidence=min(1.0, score / 100),
                    entry_price=float(df['close_price'].iloc[-1]),
                    stop_loss=float(stop),
                    target=float(df['close_price'].iloc[-1] * 1.10),
                    reason=f"Trend score={score} MA20>MA60>MA120",
                )
                signals.append(sig)
                self._signals.append(sig)
        return signals
