"""Chokepoint Theory — 产业链瓶颈评分系统

Identifies companies with:
  Moat: Control of key tech/resource/channel (proxied by gross margin + ROE)
  Scale: Industry leader position (proxied by market cap rank within sector)
  Growth: Sustainable revenue growth (proxied by revenue growth consistency)

Score 0-100. Combined with Dragon/VCP to amplify signal quality.
"""
import numpy as np
from typing import Dict, List
import pandas as pd
from collections import defaultdict


def build_chokepoint_scores(financials: pd.DataFrame, meta: dict,
                            all_codes: List[str]) -> Dict[str, float]:
    """Compute Chokepoint Score for all stocks.

    Args:
        financials: akshare stock_yjbb_em DataFrame
        meta: stock meta dict {code -> {float_volume, sector, ...}}
        all_codes: list of all stock codes

    Returns: {code: chokepoint_score 0-100}
    """
    scores = {}
    sector_mcap = defaultdict(list)  # sector -> [(code, mcap)]

    # Parse financial data
    fin_data = {}
    for _, row in financials.iterrows():
        try:
            code = str(int(row.iloc[1])).zfill(6)
            rev_growth = float(row.iloc[5])   # 营收同比
            roe = float(row.iloc[11])          # ROE
            gross_margin = float(row.iloc[13]) # 毛利率
            fin_data[code] = {
                'rev_growth': rev_growth if not np.isnan(rev_growth) else 0,
                'roe': roe if not np.isnan(roe) else 0,
                'gross_margin': gross_margin if not np.isnan(gross_margin) else 0,
            }
        except: pass

    # Collect market cap by sector
    for code in all_codes:
        m = meta.get(code, {})
        fv = m.get('float_volume', 0)
        sector = m.get('sector', 'other')
        # Approximate market cap — we'll refine later with actual close
        mcap = fv * 10  # rough estimate
        sector_mcap[sector].append((code, mcap))

    # Compute sector rankings
    sector_rankings = {}
    for sector, stocks in sector_mcap.items():
        stocks.sort(key=lambda x: x[1], reverse=True)
        for rank, (code, _) in enumerate(stocks):
            sector_rankings[code] = {'rank': rank + 1, 'total': len(stocks)}

    # Compute composite score
    all_gm = [v['gross_margin'] for v in fin_data.values() if v['gross_margin'] > 0]
    all_roe = [v['roe'] for v in fin_data.values() if v['roe'] > 0]
    all_growth = [v['rev_growth'] for v in fin_data.values()]

    for code in all_codes:
        score = 0
        details = {}

        fd = fin_data.get(code)
        sr = sector_rankings.get(code)

        # 1. Gross Margin (0-30): >40% = top tier
        gm = fd['gross_margin'] if fd else 0
        if gm >= 40: score += 30
        elif gm >= 30: score += 25
        elif gm >= 20: score += 15
        elif gm >= 10: score += 10
        details['gross_margin'] = round(gm, 1)

        # 2. ROE (0-25): >20% = excellent
        roe = fd['roe'] if fd else 0
        if roe >= 20: score += 25
        elif roe >= 15: score += 20
        elif roe >= 10: score += 15
        elif roe >= 5: score += 10
        details['roe'] = round(roe, 1)

        # 3. Revenue Growth (0-20): >30% = high growth
        rg = fd['rev_growth'] if fd else 0
        if rg >= 30: score += 20
        elif rg >= 20: score += 15
        elif rg >= 10: score += 10
        elif rg >= 0: score += 5
        details['rev_growth'] = round(rg, 1)

        # 4. Sector Position (0-25): top 3 = leader
        if sr:
            pct = sr['rank'] / sr['total'] * 100
            if pct <= 5: score += 25       # Sector leader
            elif pct <= 10: score += 20    # Top 10%
            elif pct <= 20: score += 15    # Top 20%
            elif pct <= 50: score += 10    # Top half
            else: score += 5
            details['sector_rank'] = f"{sr['rank']}/{sr['total']}"
        else:
            score += 10
            details['sector_rank'] = 'N/A'

        scores[code] = {
            'total': round(score, 1),
            'details': details,
        }

    return scores


def get_chokepoint_tier(score: float) -> str:
    """Map score to tier."""
    if score >= 75: return 'S'    # Deep moat
    elif score >= 60: return 'A'  # Wide moat
    elif score >= 45: return 'B'  # Narrow moat
    elif score >= 30: return 'C'  # No moat
    return 'D'
