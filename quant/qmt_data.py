"""Unified QMT data access layer — reads from both GUI and API cache.

Usage:
    from quant.qmt_data import get_kline
    df = get_kline('600519', '1m', '20260501', '20260529')
"""
import numpy as np
from quant.config import QMT_GUI_DATA, QMT_API_DATA


def qmt_code(stock: str) -> str:
    """Convert '600519' to '600519.SH'."""
    return f"{stock}.SH" if stock.startswith(("6", "5")) else f"{stock}.SZ"


def get_kline(stock: str, period: str, start: str, end: str,
              fields: list[str] = None) -> dict:
    """Get kline data, trying GUI dir first (more complete), then API cache.

    Args:
        stock: '600519' (bare code)
        period: '1d' | '5m' | '1m'
        start/end: '20260501' or '2026-05-01'
        fields: ['close','open','high','low','volume']

    Returns:
        {field: np.array, ...} or empty dict
    """
    from xtquant import xtdata
    xtdata.connect()

    if fields is None:
        fields = ["close", "open", "high", "low", "volume"]

    qc = qmt_code(stock)
    start = start.replace("-", "")
    end = end.replace("-", "")

    # Try GUI data directory first (where QMT GUI downloads land)
    raw = None
    for data_dir in [QMT_GUI_DATA, QMT_API_DATA]:
        try:
            raw = xtdata.get_local_data(
                field_list=fields,
                stock_list=[qc],
                period=period,
                start_time=start,
                end_time=end,
                fill_data=True,
                data_dir=data_dir,
            )
            if qc in raw and not raw[qc].empty and raw[qc].shape[1] > 0:
                break  # Found data
        except Exception:
            continue

    if raw is None or qc not in raw:
        return {}

    df = raw[qc]
    result = {}
    for f in fields:
        if f in df.columns:
            result[f] = df[f].values
    result["dates"] = df.columns.tolist()
    return result


def download_kline(codes: list[str], period: str, start: str, end: str):
    """Download kline data to QMT API cache."""
    from xtquant import xtdata
    xtdata.connect()

    for code in codes:
        qc = qmt_code(code)
        try:
            xtdata.download_history_data(
                qc, period, start.replace("-", ""), end.replace("-", "")
            )
        except Exception:
            pass
