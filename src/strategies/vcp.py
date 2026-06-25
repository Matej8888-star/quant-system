"""VCP (Volatility Contraction Pattern) — Mark Minervini 供需理论.

Phase 1: Pre-filter only. Cup/handle/score to be added in subsequent phases.
"""

from typing import Dict, List, Optional
import pandas as pd

from stock_monitor.strategy.base import BaseStrategy, StrategyConfig, Signal
from src.data_layer.api import DataAPI
from src.core.strategy_param_loader import StrategyParamLoader


class VCPStrategy(BaseStrategy):
    """VCP 波动收缩形态识别战法。

    Usage:
        api = DataAPI()
        cfg = StrategyConfig(name="vcp", chokepoint_score=1.0)
        strategy = VCPStrategy(cfg)
        strategy.init({"data_codes": codes, "start_date": "20230101", "end_date": "20241231"})
    """

    def __init__(self, config: Optional[StrategyConfig] = None):
        super().__init__(config or StrategyConfig(name="vcp"))
        self._loader = StrategyParamLoader("vcp")
        self._loader.load()

    # ── Lifecycle ──

    def init(self, context: dict) -> None:
        super().init(context)
        self._codes: List[str] = context.get("data_codes", [])
        self._start: str = context.get("start_date", "")
        self._end: str = context.get("end_date", "")

    # ── Per-bar (event-driven backtest) ──

    def on_bar(self, code: str, bar: dict) -> List[Signal]:
        return []  # TODO: VCP per-bar signal logic

    # ── Batch scan (screener) ──

    def scan(self, data: Dict[str, pd.DataFrame]) -> List[Signal]:
        """Batch scan all stocks for VCP pattern.

        Phase 1: pre-filter only. Subsequent phases will add cup/handle/score.
        """
        signals: List[Signal] = []
        for code, df in data.items():
            if not self._prefilter(code, df):
                continue
            cup = self.find_cup(df)
            if cup is None:
                continue
            handle = self.find_handle(df, cup)
            if handle is None:
                continue
            score = self.vcp_score(cup, handle, df.iloc[-1])
            if score >= self.config.min_score:
                sig = Signal(
                    code=code, name="", strategy="vcp",
                    signal_type="VCP_BREAKOUT",
                    score=score,
                    confidence=min(1.0, score / 100),
                    entry_price=float(df['close_price'].iloc[-1]),
                    reason=f"VCP score={score} decline={cup['decline_pct']*100:.1f}% "
                           f"handle_contracts={len(handle['contractions'])}",
                    meta={
                        'cup_top': cup['cup_top'],
                        'cup_bottom': cup['cup_bottom'],
                        'decline_pct': cup['decline_pct'],
                        'contractions': len(handle['contractions']),
                    },
                )
                signals.append(sig)
                self._signals.append(sig)
        return signals

    # ── Filters ──

    def _prefilter(self, code: str, df: pd.DataFrame) -> bool:
        """Pre-filter: eliminate obviously unsuitable stocks.

        Rules:
            1. Latest close < 10 CNY → reject (penny stock filter)
            2. 50-day avg volume < 1M shares → reject (liquidity filter)
            3. Less than 40 bars → reject (insufficient history)
        """
        # 1. Minimum price (2026-06-12: 10→5 CNY, release low-price VCP signals)
        latest_close = df['close_price'].iloc[-1]
        if latest_close < self._loader.get("prefilter.min_close_price", 5):
            return False

        # 2. Minimum liquidity (volume is in 手 = 100 shares)
        if len(df) < 50:
            return False
        avg_volume = df['volume'].tail(50).mean()
        if avg_volume < self._loader.get("prefilter.min_avg_volume", 10_000):
            return False

        # 3. Minimum data length (40 bars = cup 30 + handle 10)
        if len(df) < self._loader.get("prefilter.min_data_length", 40):
            return False

        return True

    # ── Cup Detection ──

    def find_cup(self, df: pd.DataFrame) -> Optional[dict]:
        """Identify a cup pattern in recent price history.

        A valid cup has:
          - A clear peak (cup lip) and trough (cup bottom)
          - Decline of 20-45% from peak to trough
          - Rounded (U-shaped) bottom, not V-shaped
          - Volume contraction near the bottom

        Args:
            df: Pre-filtered DataFrame with DatetimeIndex, at least 40 bars.

        Returns:
            dict with keys cup_top, cup_bottom, decline_pct, is_round_bottom,
            volume_shrink, cup_top_idx, cup_bottom_idx — or None if no valid cup.
        """
        # Window: last N~M bars
        w_max = self._loader.get("cup_detection.window_max", 120)
        w_min = self._loader.get("cup_detection.window_min", 20)
        window = min(w_max, len(df))
        if window < w_min:
            return None
        recent = df.tail(window).reset_index(drop=True)

        # Step 1: Find cup peak (highest point in the window)
        cup_top_idx = recent['high_price'].idxmax()
        cup_top = recent.loc[cup_top_idx, 'high_price']

        # Step 2: Cup peak must not be too close to the right edge
        if cup_top_idx >= len(recent) - self._loader.get("cup_detection.cup_top_not_in_last_n", 3):
            return None

        # Step 3: Find cup bottom (lowest point after the peak)
        post_cup = recent.iloc[cup_top_idx:]
        cup_bottom_idx = post_cup['low_price'].idxmin()
        cup_bottom = recent.loc[cup_bottom_idx, 'low_price']

        # Step 4: Decline must be within drawdown range
        decline_pct = (cup_bottom - cup_top) / cup_top
        dd_max = -self._loader.get("cup_detection.drawdown_min", 0.10)
        dd_min = -self._loader.get("cup_detection.drawdown_max", 0.42)
        if not (dd_min <= decline_pct <= dd_max):
            return None

        # Step 5: Strict rounded bottom — exclude W-shape and V-shape
        # 5a. Round bottom: at least 3 bars near trough within tolerance
        bottom_area = recent.iloc[
            max(0, cup_bottom_idx - 1):min(len(recent), cup_bottom_idx + 2)
        ]
        tolerance = self._loader.get("cup_detection.round_bottom_tolerance", 1.05)
        low_threshold = cup_bottom * tolerance
        is_round_bottom = all(bottom_area['low_price'] <= low_threshold)

        # 5b. Strict W-shape exclusion: bottom zone ±N bars
        zone_bars = self._loader.get("cup_detection.bottom_zone_bars", 10)
        bottom_window = recent.iloc[
            max(0, cup_bottom_idx - zone_bars):min(len(recent), cup_bottom_idx + zone_bars)
        ]
        w_reject = self._loader.get("cup_detection.w_type_reject_ratio", 1.30)
        if any(bottom_window['high_price'] > cup_bottom * w_reject):
            return None

        # 5c. Relaxed V-shape detection
        bottom_lows = bottom_window['low_price']
        v_reject = self._loader.get("cup_detection.v_type_reject_std_ratio", 0.10)
        if bottom_lows.std() > cup_bottom * v_reject:
            return None  # Too much variation = not a valid cup bottom

        # Step 6: Volume contraction
        cup_vol = recent.iloc[cup_top_idx:cup_bottom_idx]['volume'].mean()
        bottom_vol = bottom_window['volume'].mean()
        bv_ratio = self._loader.get("cup_detection.bottom_volume_ratio", 0.65)
        volume_shrink = bottom_vol < cup_vol * bv_ratio

        return {
            'cup_top': cup_top,
            'cup_bottom': cup_bottom,
            'decline_pct': decline_pct,
            'is_round_bottom': is_round_bottom,
            'volume_shrink': volume_shrink,
            'cup_top_idx': cup_top_idx,
            'cup_bottom_idx': cup_bottom_idx,
        }

    # ── Handle Detection ──

    def find_handle(self, df: pd.DataFrame, cup: dict) -> Optional[dict]:
        """Identify a handle pattern after the cup.

        A valid handle has:
          - 10~50 bars after the cup bottom
          - Its high stays below 102% of the cup peak
          - At least 2 pullback troughs (contractions)
          - Contraction depth decreases (supply exhaustion)
          - Volume shrinks from early to late handle

        Args:
            df: Pre-filtered DataFrame with DatetimeIndex.
            cup: dict from find_cup().

        Returns:
            dict or None if no valid handle.
        """
        cup_top_idx = cup['cup_top_idx']
        cup_bottom_idx = cup['cup_bottom_idx']
        cup_top = cup['cup_top']

        # Step 1: Handle limited to last N bars after cup bottom
        hl_max = self._loader.get("handle_detection.length_max", 50)
        handle = df.iloc[cup_bottom_idx + 1:]
        if len(handle) > hl_max:
            handle = handle.tail(hl_max)
        handle = handle.reset_index(drop=True)

        # Step 2: Handle length must be within range
        hl_min = self._loader.get("handle_detection.length_min", 10)
        if len(handle) < hl_min:
            return None

        # Step 3: Handle high must not exceed cup peak
        hhr = self._loader.get("handle_detection.max_height_ratio", 1.02)
        handle_high = handle['high_price'].max()
        if handle_high > cup_top * hhr:
            return None

        # Step 4: Find local troughs (contractions), need at least N
        min_troughs = self._loader.get("handle_detection.min_local_troughs", 2)
        contractions = []
        for i in range(1, len(handle) - 1):
            if (handle['low_price'].iloc[i] < handle['low_price'].iloc[i - 1] and
                    handle['low_price'].iloc[i] < handle['low_price'].iloc[i + 1]):
                prev_high = handle['high_price'].iloc[:i + 1].max()
                depth = (handle['low_price'].iloc[i] - prev_high) / prev_high
                contractions.append({
                    'low': handle['low_price'].iloc[i],
                    'depth': depth,
                })

        if len(contractions) < min_troughs:
            return None

        # Step 4b: Contractions must be in the bottom 1/3 of handle price range
        handle_range = handle_high - handle['low_price'].min()
        trough_ratio = self._loader.get("handle_detection.trough_position_ratio", 0.333)
        bottom_third = handle['low_price'].min() + handle_range * trough_ratio
        valid_contractions = [c for c in contractions if c['low'] <= bottom_third]
        if len(valid_contractions) < min_troughs:
            return None  # Not enough contractions in the bottom 1/3

        # Step 5: Contraction depth must decrease (each shallower than last)
        is_declining = all(
            contractions[i]['depth'] > contractions[i - 1]['depth']
            for i in range(1, len(contractions))
        )

        # Step 6: Volume shrink
        early_vol = handle.head(5)['volume'].mean()
        late_vol = handle.tail(5)['volume'].mean()
        hv_ratio = self._loader.get("handle_detection.volume_ratio", 0.80)
        volume_shrink = late_vol < early_vol * hv_ratio

        return {
            'handle_bars': len(handle),
            'handle_high': handle_high,
            'handle_low': handle['low_price'].min(),
            'avg_volume': handle['volume'].mean(),
            'contractions': contractions,
            'is_declining': is_declining,
            'volume_shrink': volume_shrink,
        }

    # ── Scoring ──

    def vcp_score(self, cup: dict, handle: dict,
                  current_bar: dict = None) -> float:
        """Score the VCP setup on a 0-100 scale.

        Dimensions:
          1. Cup quality (50 pts): decline, round bottom, volume shrink, smoothness
          2. Handle quality (30 pts): contraction count, depth decay, volume shrink
          3. Breakout confirmation (20 pts): price near cup top + volume surge

        Args:
            cup: dict from find_cup().
            handle: dict from find_handle().
            current_bar: dict with keys close_price, volume (latest bar).
                         If None, breakout score is skipped.

        Returns:
            float 0-100.
        """
        score = 0.0

        # ===== Cup Quality (50 pts) =====

        # 1. Decline magnitude (20 pts): optimal 20-35%
        decline = abs(cup['decline_pct'])
        if 0.20 <= decline <= 0.35:
            score += 10 + (decline - 0.20) / 0.15 * 10   # linear 10-20
        elif 0.35 < decline <= 0.45:
            score += 20 - (decline - 0.35) / 0.10 * 5     # linear 20-15
        else:
            score += 5  # out of range, bare minimum

        # 2. Round bottom (10 pts)
        if cup['is_round_bottom']:
            score += 10

        # 3. Cup volume shrink (10 pts)
        if cup['volume_shrink']:
            score += 10

        # 4. Cup bottom smoothness (10 pts): proxied by round bottom
        #    U-shaped = smoother; already captured above
        score += 5  # baseline for surviving find_cup()

        # ===== Handle Quality (30 pts) =====
        contractions = handle['contractions']
        n = len(contractions)

        # 5. Contraction count (10 pts)
        if n >= 4:
            score += 10
        elif n == 3:
            score += 8
        elif n == 2:
            score += 5

        # 6. Depth decay — partial credit (10 pts)
        if n >= 2:
            declining = sum(
                1 for i in range(1, n)
                if contractions[i]['depth'] > contractions[i - 1]['depth']
            )
            score += (declining / (n - 1)) * 10

        # 7. Handle volume shrink (10 pts)
        if handle['volume_shrink']:
            score += 10

        # ===== Breakout Confirmation (20 pts, gradual) =====
        if current_bar is not None:
            # 8. Price near cup top (10 pts) — gradual proximity
            current_close = current_bar.get('close_price', 0)
            price_ratio = current_close / max(cup['cup_top'], 1)
            if price_ratio > 0.98:
                score += 10
            elif price_ratio > 0.95:
                score += 7
            elif price_ratio > 0.92:
                score += 4
            elif price_ratio > 0.90:
                score += 2

            # 9. Volume surge (2026-06-12: relaxed tiers for wider signal coverage)
            current_vol = current_bar.get('volume', 0)
            handle_vol = handle.get('avg_volume', 0)
            if handle_vol > 0:
                vol_ratio = current_vol / handle_vol
                if vol_ratio > 1.3:
                    score += 10
                elif vol_ratio > 1.1:
                    score += 7
                elif vol_ratio > 0.9:
                    score += 4
                elif vol_ratio > 0.8:
                    score += 2

        return round(score, 1)

    # ── Exit Strategy ──

    def vcp_exit(self, code: str, position: dict,
                 current_bar: pd.Series) -> Optional[Signal]:
        """Three-tier VCP exit: hard stop → partial TP → trailing stop.

        Rules:
          1. Hard stop -8%: close <= cost × 0.92 → liquidate all
          2. First TP +25%: close >= cost × 1.25 and haven't sold 50% → sell 50%
          3. Trailing stop -15%: after 50% sold, close <= peak × 0.85 → liquidate

        Args:
            code: 6-digit stock code.
            position: dict with cost_price, shares, peak_price, sold_50pct.
            current_bar: latest kline Series with close_price.

        Returns:
            Signal with action="SELL" or None.
        """
        cost = position['cost_price']
        shares = position['shares']
        peak = position.get('peak_price', cost)
        sold_50pct = position.get('sold_50pct', False)
        close = current_bar['close_price']

        # Update peak price
        if close > peak:
            position['peak_price'] = close

        # Rule 1: Hard stop
        if close <= cost * self._loader.get("exit.hard_stop_multiplier", 0.92):
            return Signal(
                code=code, strategy="VCP", signal_type="VCP_EXIT",
                action="SELL", volume=shares,
                reason=f"HardStop: cost={cost:.2f} close={close:.2f} "
                       f"return={(close/cost-1)*100:.1f}%",
                meta={'exit_rule': 'hard_stop'},
            )

        # Rule 2: First take-profit (sell N%)
        tp1_mult = self._loader.get("exit.take_profit_1_multiplier", 1.25)
        if not sold_50pct and close >= cost * tp1_mult:
            sell_vol = shares // 2
            if sell_vol > 0:
                position['sold_50pct'] = True
                return Signal(
                    code=code, strategy="VCP", signal_type="VCP_EXIT",
                    action="SELL", volume=sell_vol,
                    reason=f"TP1: cost={cost:.2f} close={close:.2f} "
                           f"return={(close/cost-1)*100:.1f}% sell 50%",
                    meta={'exit_rule': 'tp1_25pct'},
                )

        # Rule 3: Trailing stop from peak (remaining shares)
        ts_mult = self._loader.get("exit.trailing_stop_multiplier", 0.85)
        if sold_50pct and close <= peak * ts_mult:
            position['peak_price'] = 0  # Reset
            position['sold_50pct'] = False
            return Signal(
                code=code, strategy="VCP", signal_type="VCP_EXIT",
                action="SELL", volume=shares,
                reason=f"TrailingStop: peak={peak:.2f} close={close:.2f} "
                       f"drop={(1-close/peak)*100:.1f}% liquidate",
                meta={'exit_rule': 'trailing_15pct'},
            )

        return None
