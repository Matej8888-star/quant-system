"""风口擒龙 — Pre-market sector rotation + technical stock selection.

Architecture:
  Layer 1: Sector flow — top N sectors by capital inflow / return momentum
  Layer 2: Sentiment — market breadth, limit-up count, north-bound (approximated)
  Layer 3: Technical — within hot sectors, select stocks at pullback-to-support
  Layer 4: Position — sentiment-adjusted, max 3 positions, soft D1 sizing

Data sources:
  - Sector flow: approximated from sector average returns (kline data)
  - Sentiment: limit-up count, breadth from kline data
  - Technical: MA20 pullback, volume contraction, RSI oversold bounce
"""
import numpy as np
from typing import Dict, List, Optional
import pandas as pd
from dataclasses import dataclass
from collections import defaultdict


@dataclass
class WindChaserConfig:
    # Sector flow
    top_sectors: int = 3           # Top N sectors by momentum
    sector_lookback: int = 5       # 5-day return for sector ranking

    # Market sentiment
    min_limit_ups: int = 30        # Min daily limit-up count
    breadth_min: float = 0.4       # Min up/down ratio

    # Stock selection within sector
    ma_pullback_range: float = 0.03  # Within 3% of MA20
    vol_contraction: float = 0.7     # Volume < 70% of 20-day avg
    rsi_min: float = 30.0           # RSI minimum (oversold)
    rsi_max: float = 60.0           # RSI maximum (not overbought)
    min_market_cap: float = 10.0    # 10B minimum
    daily_gain_max: float = 5.0     # Not chasing >5% daily gain

    # Position
    max_positions: int = 3
    base_position_pct: float = 0.25
    sentiment_bonus: float = 0.5    # Extra position when sentiment strong

    # Exit
    stop_loss: float = -0.05
    take_profit_t1: float = 0.05
    take_profit_t2: float = 0.10
    trail_pct: float = 0.08
    max_hold: int = 10


DEFAULT_CONFIG = WindChaserConfig()


def compute_sector_momentum(data: Dict[str, pd.DataFrame], meta: dict,
                             lookback: int = 5) -> Dict[str, float]:
    """Compute sector average returns over lookback days."""
    sector_rets = defaultdict(list)
    for code, df in data.items():
        if len(df) < lookback + 2: continue
        close = df['close'].values
        if close[-1] <= 0 or close[-lookback-1] <= 0: continue
        ret = (close[-1] - close[-lookback-1]) / close[-lookback-1] * 100
        sector = meta.get(code, {}).get('sector', '其他')
        sector_rets[sector].append(ret)

    sector_avg = {}
    for sec, rets in sector_rets.items():
        if len(rets) >= 5:
            sector_avg[sec] = np.mean(rets)

    return sector_avg


def compute_sentiment(data: Dict[str, pd.DataFrame]) -> dict:
    """Compute market sentiment indicators from daily data."""
    limit_ups = 0
    up_count = 0
    total = 0
    volume_surge = 0  # Stocks with volume > 1.5x 20-day avg

    for code, df in data.items():
        if len(df) < 22: continue
        close = df['close'].values
        volume = df['volume'].values

        # Limit-up
        if len(close) >= 2 and close[-2] > 0:
            chg = (close[-1] - close[-2]) / close[-2] * 100
            if chg >= 9.5: limit_ups += 1
            if chg > 0: up_count += 1

        # Volume surge
        vol_20 = np.mean(volume[-21:-1]) if len(volume) >= 21 else np.mean(volume[:-1])
        if vol_20 > 0 and volume[-1] > vol_20 * 1.5:
            volume_surge += 1

        total += 1

    breadth = up_count / max(total, 1)
    vol_surge_ratio = volume_surge / max(total, 1)

    # Sentiment score 0-100
    score = 50.0
    score += min(limit_ups / 70 * 30, 30)    # More limit-ups = hotter
    score += min(breadth * 20 - 10, 20)       # Better breadth = stronger
    score += min(vol_surge_ratio * 100, 10)   # More volume surges

    return {
        'score': min(100, score),
        'limit_ups': limit_ups,
        'breadth': round(breadth, 2),
        'volume_surge_ratio': round(vol_surge_ratio, 3),
    }


def select_stocks_in_sector(sector: str, data: Dict[str, pd.DataFrame],
                            meta: dict, cfg: Optional[WindChaserConfig] = None) -> List[dict]:
    """Select the best stocks within a hot sector based on technical setup."""
    cfg = cfg or DEFAULT_CONFIG
    picks = []

    for code, df in data.items():
        if len(df) < 60: continue
        m = meta.get(code, {})
        if m.get('sector', '') != sector: continue

        close = df['close'].values
        high = df['high'].values
        low = df['low'].values
        volume = df['volume'].values
        n = len(close)

        # Market cap filter
        fv = m.get('float_volume', 0)
        latest = close[-1]
        mcap = float(latest * fv / 1e8) if fv > 0 else 0
        if mcap < cfg.min_market_cap: continue

        # Daily gain filter
        if n >= 2 and close[-2] > 0:
            daily_gain = (latest - close[-2]) / close[-2] * 100
            if daily_gain > cfg.daily_gain_max: continue
        else:
            continue

        # MA20 pullback check
        ma20 = np.mean(close[-20:])
        above_ma20 = (latest - ma20) / ma20
        if abs(above_ma20) > cfg.ma_pullback_range:
            continue

        # Volume contraction
        vol_20 = np.mean(volume[-20:])
        vol_now = volume[-1]
        if vol_20 > 0 and vol_now > vol_20 * cfg.vol_contraction:
            continue

        # RSI
        rsi = _compute_rsi(close, 14)
        if rsi < cfg.rsi_min or rsi > cfg.rsi_max:
            continue

        # MA5 turning up
        ma5 = np.mean(close[-5:])
        ma5_prev = np.mean(close[-10:-5]) if n >= 10 else ma5
        if ma5 <= ma5_prev:
            continue

        # Score
        score = 0
        score += (cfg.rsi_max - rsi) * 1.5  # Lower RSI = more oversold = better entry
        score += (1 - vol_now / vol_20) * 30 if vol_20 > 0 else 0  # More contraction = better
        score += (10 - abs(above_ma20 * 100)) * 3  # Closer to MA20 = better

        picks.append({
            'code': code,
            'name': m.get('name', ''),
            'sector': sector,
            'score': round(score, 1),
            'entry_price': round(float(latest), 3),
            'market_cap': round(mcap),
            'rsi': round(rsi, 1),
            'above_ma20': round(float(above_ma20 * 100), 2),
        })

    picks.sort(key=lambda x: x['score'], reverse=True)
    return picks[:cfg.max_positions]


def _compute_rsi(close, period=14):
    n = len(close)
    if n < period + 1: return 50.0
    gains, losses = [], []
    for i in range(n - period, n):
        delta = close[i] - close[i-1] if i > 0 else 0
        gains.append(max(delta, 0))
        losses.append(max(-delta, 0))
    avg_gain = np.mean(gains)
    avg_loss = np.mean(losses)
    if avg_loss == 0: return 100.0
    return 100 - 100 / (1 + avg_gain / avg_loss)


def generate_signals(data: Dict[str, pd.DataFrame], meta: dict,
                     cfg: Optional[WindChaserConfig] = None) -> List[dict]:
    """Full wind-chaser signal generation pipeline."""
    cfg = cfg or DEFAULT_CONFIG

    # Step 1: Sector momentum
    sector_mom = compute_sector_momentum(data, meta, cfg.sector_lookback)
    top_sectors = sorted(sector_mom, key=sector_mom.get, reverse=True)[:cfg.top_sectors]

    # Step 2: Sentiment
    sentiment = compute_sentiment(data)

    # Step 3: Select stocks in top sectors
    all_picks = []
    for sector in top_sectors:
        picks = select_stocks_in_sector(sector, data, meta, cfg)
        for p in picks:
            p['sector_momentum'] = round(sector_mom.get(sector, 0), 2)
            all_picks.append(p)

    # Step 4: Sentiment-adjusted position
    sent_score = sentiment['score']
    if sent_score >= 75:
        pos_mult = 1.5
    elif sent_score >= 60:
        pos_mult = 1.25
    else:
        pos_mult = 1.0

    # Sort by combined score (stock + sector momentum)
    all_picks.sort(key=lambda x: x['score'] + x.get('sector_momentum', 0), reverse=True)

    for p in all_picks[:cfg.max_positions]:
        ep = p['entry_price']
        p['stop_loss'] = round(ep * (1 + cfg.stop_loss), 3)
        p['t1_target'] = round(ep * (1 + cfg.take_profit_t1), 3)
        p['t2_target'] = round(ep * (1 + cfg.take_profit_t2), 3)
        p['position_pct'] = round(cfg.base_position_pct * pos_mult * 100, 1)
        p['sentiment_score'] = sent_score
        p['sentiment_mult'] = pos_mult

    return all_picks[:cfg.max_positions]
