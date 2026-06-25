#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
a-stock-data Bridge — Simon Lin V3.2.2 → Stock Monitor format.

Independently run. Writes to existing data directories.
Zero modification to Stock Monitor core code.

Config: enabled: false by default.
Usage:
  python scripts/a_stock_data_bridge.py --codes 000001,000002
  python scripts/a_stock_data_bridge.py --date 2026-06-21
"""
import os, sys, argparse, logging
from pathlib import Path
from datetime import datetime
from typing import Optional

import pandas as pd
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

logger = logging.getLogger("a_stock_bridge")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

# ── Config ──
ENABLED = False  # Toggle to True after verification
HISTORY_DIR = ROOT / "data" / "history" / "daily"   # D:/stock-monitor/data/history/daily/
E_BACKUP_DIR = Path("E:/quant_data/raw/1d")          # E-disk backup

# Column mapping: a-stock-data → Stock Monitor standard
COLUMN_MAP = {
    "open": "open_price",
    "high": "high_price",
    "low": "low_price",
    "close": "close_price",
    "volume": "volume",
    "vol": "volume",
    "amount": "amount",
    "money": "amount",
    "trade_date": "date",
}

STD_COLUMNS = ["open_price", "high_price", "low_price", "close_price",
               "volume", "amount", "date"]


def align_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Map arbitrary column names to Stock Monitor standard."""
    df = df.rename(columns={k: v for k, v in COLUMN_MAP.items() if k in df.columns})
    for col in STD_COLUMNS:
        if col not in df.columns:
            df[col] = np.nan if col != "date" else ""
    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y%m%d")
    return df[STD_COLUMNS + [c for c in df.columns if c not in STD_COLUMNS]]


def save_to_parquet(df: pd.DataFrame, code: str, target_dir: Path) -> Path:
    """Append+dedup+sort daily data for one stock. Returns save path."""
    target_dir.mkdir(parents=True, exist_ok=True)
    fpath = target_dir / "{}.parquet".format(code)

    if fpath.exists():
        existing = pd.read_parquet(fpath)
        df = pd.concat([existing, df], ignore_index=True)

    if "date" in df.columns:
        df = df.drop_duplicates(subset=["date"], keep="last")
        df = df.sort_values("date").reset_index(drop=True)

    df.to_parquet(fpath, index=False, compression="zstd")
    return fpath


def bridge_single(code: str, date_str: Optional[str] = None) -> bool:
    """Fetch one stock from a-stock-data, align, and save.

    Returns True on success.
    """
    if not ENABLED:
        logger.info("[%s] Bridge disabled — skip", code)
        return False

    try:
        # ── a-stock-data fetch (Skill-driven via Claude Code) ──
        # When the a-stock-data skill is invoked by Claude Code, it will
        # generate the actual fetch code below. This is a placeholder that
        # expects the skill to provide data via the session context.
        #
        # Example integration:
        #   from mootdx.quotes import Quotes
        #   client = Quotes.factory(market='std')
        #   df = client.bars(symbol=code, frequency=9, start=0, offset=250)
        #   df = df.rename(columns={'open': 'open_price', ...})

        # For now: try mootdx as primary, fallback to local cache
        df = _try_mootdx(code)
        if df is None:
            df = _try_http_fallback(code)

        if df is None or df.empty:
            logger.warning("[%s] No data from any source", code)
            return False

        df = align_columns(df)
        path = save_to_parquet(df, code, HISTORY_DIR)

        # E-disk backup
        if E_BACKUP_DIR.exists() or True:
            try:
                save_to_parquet(df, code, E_BACKUP_DIR)
            except Exception:
                pass

        logger.info("[%s] Saved %d rows → %s", code, len(df), path)
        return True

    except Exception as e:
        logger.error("[%s] Bridge failed: %s", code, e)
        return False


def _try_mootdx(code: str) -> Optional[pd.DataFrame]:
    """Try fetching via mootdx (primary source in a-stock-data)."""
    try:
        from mootdx.quotes import Quotes
        client = Quotes.factory(market="std")
        symbol = _to_mootdx_symbol(code)
        df = client.bars(symbol=symbol, frequency=9, start=0, offset=365)
        if df is not None and not df.empty:
            df = df.reset_index()
            return df
    except ImportError:
        logger.debug("mootdx not installed")
    except Exception as e:
        logger.debug("mootdx fetch failed: %s", e)
    return None


def _try_http_fallback(code: str) -> Optional[pd.DataFrame]:
    """Try HTTP fallback sources (eastmoney, etc. — 13 sources in a-stock-data)."""
    try:
        import requests
        secid = "1.{}".format(code) if code.startswith("6") else "0.{}".format(code)
        url = (
            "https://push2his.eastmoney.com/api/qt/stock/kline/get"
            "?secid={}&fields1=f1,f2,f3,f4,f5,f6"
            "&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61"
            "&klt=101&fqt=0&end=20500101&lmt=365"
        ).format(secid)
        r = requests.get(url, timeout=10)
        data = r.json()
        if data and data.get("data") and data["data"].get("klines"):
            rows = []
            for line in data["data"]["klines"]:
                parts = line.split(",")
                rows.append({
                    "date": parts[0],
                    "open": float(parts[1]),
                    "close": float(parts[2]),
                    "high": float(parts[3]),
                    "low": float(parts[4]),
                    "volume": float(parts[5]),
                    "amount": float(parts[6]),
                })
            return pd.DataFrame(rows)
    except ImportError:
        logger.debug("requests not installed")
    except Exception as e:
        logger.debug("HTTP fallback failed: %s", e)
    return None


def _to_mootdx_symbol(code: str) -> str:
    """Convert 6-digit code to mootdx symbol format."""
    if code.startswith(("6", "5", "9")):
        return code + ".SH"
    return code + ".SZ"


# ── CLI ──

def main():
    parser = argparse.ArgumentParser(description="a-stock-data Bridge")
    parser.add_argument("--codes", type=str, help="Comma-separated stock codes")
    parser.add_argument("--date", type=str, help="Target date YYYYMMDD")
    parser.add_argument("--enable", action="store_true", help="Enable bridge (required)")
    args = parser.parse_args()

    if not args.enable:
        print("[Bridge] DISABLED. Use --enable to activate.")
        print("[Bridge] Set ENABLED=True in script or pass --enable.")
        return

    codes = [c.strip() for c in (args.codes or "").split(",") if c.strip()]
    if not codes:
        codes = ["000001", "000002"]  # default test codes

    ok = 0
    for code in codes:
        if bridge_single(code, args.date):
            ok += 1
    print("[Bridge] Done: {}/{} stocks".format(ok, len(codes)))

    if not ENABLED and not args.enable:
        print("[Bridge] NOTE: ENABLED=False in script. Set to True for production.")


if __name__ == "__main__":
    main()
