"""Position Sizer — market-sentiment-aware capital allocation."""
from pathlib import Path
import yaml


class PositionSizer:
    """Dynamic position sizing based on market sentiment.

    Rules:
      - Freezing (LU/LD ratio < 2):  total <= 10%
      - Cautious (ratio 2-5):        total <= 30%
      - Normal   (ratio 5-10):       total <= 60%
      - Hot      (ratio > 10):       total <= 80%

    Single-stock limits from strategy_weights.yaml:
      - VCP: 15%, Retreat: 10%, OneTwo: 10%, TailMarket: 10%
    """

    def __init__(self, config_path: str = "config/strategy_weights.yaml"):
        with open(config_path, 'r', encoding='utf-8') as f:
            self.config = yaml.safe_load(f)

    # ── Sentiment ──

    def calculate_market_sentiment(self, limit_up_count: int,
                                   limit_down_count: int) -> str:
        if limit_down_count == 0:
            ratio = float('inf')
        else:
            ratio = limit_up_count / limit_down_count

        if ratio < 2:       return 'freezing'
        elif ratio < 5:     return 'cautious'
        elif ratio < 10:    return 'normal'
        else:               return 'hot'

    # ── Backward compat: convert legacy tier → unified 4-phase ──
    _LEGACY_TO_PHASE = {
        '极冰': '退潮期', 'deep_freeze': '退潮期',
        '冰点': '退潮期', 'freezing': '退潮期',
        '谨慎': '启动期', 'cautious': '启动期',
        '正常': '发酵期', 'normal': '发酵期',
        '高涨': '高潮期', 'hot': '高潮期',
        '退潮期': '退潮期', '启动期': '启动期',
        '发酵期': '发酵期', '高潮期': '高潮期',
    }

    def _to_phase(self, sentiment):
        """Convert legacy 5-tier or 4-phase string to unified 4-phase."""
        return self._LEGACY_TO_PHASE.get(sentiment, '发酵期')

    def get_total_position_limit(self, sentiment: str) -> float:
        # Unified 4-phase model (2026-06-15)
        phase = self._to_phase(sentiment)
        limits = {'退潮期': 0.10, '启动期': 0.30,
                  '发酵期': 0.60, '高潮期': 0.90}
        return limits.get(phase, 0.30)

    # ── Per-strategy limits ──

    def get_single_stock_limit(self, strategy_name: str) -> float:
        cfg = self.config['strategies'].get(strategy_name, {})
        return cfg.get('position_pct', 0.10)

    # ── Signal level multipliers (hardcoded) ──
    LEVEL_FACTORS = {'S': 1.0, 'A': 0.6, 'B': 0.25, 'C': 0.0}

    # ── Batch allocation ──

    def calculate_positions(self, signals: list, total_capital: float,
                            limit_up: int = 50, limit_down: int = 10,
                            sentiment: str = 'normal') -> dict:
        """Allocate capital across signals.

        Args:
            signals: List of Signal objects, pre-sorted by priority.
            total_capital: Total available capital.
            limit_up/down: Day's limit-up / limit-down counts.
            sentiment: (RESERVED) 五档情绪标签 from sentiment_quant.
                       deep_freeze/freezing/cautious/normal/hot.
                       Currently unused, using limit_up/down ratio instead.

        Returns:
            {code: {'shares': int, 'capital': float, 'strategy': str}}
        """
        sentiment = self.calculate_market_sentiment(limit_up, limit_down)
        total_limit = self.get_total_position_limit(sentiment)
        max_total = total_capital * total_limit

        allocations = {}
        used = 0.0

        # DataAPI instance created once (not per-signal in loop)
        try:
            from src.data_layer.api import DataAPI
            data_api = DataAPI()
        except Exception:
            data_api = None

        for sig in signals:
            single_limit = self.get_single_stock_limit(sig.strategy)
            max_single = total_capital * single_limit
            remaining = max_total - used
            if remaining <= 0:
                break

            allocated = min(max_single, remaining, total_capital * 0.10)
            if allocated <= 0:
                continue

            # Use signal entry_price, fallback to DataAPI, fallback to skip
            # Signal level multiplier (2026-06-15: tiered position sizing)
            sig_level = getattr(sig, 'signal_type', None)
            if sig_level and 'RATING' in str(sig_level):
                continue  # Chokepoint rating — skip allocation
            level = getattr(sig, 'signal_level', None)
            if level is None:
                # Infer from score
                score = getattr(sig, 'score', 50)
                if score >= 85: level = 'S'
                elif score >= 70: level = 'A'
                elif score >= 55: level = 'B'
                else: level = 'C'
            if level == 'C':
                continue  # C-level: no trade
            level_factor = self.LEVEL_FACTORS.get(level, 0.6)

            # Sentiment phase factor
            try:
                from src.modules.sentiment_quant import SentimentCycleEngine
                sentiment_factor = SentimentCycleEngine.get_position_factor(
                    self._to_phase(sentiment))
            except Exception:
                sentiment_factor = 1.0

            # Tiered position sizing
            base_pct = self.get_single_stock_limit(sig.strategy)
            final_pct = base_pct * sentiment_factor * level_factor
            final_pct = min(final_pct, 0.30)  # Hard cap 30%

            allocated = total_capital * final_pct

            # Log
            print('[PositionSizer] {} {} × {}({:.2f}) × {}({:.2f}) = {:.1f}% ({:,.0f})'.format(
                sig.code, sig.strategy,
                self._to_phase(sentiment), sentiment_factor,
                level, level_factor,
                final_pct * 100, allocated))

            # Min trade check
            if allocated < 1000:
                continue

            # Shares calculation
            price = getattr(sig, 'entry_price', 0) or 0
            if price <= 0 and data_api is not None:
                try:
                    df = data_api.get_daily_data(sig.code, None, None)
                    if not df.empty:
                        price = df.iloc[-1]['close_price']
                except Exception:
                    pass
            if price <= 0:
                continue  # Skip: no valid price available

            shares = int(allocated / price / 100) * 100
            if shares > 0:
                allocations[sig.code] = {
                    'shares': shares,
                    'capital': shares * price,
                    'strategy': sig.strategy,
                }
                used += shares * price

        return allocations
