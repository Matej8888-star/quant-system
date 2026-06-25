"""Sentiment Quantifier — market temperature from limit-up/down ratio.

5 tiers: freezing → ice → cautious → normal → hot
Controls PositionSizer total allocation caps.
"""
from typing import Dict, Optional
import os
import pandas as pd


# ── Sentiment Tiers ──

SENTIMENT_TIERS = {
    'deep_freeze': {'min_ratio': 0,   'max_ratio': 0.5,  'position_cap': 0.05, 'label': '极冰'},
    'freezing':    {'min_ratio': 0.5, 'max_ratio': 2.0,  'position_cap': 0.10, 'label': '冰点'},
    'cautious':    {'min_ratio': 2.0, 'max_ratio': 5.0,  'position_cap': 0.30, 'label': '谨慎'},
    'normal':      {'min_ratio': 5.0, 'max_ratio': 10.0, 'position_cap': 0.60, 'label': '正常'},
    'hot':         {'min_ratio': 10.0,'max_ratio': 999,   'position_cap': 0.90, 'label': '高涨'},
}


def calculate_sentiment(limit_up_count, limit_down_count,
                        up_count=None, down_count=None,
                        break_rate=None, max_board_height=None,
                        north_flow=None) -> Dict:
    """Calculate market sentiment tier from limit-up/down ratio.

    Args:
        limit_up_count:   Number of stocks hitting limit-up today.
        limit_down_count: Number of stocks hitting limit-down today.
        up_count:         Optional, stocks closing higher.
        down_count:       Optional, stocks closing lower.
        break_rate:       Optional, limit-up break (炸板) rate 0~1.
        max_board_height: Optional, max consecutive limit-up days.
        north_flow:       Optional, net north-bound capital flow (100M CNY).

    Returns:
        dict with tier, label, position_cap, ratio, extra_details.
    """
    if limit_down_count == 0:
        ratio = float('inf')
    else:
        ratio = limit_up_count / max(limit_down_count, 1)

    # Find tier
    tier = 'deep_freeze'
    for name, cfg in SENTIMENT_TIERS.items():
        if cfg['min_ratio'] <= ratio < cfg['max_ratio']:
            tier = name
            break
    if ratio >= 999:
        tier = 'hot'

    cfg = SENTIMENT_TIERS[tier]
    result = {
        'tier': tier,
        'label': cfg['label'],
        'position_cap': cfg['position_cap'],
        'ratio': round(ratio, 2) if ratio != float('inf') else 999.0,
        'limit_up': limit_up_count,
        'limit_down': limit_down_count,
    }

    # Optional: adjust by break rate
    if break_rate is not None and break_rate > 0.3:
        # High break rate = weak sentiment, downgrade one tier
        tiers = list(SENTIMENT_TIERS.keys())
        idx = tiers.index(tier)
        if idx > 0:
            downgrade = tiers[idx - 1]
            result['tier'] = downgrade
            result['label'] = SENTIMENT_TIERS[downgrade]['label']
            result['position_cap'] = SENTIMENT_TIERS[downgrade]['position_cap']
            result['break_adjusted'] = True

    # Optional: north flow adjustment
    if north_flow is not None:
        result['north_flow'] = round(north_flow, 2)

    # Optional: breadth (up/down ratio)
    if up_count is not None and down_count is not None:
        result['breadth'] = round(up_count / max(down_count, 1), 2)

    return result


def get_limit_up_down(codes=None, fallback_csv=None):
    """Get today's limit-up and limit-down counts.

    Priority: QMT real-time → local CSV → zeros (graceful degrade).

    Args:
        codes: List of QMT-format codes (e.g. '000001.SZ').
        fallback_csv: Path to a pre-saved CSV with columns [code, pct_change].

    Returns:
        (limit_up_count, limit_down_count)
    """
    # 1. Try QMT real-time
    if codes:
        try:
            from xtquant import xtdata
            ticks = xtdata.get_full_tick(codes[:500])
            if ticks:
                lu = sum(1 for t in ticks.values()
                         if t.get('changePct', 0) >= 9.5)
                ld = sum(1 for t in ticks.values()
                         if t.get('changePct', 0) <= -9.5)
                return lu, ld
        except Exception:
            pass

    # 2. Fallback: local CSV
    if fallback_csv and os.path.exists(fallback_csv):
        try:
            df = pd.read_csv(fallback_csv)
            lu = (df.get('pct_change', df.iloc[:, -1]) >= 9.5).sum()
            ld = (df.get('pct_change', df.iloc[:, -1]) <= -9.5).sum()
            return int(lu), int(ld)
        except Exception:
            pass

    # 3. Graceful degrade
    return 0, 0


def get_zt_ratio(limit_up_count, limit_down_count):
    """Calculate limit-up / limit-down ratio."""
    if limit_down_count <= 0:
        return limit_up_count if limit_up_count > 0 else 1.0
    return limit_up_count / limit_down_count


# ── Integration hook for PositionSizer ──

def get_position_cap_for_sentiment(sentiment_result):
    """Return position cap (0.05~0.90) for PositionSizer integration."""
    return sentiment_result.get('position_cap', 0.30)


class SentimentCycleEngine:
    """4-phase market cycle: 启动期/发酵期/高潮期/退潮期.

    Unified model that replaces the legacy 5-tier system.
    Backward-compatible: _legacy_to_phase() maps old tier names.
    """

    # Phase → position factor (hardcoded)
    POSITION_FACTORS = {
        '退潮期': 0.5,   # was 极冰(5%) + 冰点(10%)
        '启动期': 0.8,   # was 谨慎(30%)
        '发酵期': 1.0,   # was 正常(60%)
        '高潮期': 1.2,   # was 高涨(90%)
    }

    # Legacy tier → phase mapping
    _LEGACY_MAP = {
        '极冰': '退潮期', 'deep_freeze': '退潮期',
        '冰点': '退潮期', 'freezing': '退潮期',
        '谨慎': '启动期', 'cautious': '启动期',
        '正常': '发酵期', 'normal': '发酵期',
        '高涨': '高潮期', 'hot': '高潮期',
    }

    # Phase → legacy display name
    _DISPLAY_MAP = {
        '退潮期': '退潮期(极冰/冰点)', '启动期': '启动期(谨慎)',
        '发酵期': '发酵期(正常)', '高潮期': '高潮期(高涨)',
    }

    def detect_phase(self, limit_up=0, limit_down=0, break_rate=0.0,
                     board_height=0, prev_zt_premium=0.0):
        score = 0
        if limit_up > 80: score += 25
        elif limit_up > 50: score += 15
        score += 25 if limit_down < 3 else (15 if limit_down < 10 else (5 if limit_down < 20 else -10))
        score += 20 if break_rate < 0.15 else (10 if break_rate < 0.25 else (0 if break_rate < 0.35 else -10))
        score += 15 if board_height >= 5 else (10 if board_height >= 3 else 0)
        score += 15 if prev_zt_premium > 0.02 else (5 if prev_zt_premium > 0 else -5)

        # Chinese phase names
        if score >= 75: phase = '高潮期'
        elif score >= 50: phase = '发酵期'
        elif score >= 25: phase = '启动期'
        else: phase = '退潮期'

        return {'phase': phase, 'score': score,
                'limit_up': limit_up, 'limit_down': limit_down,
                'break_rate': break_rate, 'board_height': board_height}

    @staticmethod
    def get_position_factor(phase):
        """Get position multiplier for a given phase."""
        return SentimentCycleEngine.POSITION_FACTORS.get(phase, 1.0)

    @staticmethod
    def get_legacy_level(phase):
        """Get human-readable legacy display name for phase."""
        return SentimentCycleEngine._DISPLAY_MAP.get(phase, phase)

    @staticmethod
    def to_phase(level_or_phase):
        """Convert any tier/phase string to 4-phase. Backward-compatible."""
        if level_or_phase in SentimentCycleEngine._LEGACY_MAP:
            return SentimentCycleEngine._LEGACY_MAP[level_or_phase]
        if level_or_phase in SentimentCycleEngine.POSITION_FACTORS:
            return level_or_phase
        return '发酵期'  # Default: normal

    def get_dynamic_thresholds(self, phase):
        configs = {
            '高潮期': {'gap_min': 0.03, 'gap_max': 0.06, 'vol_min': 2.5, 'vol_max': 9.0, 'cap_pct': 0.20, 'score_bonus': 5},
            '发酵期': {'gap_min': 0.03, 'gap_max': 0.06, 'vol_min': 2.0, 'vol_max': 8.0, 'cap_pct': 0.15, 'score_bonus': 0},
            '启动期': {'gap_min': 0.02, 'gap_max': 0.05, 'vol_min': 1.5, 'vol_max': 7.0, 'cap_pct': 0.10, 'score_bonus': -5},
            '退潮期': {'gap_min': 0.01, 'gap_max': 0.04, 'vol_min': 1.0, 'vol_max': 5.0, 'cap_pct': 0.05, 'score_bonus': -10},
        }
        return configs.get(phase, configs['发酵期'])
