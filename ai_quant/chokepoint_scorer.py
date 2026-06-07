"""Chokepoint Theory Scoring — lookup-table based scoring system."""
import numpy as np
import pandas as pd
from collections import defaultdict
from config import CHOKEPOINT_TABLE, TIER_THRESHOLDS


class ChokepointScorer:
    """Chokepoint Theory scoring engine using lookup tables."""

    def __init__(self):
        self.scores = {}
        self.sector_data = defaultdict(list)

    def load_financials(self, financial_data: pd.DataFrame, meta: dict, all_codes: list[str]):
        """Load financial data and compute scores for all stocks."""
        # Parse financial data
        fin_dict = {}
        for _, row in financial_data.iterrows():
            try:
                code = str(int(row.iloc[1])).zfill(6)
                rev_growth = float(row.iloc[5])
                roe = float(row.iloc[11])
                gross_margin = float(row.iloc[13])
                fin_dict[code] = {
                    'rev_growth': rev_growth if not np.isnan(rev_growth) else 0,
                    'roe': roe if not np.isnan(roe) else 0,
                    'gross_margin': gross_margin if not np.isnan(gross_margin) else 0,
                }
            except Exception:
                pass

        # Collect sector data
        for code in all_codes:
            m = meta.get(code, {})
            fv = m.get('float_volume', 0)
            sector = m.get('sector', 'other')
            mcap_est = fv * 10
            self.sector_data[sector].append((code, mcap_est))

        # Sector rankings
        rankings = {}
        for sector, stocks in self.sector_data.items():
            stocks.sort(key=lambda x: x[1], reverse=True)
            for rank, (code, _) in enumerate(stocks):
                rankings[code] = ((rank + 1) / len(stocks)) * 100

        # Score each stock using lookup tables
        for code in all_codes:
            fd = fin_dict.get(code, {})
            gm = fd.get('gross_margin', 0)
            roe = fd.get('roe', 0)
            rg = fd.get('rev_growth', 0)
            rnk = rankings.get(code, 100)

            score = 0
            # Lookup gross margin
            for threshold, points in CHOKEPOINT_TABLE['gross_margin']:
                if gm >= threshold:
                    score += points
                    break
            # Lookup ROE
            for threshold, points in CHOKEPOINT_TABLE['roe']:
                if roe >= threshold:
                    score += points
                    break
            # Lookup sector rank
            for threshold, points in CHOKEPOINT_TABLE['sector_rank']:
                if rnk <= threshold:
                    score += points
                    break
            # Lookup revenue growth
            for threshold, points in CHOKEPOINT_TABLE['rev_growth']:
                if rg >= threshold:
                    score += points
                    break

            tier = 'D'
            for t, th in sorted(TIER_THRESHOLDS.items(), key=lambda x: x[1], reverse=True):
                if score >= th:
                    tier = t
                    break

            self.scores[code] = {
                'total': score,
                'tier': tier,
                'gross_margin': round(gm, 1),
                'roe': round(roe, 1),
                'rev_growth': round(rg, 1),
                'sector_rank': round(rnk, 1),
            }

    def get_score(self, code: str) -> dict:
        """Get Chokepoint score for a stock."""
        return self.scores.get(code, {
            'total': 0, 'tier': 'D',
            'gross_margin': 0, 'roe': 0,
            'rev_growth': 0, 'sector_rank': 100,
        })
