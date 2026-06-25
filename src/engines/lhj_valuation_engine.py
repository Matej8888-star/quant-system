# -*- coding: utf-8 -*-
"""LHJValuationEngine — 龙虎榜估值排雷。

Calculates intrinsic value from QMT financial data.
lhj_value = bps * eps * 100
  bps = FINANCE(34) — 每股净资产（元/股）
  eps = FINANCE(30) / FINANCE(19) — 每股收益（元/股）
       FINANCE(30): 净利润（万元）
       FINANCE(19): 总股本（万股）

Python 3.6 compatible.
"""
from typing import List, Dict, Optional


class LHJValuationEngine:
    """龙虎榜估值排雷引擎。

    Valuation:
      lhj_value = bps * eps * 100
      Compare against current price for cheap/expensive classification.

    Scoring:
      10 pts: lhj_value > current_price (undervalued)
       5 pts: lhj_value > 0 but <= current_price (fair)
       0 pts: lhj_value <= 0 (loss-making or data anomaly → auto-reject)
    """

    # QMT FINANCE field indices
    FINANCE_NET_PROFIT = 30       # 净利润（万元）
    FINANCE_TOTAL_SHARES = 19     # 总股本（万股）
    FINANCE_BPS = 34              # 每股净资产（元/股）

    def __init__(self):
        self._finance_cache = {}  # {code: {bps, eps, net_profit, total_shares}}

    # ── Main entry ──

    def calculate(self, code: str) -> Dict:
        """Calculate LHJ valuation for a single stock.

        Args:
            code: 6-digit stock code.

        Returns:
            {lhj_value, bps, eps, current_price, score, rejected}
        """
        fin = self._fetch_finance(code)
        if fin is None:
            return {
                'lhj_value': 0.0, 'bps': 0.0, 'eps': 0.0,
                'score': 0, 'rejected': True,
                'reason': 'No financial data',
            }

        bps = fin['bps']
        eps = fin['eps']
        current_price = fin.get('current_price', fin.get('close_price', 0.0))

        # LHJ intrinsic value
        lhj_value = bps * eps * 100.0

        # Scoring
        score = 0
        rejected = False
        reason = ''

        if lhj_value > 0 and current_price > 0 and lhj_value > current_price:
            score = 10  # Undervalued
        elif lhj_value > 0:
            score = 5   # Fair value
        else:
            score = 0   # Loss-making
            rejected = True
            reason = 'Negative EPS or BPS (loss-making)'

        return {
            'lhj_value': round(lhj_value, 2),
            'bps': round(bps, 2),
            'eps': round(eps, 4),
            'current_price': round(current_price, 2),
            'score': score,
            'rejected': rejected,
            'reason': reason or 'OK',
        }

    def batch_process(self, codes: List[str]) -> Dict[str, Dict]:
        """Process multiple stocks at once.

        Args:
            codes: List of 6-digit stock codes.

        Returns:
            {code: valuation_dict}
        """
        results = {}
        for code in codes:
            results[code] = self.calculate(code)
        return results

    def is_rejected(self, code: str) -> bool:
        """Quick check: should this stock be auto-rejected?"""
        result = self.calculate(code)
        return result.get('rejected', False)

    # ── Finance fetch ──

    def _fetch_finance(self, code: str) -> Optional[Dict]:
        """Fetch financial data from QMT xtdata.

        Uses FINANCE() function which returns per-share indicators.
        Falls back to pre-loaded Parquet data.
        """
        # 1. Check cache
        if code in self._finance_cache:
            return self._finance_cache[code]

        # 2. Try QMT xtdata
        try:
            import xtdata
            qmt_code = code + ('.SH' if code.startswith(('6','5','9')) else '.SZ')

            # FINANCE(34) = 每股净资产 BPS
            bps_raw = xtdata.get_finance_data(qmt_code, 34)
            bps = float(bps_raw) if bps_raw and bps_raw != 0 else 0.0

            # FINANCE(30) = 净利润（万元）
            net_profit = xtdata.get_finance_data(qmt_code, 30)
            net_profit = float(net_profit) if net_profit and net_profit != 0 else 0.0

            # FINANCE(19) = 总股本（万股）
            total_shares = xtdata.get_finance_data(qmt_code, 19)
            total_shares = float(total_shares) if total_shares and total_shares != 0 else 1.0

            eps = net_profit / total_shares if total_shares > 0 else 0.0

            fin = {'bps': bps, 'eps': eps, 'net_profit': net_profit, 'total_shares': total_shares}
        except Exception:
            fin = None

        # 3. Fallback to local Parquet
        if fin is None or (fin['bps'] == 0 and fin['eps'] == 0):
            fin = self._load_local_finance(code)

        if fin:
            self._finance_cache[code] = fin
        return fin

    @staticmethod
    def _load_local_finance(code: str) -> Optional[Dict]:
        """Fallback: load from local Parquet financial data."""
        try:
            import pandas as pd
            from pathlib import Path
            fin_dir = Path("data/raw_akshare/financial")
            if not fin_dir.exists():
                return None
            files = sorted(fin_dir.glob("financial_*.parquet"))
            if not files:
                return None
            df = pd.read_parquet(files[-1])
            row = df[df['code'] == code]
            if row.empty:
                return None
            r = row.iloc[0]
            roe = float(r.get('roe', 0))
            # Approximate BPS from ROE and EPS
            # ROE = EPS / BPS → BPS = EPS / ROE
            eps_approx = float(r.get('net_profit_growth', 0))
            bps_approx = eps_approx / max(roe, 0.01) if roe > 0 else 0.0
            return {'bps': bps_approx, 'eps': eps_approx}
        except Exception:
            return None
