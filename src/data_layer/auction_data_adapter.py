# -*- coding: utf-8 -*-
"""AuctionDataAdapter — 竞价数据接口封装。

Wraps QMT xtdata for auction data retrieval.
Clear degradation path when L2 unavailable.
Python 3.6 compatible.
"""
from typing import List, Dict, Optional


class AuctionDataAdapter:
    """竞价数据适配器。

    Data sources (priority):
      1. QMT xtdata.get_full_tick() — real-time L1
      2. Local CSV/Parquet — previous close + volume history
    """

    def __init__(self):
        self._qmt_available = False
        self._try_qmt_connect()

    def _try_qmt_connect(self):
        """Try to import and connect to QMT xtdata."""
        try:
            import xtdata
            self._qmt_available = True
        except ImportError:
            self._qmt_available = False

    # ── Real-time data ──

    def fetch_auction_ticks(self, codes: List[str]) -> Dict:
        """Fetch real-time tick data for auction evaluation.

        Args:
            codes: List of 6-digit codes.

        Returns:
            {code: {lastPrice, open, high, low, volume, changePct}}
        """
        if not self._qmt_available:
            return {}

        try:
            import xtdata
            qmt_codes = [c + ('.SH' if c.startswith(('6','5','9')) else '.SZ')
                         for c in codes]
            ticks = xtdata.get_full_tick(qmt_codes)
            result = {}
            for qc, tick in ticks.items():
                code = qc.split('.')[0]
                result[code] = {
                    'lastPrice': tick.get('lastPrice', 0),
                    'open': tick.get('open', 0),
                    'high': tick.get('high', 0),
                    'low': tick.get('low', 0),
                    'volume': tick.get('volume', 0),
                    'changePct': tick.get('changePct', 0),
                }
            return result
        except Exception:
            return {}

    # ── Historical data ──

    def fetch_prev_close(self, code: str) -> float:
        """Get previous trading day's close price."""
        try:
            import pandas as pd
            from pathlib import Path

            # Try QMT daily CSV
            csv_path = Path('E:/quant_data/raw/1d') / f'{code}_SZ_1d.csv'
            if not csv_path.exists():
                csv_path = Path('E:/quant_data/raw/1d') / f'{code}_SH_1d.csv'
            if not csv_path.exists():
                return 0.0

            df = pd.read_csv(csv_path)
            if df.empty:
                return 0.0
            return float(df['close'].iloc[-1])
        except Exception:
            return 0.0

    def fetch_vol_5d_avg(self, code: str) -> float:
        """Get 5-day average volume."""
        try:
            import pandas as pd
            from pathlib import Path

            csv_path = Path('E:/quant_data/raw/1d') / f'{code}_SZ_1d.csv'
            if not csv_path.exists():
                csv_path = Path('E:/quant_data/raw/1d') / f'{code}_SH_1d.csv'
            if not csv_path.exists():
                return 0.0

            df = pd.read_csv(csv_path)
            if len(df) < 5:
                return 0.0
            return float(df['volume'].tail(5).mean())
        except Exception:
            return 0.0

    # ── Status ──

    def is_qmt_available(self) -> bool:
        """Check if QMT real-time data is available."""
        return self._qmt_available

    def has_l2(self) -> bool:
        """Check if Level-2 data is available (always False for mini QMT)."""
        return False

    def get_level2_cancel_data(self, codes):
        """Get L2 cancel data. Returns None when L2 unavailable."""
        return None  # Mini QMT has no L2

    def get_dragon_tiger_data(self, trade_date):
        """Get Dragon-Tiger-Board data for a trading day. Returns None when unavailable."""
        return None  # Requires akshare network

    @staticmethod
    def degradation_price_stability(auction_open, yesterday_close):
        """No-L2 fallback: price stability proxy score (0-10)."""
        if yesterday_close <= 0:
            return 0.0
        if auction_open >= yesterday_close * 1.02:
            return 10.0
        elif auction_open >= yesterday_close:
            return 5.0
        return 0.0
