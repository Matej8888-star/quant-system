"""龙回潮 — limit-up pullback recovery strategy.

Phase 1: Limit-up detection only.
"""

import pandas as pd
from typing import Dict, List, Optional

from stock_monitor.strategy.base import BaseStrategy, StrategyConfig, Signal


class RetreatStrategy(BaseStrategy):
    """龙回潮（援军战法）：涨停→回调→企稳→反弹。

    Phase 1: find_limit_up() — detect recent limit-up days.
    """

    def __init__(self, config: Optional[StrategyConfig] = None):
        super().__init__(config or StrategyConfig(name="retreat"))

    # ── Lifecycle ──

    def init(self, context: dict) -> None:
        super().init(context)
        self._codes: List[str] = context.get("data_codes", [])

    def on_bar(self, code: str, bar: dict) -> List[Signal]:
        return []

    # ── Batch scan ──

    def scan(self, data: Dict[str, pd.DataFrame]) -> List[Signal]:
        signals: List[Signal] = []
        for code, df in data.items():
            if not self._prefilter(code, df):
                continue

            limit_days = self.find_limit_up(df, window=7)
            if not limit_days:
                continue

            latest_limit = limit_days[-1]

            pullback = self.check_pullback(df, latest_limit)
            if pullback is None:
                continue

            support = self.ma_support(df, pullback['pullback_low'])
            if not support['is_supported']:
                continue

            score = self.retreat_score(pullback, support)
            if score >= self.config.min_score:
                sig = Signal(
                    code=code, name="", strategy="retreat",
                    signal_type="RETREAT_ENTRY",
                    score=score,
                    confidence=min(1.0, score / 100),
                    entry_price=float(df['close_price'].iloc[-1]),
                    stop_loss=float(pullback['pullback_low'] * 0.95),
                    target=float(df['close_price'].iloc[-1] * 1.08),
                    reason=f"Retreat score={score} pullback={pullback['pullback_pct']:.1%} "
                           f"vol_shrink={pullback['volume_shrink']} "
                           f"MA5={support['ma5']:.2f}",
                )
                signals.append(sig)
                self._signals.append(sig)
        return signals

    # ── Pre-filter ──

    def _prefilter(self, code: str, df: pd.DataFrame) -> bool:
        if len(df) < 20:
            return False
        if df['close_price'].iloc[-1] < 5:
            return False
        if df['volume'].tail(50).mean() < 10_000:
            return False
        return True

    # ── Limit-Up Detection ──

    def find_limit_up(self, df: pd.DataFrame, window: int = 7) -> List[int]:
        """Identify recent limit-up days.

        A limit-up is defined as daily gain >= 9.5%.
        Only the most recent ``window`` bars are scanned.

        Args:
            df: Daily kline DataFrame with 'close_price' column.
            window: Look-back window in bars (default 4).

        Returns:
            List of integer row indices where limit-up occurred.
        """
        if len(df) < 2:
            return []

        pct_change = df['close_price'].pct_change() * 100
        limit_up_mask = pct_change >= 9.5

        # Only consider the last N bars
        recent_mask = limit_up_mask.tail(window)
        limit_up_indices = recent_mask[recent_mask].index.tolist()

        return limit_up_indices

    # ── Pullback Check ──

    def check_pullback(self, df: pd.DataFrame, limit_up_idx: int) -> Optional[dict]:
        """Verify the pullback after a limit-up meets retreat conditions.

        Conditions:
          1. Pullback -1% to -8% from limit-up high
          2. Volume shrinks to < 60% of limit-up day volume
          3. Current price has rebounded >= 1% from the pullback low

        Args:
            df: Daily kline DataFrame.
            limit_up_idx: Row index (from find_limit_up) of the limit-up day.

        Returns:
            dict with pullback_low, pullback_pct, volume_shrink, rebound_pct,
            is_valid — or None if conditions not met.
        """
        post_limit = df.loc[limit_up_idx:]
        if len(post_limit) < 2:
            return None

        limit_high = post_limit.iloc[0]['high_price']

        # Step 1: Find pullback low (exclude the limit-up day itself)
        pullback_df = post_limit.iloc[1:]
        pullback_low = pullback_df['low_price'].min()
        pullback_low_idx = pullback_df['low_price'].idxmin()

        # Step 2: Pullback must be -1% to -8% from limit-up high
        pullback_pct = (pullback_low - limit_high) / limit_high
        if not (-0.08 <= pullback_pct <= -0.01):
            return None

        # Step 3: Volume must shrink (< 60% of 5-day avg before limit-up)
        pullback_slice = post_limit.iloc[1:].loc[:pullback_low_idx]
        pullback_vol = pullback_slice['volume'].mean() if len(pullback_slice) > 0 else 0
        pre_limit_vol = df.loc[:limit_up_idx].tail(6)['volume'].iloc[:-1].mean()
        volume_shrink = pullback_vol < pre_limit_vol * 0.6

        # Step 4: Current price must have rebounded >= 1% from the low
        current_close = df['close_price'].iloc[-1]
        rebound_pct = (current_close - pullback_low) / pullback_low
        if rebound_pct < 0.01:
            return None

        return {
            'pullback_low': pullback_low,
            'pullback_pct': pullback_pct,
            'volume_shrink': volume_shrink,
            'rebound_pct': rebound_pct,
            'is_valid': True,
        }

    # ── MA Support Confirmation ──

    def ma_support(self, df: pd.DataFrame, pullback_low: float,
                   window: int = 5) -> dict:
        """Check whether the pullback low finds MA5/MA10 support.

        Conditions:
          1. MA5 > MA10 (bullish alignment)
          2. pullback_low within ±3% of MA5 or MA10

        Args:
            df: Daily kline DataFrame.
            pullback_low: Price level of the pullback trough.
            window: Rolling window for MA5 (unused, kept for interface).

        Returns:
            dict with ma5, ma10, ma5_support, ma10_support, is_supported.
        """
        ma5 = df['close_price'].rolling(window=5).mean()
        ma10 = df['close_price'].rolling(window=10).mean()

        latest_ma5 = ma5.iloc[-1]
        latest_ma10 = ma10.iloc[-1]

        # Must be bullish: MA5 > MA10
        if latest_ma5 <= latest_ma10:
            return {'ma5': latest_ma5, 'ma10': latest_ma10,
                    'ma5_support': False, 'ma10_support': False,
                    'is_supported': False}

        # Pullback low within ±3% of MA5 or MA10
        ma5_support = (latest_ma5 * 0.97) <= pullback_low <= (latest_ma5 * 1.03)
        ma10_support = (latest_ma10 * 0.97) <= pullback_low <= (latest_ma10 * 1.03)

        return {
            'ma5': latest_ma5, 'ma10': latest_ma10,
            'ma5_support': ma5_support, 'ma10_support': ma10_support,
            'is_supported': ma5_support or ma10_support,
        }

    # ── Scoring ──

    def retreat_score(self, pullback: dict, support: dict) -> float:
        """Score the retreat setup on a 0-100 scale.

        Dimensions:
          1. Pullback depth (40 pts): 1-3% = 40, 3-5% = 30, 5-8% = 20
          2. Volume shrink (20 pts): True = 20, False = 10
          3. Rebound strength (20 pts): >=3% = 20, 1-3% = 10
          4. MA support (20 pts): both = 20, one = 15

        Returns:
            float 0-100.
        """
        score = 0.0

        # 1. Pullback depth (40 pts) — shallower = stronger
        pb_pct = abs(pullback['pullback_pct'])
        if 0.01 <= pb_pct <= 0.03:
            score += 40
        elif 0.03 < pb_pct <= 0.05:
            score += 30
        elif 0.05 < pb_pct <= 0.08:
            score += 20

        # 2. Volume shrink (20 pts)
        if pullback['volume_shrink']:
            score += 20
        else:
            score += 10

        # 3. Rebound strength (20 pts)
        rb_pct = pullback['rebound_pct']
        if rb_pct >= 0.03:
            score += 20
        elif rb_pct >= 0.01:
            score += 10

        # 4. MA support (20 pts)
        if support['ma5_support'] and support['ma10_support']:
            score += 20
        elif support['ma5_support'] or support['ma10_support']:
            score += 15

        return round(score, 1)

    # ── Exit Strategy ──

    def retreat_exit(self, code: str, position: dict,
                     current_bar: pd.Series) -> Optional[Signal]:
        """Three-tier retreat exit: hard stop → partial TP → full TP.

        Rules:
          1. Hard stop -5%: close <= cost × 0.95 → liquidate all
          2. First TP +5%: close >= cost × 1.05 and haven't sold 50% → sell 50%
          3. Full TP +12%: close >= cost × 1.12 → liquidate remaining

        Args:
            code: 6-digit stock code.
            position: dict with cost_price, shares, peak_price, sold_50pct.
            current_bar: latest kline Series with close_price.

        Returns:
            Signal with action="SELL" or None.
        """
        cost = position['cost_price']
        shares = position['shares']
        sold_50pct = position.get('sold_50pct', False)
        close = current_bar['close_price']

        # Update peak price
        if close > position.get('peak_price', cost):
            position['peak_price'] = close

        # Rule 1: Hard stop -5%
        if close <= cost * 0.95:
            return Signal(
                code=code, strategy="Retreat", signal_type="RETREAT_EXIT",
                action="SELL", volume=shares,
                reason=f"HardStop: cost={cost:.2f} close={close:.2f} "
                       f"loss={(1-close/cost)*100:.1f}%",
                meta={'exit_rule': 'hard_stop'},
            )

        # Rule 2: First TP +5% (sell 50%)
        if not sold_50pct and close >= cost * 1.05:
            sell_vol = shares // 2
            if sell_vol > 0:
                position['sold_50pct'] = True
                return Signal(
                    code=code, strategy="Retreat", signal_type="RETREAT_EXIT",
                    action="SELL", volume=sell_vol,
                    reason=f"TP1: cost={cost:.2f} close={close:.2f} "
                           f"gain={(close/cost-1)*100:.1f}% sell 50%",
                    meta={'exit_rule': 'tp1_5pct'},
                )

        # Rule 3: Full TP +12% (liquidate remaining)
        if close >= cost * 1.12:
            return Signal(
                code=code, strategy="Retreat", signal_type="RETREAT_EXIT",
                action="SELL", volume=shares,
                reason=f"TP2: cost={cost:.2f} close={close:.2f} "
                       f"gain={(close/cost-1)*100:.1f}% liquidate",
                meta={'exit_rule': 'tp2_12pct'},
            )

        return None
