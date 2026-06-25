# -*- coding: utf-8 -*-
"""JQData Collector — alternative data source for daily market snapshot.

Field compatibility layer maps JQData fields to stock-monitor standard:
  open→open_price  close→close_price  high→high_price  low→low_price
  money→amount     volume→volume (unchanged)

Code format: 000001.XSHE → 000001 (first 6 chars)
"""

import os
import sys
import time
from pathlib import Path
from datetime import datetime

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

# JQData → system field mapping
COLUMN_MAP = {
    "open": "open_price",
    "close": "close_price",
    "high": "high_price",
    "low": "low_price",
    "money": "amount",
    "volume": "volume",
}

# Standard column order (must match QMT/akshare parquet format)
STD_COLUMNS = ["code", "name", "open_price", "high_price", "low_price",
               "close_price", "volume", "amount", "date"]


class JQDataCollector:
    """JQData full-market daily snapshot collector.

    Usage:
        collector = JQDataCollector()
        df = collector.collect_daily("2026-03-13")
        if df is not None:
            collector.save_parquet(df, "20260313")
    """

    def __init__(self):
        self.cfg = self._load_config()
        self.authed = False
        self._name_cache = {}  # code → display_name
        if self.cfg.get("enabled"):
            self._auth()

    def _load_config(self):
        cfg_path = ROOT / "config" / "jqdata.yaml"
        with open(cfg_path, encoding="utf-8") as f:
            cfg = yaml.safe_load(f).get("jqdata", {})
        self.username = cfg.get("username")
        # Prefer env var for password, fallback to config file
        self.password = os.environ.get("JQDATA_PASSWORD") or cfg.get("password")
        return cfg

    def _auth(self):
        try:
            import jqdatasdk as jq
            jq.auth(self.username, self.password)
            self.authed = True
            print("[JQData] Auth success")
        except Exception as e:
            print("[JQData] Auth failed: {}".format(e))
            self.authed = False

    def _load_names(self, date_str):
        """Pre-load stock display names from get_all_securities."""
        if self._name_cache:
            return
        try:
            import jqdatasdk as jq
            securities = jq.get_all_securities(types=["stock"], date=date_str)
            for idx in securities.index:
                code = idx.split(".")[0]
                name = securities.loc[idx, "display_name"]
                self._name_cache[code] = name
            print("[JQData] Loaded {} stock names".format(len(self._name_cache)))
        except Exception as e:
            print("[JQData] Name cache load failed: {}".format(e))

    def collect_daily(self, date_str):
        """Collect full-market daily snapshot for a given date.

        Args:
            date_str: YYYY-MM-DD format (JQData format).

        Returns:
            DataFrame with standard columns, or None.
        """
        if not self.authed:
            print("[JQData] Not authenticated — skipping")
            return None

        import jqdatasdk as jq
        t0 = time.time()
        print("[JQData] Collecting full-market snapshot for {} ...".format(date_str))

        try:
            # Get all A-share codes
            securities = jq.get_all_securities(types=["stock"], date=date_str)
            if securities is None or securities.empty:
                print("[JQData] No securities found")
                return None

            codes = securities.index.tolist()
            total = len(codes)
            print("[JQData] {} total stocks".format(total))

            # Pre-load names
            for idx in securities.index:
                self._name_cache[idx.split(".")[0]] = securities.loc[idx, "display_name"]

            # Batch collect: 100 codes per request
            batch_size = 100
            all_parts = []
            success = 0

            for i in range(0, total, batch_size):
                batch = codes[i:i + batch_size]
                try:
                    df = jq.get_price(
                        batch,
                        start_date=date_str,
                        end_date=date_str,
                        frequency="daily",
                    )
                    if df is not None and not df.empty:
                        all_parts.append(df)
                        success += len(batch)
                except Exception:
                    pass  # Single batch failure → skip, continue next batch

                # Progress every 500 stocks
                if (i + batch_size) % 500 < batch_size:
                    print("  {} / {} ...".format(min(i + batch_size, total), total))

            if not all_parts:
                print("[JQData] 0 stocks collected")
                return None

            # Merge all batches
            result = pd.concat(all_parts)
            print("[JQData] Raw data: {} rows from {} batches".format(len(result), len(all_parts)))

            # Rename columns
            result = result.rename(columns=COLUMN_MAP)

            # Process columns: JQData get_price with list of codes returns:
            #   columns: [time, code, open, close, high, low, volume, money] (+ 'index' if present)
            # Extract date from 'time' column, code from 'code' column
            result["date"] = pd.to_datetime(result["time"]).dt.strftime("%Y%m%d")
            result["code"] = result["code"].str[:6]
            result["name"] = result["code"].map(self._name_cache).fillna("")

            # Drop helper columns
            result = result.drop(columns=["time", "index"], errors="ignore")

            # Enforce standard column order
            result = result[[c for c in STD_COLUMNS if c in result.columns]]

            elapsed = time.time() - t0
            print("[JQData] Collected {} stocks in {:.1f}s".format(len(result), elapsed))
            return result

        except Exception as e:
            print("[JQData] collect_daily failed: {}".format(e))
            return None

    def save_parquet(self, df, date_str):
        """Save DataFrame to standard parquet path.

        Args:
            df: DataFrame with standard columns.
            date_str: YYYYMMDD filename date.

        Returns:
            Output Path.
        """
        output = ROOT / "data" / "raw_akshare" / "stock_info" / "stock_info_{}.parquet".format(date_str)
        os.makedirs(output.parent, exist_ok=True)
        df.to_parquet(output, index=False)
        size_kb = output.stat().st_size / 1024
        print("[JQData] Saved {} rows ({:.0f} KB) → {}".format(len(df), size_kb, output))
        return output


def test():
    """Quick test: collect 2026-03-13 and verify format."""
    collector = JQDataCollector()
    if not collector.authed:
        print("[TEST] Auth failed — skipping")
        return

    df = collector.collect_daily("2026-03-13")
    if df is not None:
        print()
        print("=== Sample ===")
        print(df.head(3).to_string())
        print()
        print("=== Columns: {} ===".format(list(df.columns)))
        print("=== Dtypes ===")
        print(df.dtypes)
        print("=== Row count: {} ===".format(len(df)))

        collector.save_parquet(df, "20260313")

        # Verify
        path = ROOT / "data" / "raw_akshare" / "stock_info" / "stock_info_20260313.parquet"
        verify = pd.read_parquet(path)
        print()
        print("=== Verify ===")
        print("{} rows, columns: {}".format(len(verify), list(verify.columns)))
    else:
        print("[TEST] collect_daily returned None")


if __name__ == "__main__":
    test()
