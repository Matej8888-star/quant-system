"""DataAPI — unified data access layer. All data requests go through here.

Historical kline: read_qmt_csv → E:/quant_data/raw/{period}/
Real-time quotes: QMTRealClient → xtdata.get_full_tick()
"""

import pandas as pd
from typing import List, Optional
from pathlib import Path

from .backends.qmt import read_qmt_csv
from src.qmt_real_client import qmt_real


class DataAPI:
    """Single entry point for all market data access.

    Usage:
        api = DataAPI()
        df = api.get_daily_data("000001", "20250601", "20250609")

        # Real-time (requires QMT client running)
        spot = api.get_realtime_spot(["000001", "600519"])
    """

    def __init__(self, base_dir: str = r"E:\quant_data\raw"):
        self.base_dir = base_dir

    # ── Historical Kline (CSV from QMT exporter) ──

    def get_daily_data(self, stock_code: str, start_date: str = None,
                       end_date: str = None) -> pd.DataFrame:
        """Fetch daily kline data for a single stock.

        Args:
            stock_code: 6-digit A-share code, e.g. "000001"
            start_date: YYYYMMDD format, e.g. "20250601". None = no lower bound.
            end_date: YYYYMMDD format, e.g. "20250609". None = no upper bound.

        Returns:
            DataFrame with columns: open_price, high_price, low_price,
            close_price, volume, amount. DatetimeIndex.
            Empty DataFrame if no data found.
        """
        df = read_qmt_csv(stock_code, "1d", str(self.base_dir))

        if df.empty:
            return df

        if start_date is not None:
            df = df.loc[start_date:]
        if end_date is not None:
            df = df.loc[:end_date]

        return df

    # ── Real-Time (QMT xtdata, requires QMT client running) ──

    def get_realtime_spot(self, codes: Optional[List[str]] = None) -> pd.DataFrame:
        """Fetch real-time market snapshot.

        Returns:
            DataFrame with columns: 股票代码, 最新价, 涨跌幅, 量比, 换手率,
            成交量, 成交额. Empty DataFrame on failure.
        """
        try:
            df = qmt_real.fetch_spot(codes)
            return df if df is not None and not df.empty else pd.DataFrame()
        except Exception as e:
            print(f"[DataAPI] realtime spot failed: {e}")
            return pd.DataFrame()

    def get_realtime_kline(self, stock_code: str, period: str = "1m",
                           count: int = 60) -> pd.DataFrame:
        """Fetch real-time kline (last N bars).

        Args:
            stock_code: 6-digit code, e.g. "000001".
            period: "1m" | "5m" | "1d".
            count: Number of recent bars to fetch.

        Returns:
            DataFrame with columns: time, open, high, low, close, volume.
        """
        try:
            df = qmt_real.fetch_kline(stock_code, period, count)
            return df if df is not None and not df.empty else pd.DataFrame()
        except Exception as e:
            print(f"[DataAPI] realtime kline failed: {e}")
            return pd.DataFrame()

    def get_all_codes(self) -> List[str]:
        """Fetch all A-share stock codes from QMT."""
        try:
            return qmt_real.fetch_all_stocks()
        except Exception as e:
            print(f"[DataAPI] all codes failed: {e}")
            return []

    def is_qmt_connected(self) -> bool:
        """Check if QMT realtime connection is healthy."""
        return qmt_real.is_healthy()


if __name__ == "__main__":
    api = DataAPI()

    # Historical
    df = api.get_daily_data("000651", "20260601", "20260609")
    print(f"格力电器 000651: {df.shape[0]} rows")
    print(f"Columns: {list(df.columns)}")

    # Real-time (will fail gracefully if QMT not running)
    print(f"\nQMT connected: {api.is_qmt_connected()}")
    codes = api.get_all_codes()
    print(f"A-share codes: {len(codes)}")
    if codes:
        spot = api.get_realtime_spot(codes[:2])
        print(f"Spot data:\n{spot}")

