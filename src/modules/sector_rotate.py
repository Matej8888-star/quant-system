"""Sector Rotation — identify capital flow between industry sectors.

Enhances signals: leading sectors ×1.2, lagging sectors ×0.8.
"""
from typing import List, Dict, Optional
import numpy as np
import pandas as pd


def sector_flow(sector_volumes, window=5):
    """Calculate sector volume change rate over N days.

    Args:
        sector_volumes: {sector_name: [daily_volume_list]} or DataFrame.
        window: Look-back window in days.

    Returns:
        [(sector_name, change_pct), ...] sorted by change descending.
    """
    flow = {}
    if isinstance(sector_volumes, dict):
        for name, vols in sector_volumes.items():
            if len(vols) < window:
                continue
            recent = sum(vols[-window//2:] or vols[-2:])
            prior = sum(vols[-window:-window//2] or vols[-3:-1])
            if prior > 0:
                flow[name] = (recent - prior) / prior
            else:
                flow[name] = 0
    else:
        # DataFrame: columns=sectors, rows=dates
        df = sector_volumes
        recent = df.iloc[-window//2:].sum() if len(df) >= window//2 else df.iloc[-1:]
        prior = df.iloc[-window:-window//2].sum() if len(df) >= window else df.iloc[-2:-1]
        for col in df.columns:
            r = recent.get(col, 0)
            p = prior.get(col, 0)
            flow[col] = (r - p) / p if p > 0 else 0

    return sorted(flow.items(), key=lambda x: -x[1])


def sector_strength(limit_up_by_sector, total_limit_up=None):
    """Calculate sector strength by limit-up concentration.

    Args:
        limit_up_by_sector: {sector: limit_up_count}.
        total_limit_up: Total limit-up stocks today (optional, auto-sum if None).

    Returns:
        [(sector_name, strength_pct), ...] sorted by strength descending.
    """
    total = total_limit_up or sum(limit_up_by_sector.values()) or 1
    strength = []
    for name, count in limit_up_by_sector.items():
        strength.append((name, count / total * 100))
    return sorted(strength, key=lambda x: -x[1])


def relative_strength(sector_index, benchmark_index):
    """Calculate sector vs benchmark relative strength ratio.

    Args:
        sector_index: pd.Series of sector prices.
        benchmark_index: pd.Series of benchmark prices.

    Returns:
        float: RS ratio (sector / benchmark). >1 = outperforming.
    """
    if len(sector_index) < 2 or len(benchmark_index) < 2:
        return 1.0
    aligned = pd.concat([sector_index, benchmark_index], axis=1).dropna()
    if len(aligned) < 2:
        return 1.0
    sector_ret = aligned.iloc[:, 0].pct_change().dropna()
    bench_ret = aligned.iloc[:, 1].pct_change().dropna()
    common = sector_ret.index.intersection(bench_ret.index)
    if len(common) < 2:
        return 1.0
    return sector_ret[common].mean() / max(abs(bench_ret[common].mean()), 0.0001)


def enhance_score(base_score, stock_sector, top3_sectors, bottom3_sectors):
    """Enhance or attenuate signal score based on sector strength.

    Args:
        base_score: Original signal score (0-100).
        stock_sector: Stock's sector name.
        top3_sectors: List of top-3 sector names.
        bottom3_sectors: List of bottom-3 sector names.

    Returns:
        float: Adjusted score.
    """
    if stock_sector in top3_sectors:
        return base_score * 1.2
    elif stock_sector in bottom3_sectors:
        return base_score * 0.8
    return base_score  # neutral


def get_top_bottom_sectors(flow_ranked, n=3):
    """Extract top-N and bottom-N sectors from ranked flow list.

    Args:
        flow_ranked: Output of sector_flow().
        n: Number of sectors per group.

    Returns:
        (top_sectors: list, bottom_sectors: list)
    """
    top = [name for name, _ in flow_ranked[:n]]
    bottom = [name for name, _ in flow_ranked[-n:]]
    return top, bottom


class SectorAuctionConsistency:
    """Check if a stock's auction is consistent with its sector."""
    def check(self, code, sector_members, sector_name=''):
        members = sector_members.get(sector_name, [])
        strong_count = sum(1 for m in members if m.get('gap_pct', 0) > 0.03 and m.get('vol_ratio', 0) > 3.0)
        gaps = [m for m in members if m.get('gap_pct', 0) > 0.02]
        if strong_count >= 3:
            return {'strong_signal': True, 'score_penalty': 0, 'sector_count': len(members),
                    'strong_count': strong_count, 'has_ladder': strong_count >= 3}
        elif len(gaps) < 2:
            return {'strong_signal': False, 'score_penalty': -10, 'sector_count': len(members),
                    'strong_count': strong_count, 'has_ladder': False}
        return {'strong_signal': False, 'score_penalty': -10, 'sector_count': len(members),
                'strong_count': strong_count, 'has_ladder': strong_count >= 2}
