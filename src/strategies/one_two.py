"""一进二 · 评分系统 — 1st-to-2nd board strategy.

Phase 1: First-board limit-up detection only.
"""

import pandas as pd
from typing import Dict, List, Optional

from stock_monitor.strategy.base import BaseStrategy, StrategyConfig, Signal
from src.core.strategy_param_loader import StrategyParamLoader


class OneTwoStrategy(BaseStrategy):
    """一进二：识别首板涨停，评估晋级二板潜力。

    Phase 1: is_limit_up() + first-board check.
    """

    def __init__(self, config: Optional[StrategyConfig] = None):
        super().__init__(config or StrategyConfig(name="one_two"))
        self._loader = StrategyParamLoader("onetwo")
        self._loader.load()

    # ── Lifecycle ──

    def init(self, context: dict) -> None:
        super().init(context)
        self._codes: List[str] = context.get("data_codes", [])

    def on_bar(self, code: str, bar: dict) -> List[Signal]:
        return []

    # ── Limit-Up Detection ──

    def is_limit_up(self, bar: pd.Series, prev_close: float = None) -> bool:
        """Check if the current bar is a limit-up day.

        Simplified: daily gain >= 9.5%.
        For ChiNext/STAR boards the threshold is 20%, handled in future phases.

        Args:
            bar: Single kline row with open_price, close_price.
            prev_close: Previous day's close price. If given, uses true
                        daily return (close vs prev_close) instead of intraday
                        return (close vs open).
        """
        if prev_close is not None and prev_close > 0:
            pct = (bar['close_price'] - prev_close) / prev_close
        else:
            if bar['open_price'] <= 0:
                return False
            pct = (bar['close_price'] - bar['open_price']) / bar['open_price']
        return pct >= self._loader.get("limit_up.threshold_pct", 0.095)

    # ── Pre-filter ──

    def _prefilter(self, code: str, df: pd.DataFrame) -> bool:
        if len(df) < self._loader.get("prefilter.min_data_length", 20):
            return False
        if df['close_price'].iloc[-1] < self._loader.get("prefilter.min_close_price", 5):
            return False
        if df['volume'].tail(50).mean() < self._loader.get("prefilter.min_avg_volume", 10_000):
            return False
        return True

    # ── Next-Day Auction ──

    def check_next_day_open(self, df: pd.DataFrame) -> Optional[dict]:
        """Check if next-day open gaps 3-5% above previous close.

        In backtest, the "next-day auction" is simplified to:
        next_open relative to prev_close with a 3-5% premium.

        Args:
            df: DataFrame where df.iloc[-2] is the limit-up day
                and df.iloc[-1] is the next trading day.

        Returns:
            dict with gap_pct and is_valid, or None if gap is out of range.
        """
        if len(df) < 2:
            return None

        prev_close = df.iloc[-2]['close_price']  # Limit-up day close
        next_open = df.iloc[-1]['open_price']     # Next day open

        if prev_close <= 0:
            return None

        gap_pct = (next_open - prev_close) / prev_close

        g_min = self._loader.get("next_day_gap.min_pct", 0.01)
        g_max = self._loader.get("next_day_gap.max_pct", 0.07)
        if g_min <= gap_pct <= g_max:
            return {'gap_pct': gap_pct, 'is_valid': True}
        return None

    # ── Seal Quality ──

    def seal_score(self, bar: pd.Series) -> float:
        """Estimate limit-up seal quality from daily OHLC.

        Simplified: cannot get intraday seal time from daily data.
        Uses pattern recognition as a proxy:
          1. Gap-up LU (open==close==high): 30 pts — strongest
          2. T-bar LU (open==close, low<open): 20 pts — opened, held
          3. Solid body LU (body>=5%): 10 pts — typical
          4. Late-session LU (small body): 5 pts — weakest

        Real seal time + break count requires intraday data (future).
        """
        open_p = bar['open_price']
        close_p = bar['close_price']
        high_p = bar['high_price']
        low_p = bar['low_price']

        # 1. Gap-up / one-word board: opened at ceiling, never opened
        close_diff_pct = abs(close_p - open_p) / max(open_p, 0.01)
        high_diff_pct = abs(high_p - close_p) / max(close_p, 0.01)
        cd_threshold = self._loader.get("seal_score.close_diff_threshold", 0.005)
        if close_diff_pct < cd_threshold and high_diff_pct < cd_threshold:
            return float(self._loader.get("seal_score.one_word_board", 30))

        # 2. T-bar: opened at ceiling, opened intraday but held
        ld_threshold = self._loader.get("seal_score.low_diff_threshold", 0.99)
        if close_diff_pct < cd_threshold and low_p < open_p * ld_threshold:
            return float(self._loader.get("seal_score.t_bar", 20))

        # 3. Solid body: clear surge from open to close
        body_pct = (close_p - open_p) / open_p
        body_th = self._loader.get("seal_score.body_threshold", 0.05)
        if body_pct >= body_th:
            return float(self._loader.get("seal_score.solid_body", 10))

        # 4. Late-session pull: small body, likely tail-end LU
        return float(self._loader.get("seal_score.late_session", 5))

    # ── MA Alignment ──

    def ma_alignment(self, df: pd.DataFrame) -> dict:
        """Check MA5/MA10/MA20 bullish alignment.

        Returns:
            dict with ma5, ma10, ma20, is_bullish, score (0-10).
        """
        close = df['close_price']
        ma5 = close.rolling(5).mean().iloc[-1]
        ma10 = close.rolling(10).mean().iloc[-1]
        ma20 = close.rolling(20).mean().iloc[-1]

        if ma5 > ma10 > ma20:
            return {'ma5': ma5, 'ma10': ma10, 'ma20': ma20,
                    'is_bullish': True, 'score': 10}
        elif ma5 > ma20:
            return {'ma5': ma5, 'ma10': ma10, 'ma20': ma20,
                    'is_bullish': True, 'score': 5}
        return {'ma5': ma5, 'ma10': ma10, 'ma20': ma20,
                'is_bullish': False, 'score': 0}

    # ── Batch Scan ──

    def scan(self, data: Dict[str, pd.DataFrame]) -> List[Signal]:
        signals: List[Signal] = []
        for code, df in data.items():
            if not self._prefilter(code, df):
                continue

            # "Yesterday" = limit-up day (df.iloc[-2])
            # "Today" = next-day auction (df.iloc[-1])
            if len(df) < 3:
                continue

            limit_up_bar = df.iloc[-2]   # The first board
            today_bar = df.iloc[-1]       # Next day

            # Check if yesterday was a limit-up (use prev_close for true daily return)
            if not self.is_limit_up(limit_up_bar, df.iloc[-3]['close_price']):
                continue

            # Check if NOT a limit-up the day before yesterday (must be first board)
            prev_bar = df.iloc[-3]
            if prev_bar['open_price'] > 0:
                prev_pct = (prev_bar['close_price'] - prev_bar['open_price']) / prev_bar['open_price']
                if prev_pct >= 0.095:
                    continue  # Consecutive, not first board

            # Check next-day auction gap (3-5%)
            auction = self.check_next_day_open(df)
            if auction is None:
                continue

            # Check MA alignment
            ma = self.ma_alignment(df)

            # Score
            score = float(self._loader.get("scoring.base_score", 40))
            gq_th = self._loader.get("scoring.gap_quality_threshold", 0.04)
            score += (self._loader.get("scoring.gap_quality_high", 20)
                      if auction['gap_pct'] > gq_th
                      else self._loader.get("scoring.gap_quality_low", 10))
            score += ma['score']  # MA alignment 0-10
            seal_w = self._loader.get("scoring.seal_quality_weight", 0.5)
            score += self.seal_score(limit_up_bar) * seal_w
            # Volume health (simplified: LU vol > 5-day avg)
            lu_vol = limit_up_bar['volume']
            v_start = self._loader.get("scoring.volume_lookback_start", -7)
            v_end = self._loader.get("scoring.volume_lookback_end", -2)
            pre_5_vol = df['volume'].iloc[v_start:v_end].mean()
            v_th = self._loader.get("scoring.volume_threshold", 1.2)
            if lu_vol > pre_5_vol * v_th:
                score += self._loader.get("scoring.volume_bonus", 10)

            sig = Signal(
                code=code, name="", strategy="one_two",
                signal_type="ONE_TWO_ENTRY",
                score=round(score, 1),
                confidence=min(1.0, score / 100),
                entry_price=float(today_bar['open_price']),
                stop_loss=float(limit_up_bar['close_price'] *
                                self._loader.get("exit.stop_loss_multiplier", 0.95)),
                target=float(limit_up_bar['close_price'] *
                             self._loader.get("exit.target_multiplier", 1.10)),
                reason=f"OneTwo score={score:.1f} gap={auction['gap_pct']*100:.1f}% "
                       f"MA_bullish={ma['is_bullish']}",
            )
            signals.append(sig)
            self._signals.append(sig)

        return signals
