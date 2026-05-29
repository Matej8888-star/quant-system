"""Data enrichment — adds market cap and industry data to kline DataFrames.

Data sources:
  - QMT xtdata.get_instrument_detail() → FloatVolume, TotalVolume
  - baostock query_stock_industry() → CSRC and Shenwan industry

Uses pickle cache to avoid repeated downloads.
"""
import json
import pickle
from pathlib import Path
from datetime import datetime

import numpy as np
import pandas as pd

from stock_monitor.core.config import CACHE_DIR

CACHE_DIR.mkdir(parents=True, exist_ok=True)

# ── Industry → sector group mapping (for fusion scorer) ──
INDUSTRY_GROUPS = {
    "半导体": "科技", "芯片": "科技", "电子": "科技", "计算机": "科技",
    "软件": "科技", "通信": "科技", "互联网": "科技",
    "人工智能": "科技", "机器人": "科技",
    "新能源": "新能源", "光伏": "新能源", "锂电": "新能源",
    "储能": "新能源", "风电": "新能源",
    "医药": "医药", "医疗": "医药", "生物": "医药",
    "食品": "消费", "饮料": "消费", "白酒": "消费", "家电": "消费",
    "汽车": "汽车", "银行": "金融", "保险": "金融", "证券": "金融",
    "地产": "房地产", "军工": "国防军工", "有色": "周期", "钢铁": "周期",
    "煤炭": "周期", "化工": "周期", "建材": "周期",
    "电力": "公用事业", "环保": "公用事业",
}


def _classify_sector(industry_str: str) -> str:
    """Map baostock industry string to a broad sector group."""
    if not industry_str:
        return "其他"
    for kw, group in INDUSTRY_GROUPS.items():
        if kw in industry_str:
            return group
    return "其他"


# ═══════════════════════════════════════════════════
# Stock metadata collection
# ═══════════════════════════════════════════════════

def _collect_qmt_shares(codes: list[str]) -> dict[str, dict]:
    """Collect FloatVolume and TotalVolume from QMT."""
    from xtquant import xtdata
    xtdata.connect()

    meta = {}
    for i, code in enumerate(codes):
        qc = f"{code}.SH" if code.startswith(("6", "5")) else f"{code}.SZ"
        try:
            detail = xtdata.get_instrument_detail(qc)
            if detail:
                meta[code] = {
                    "float_volume": float(detail.get("FloatVolume", 0)),
                    "total_volume": float(detail.get("TotalVolume", 0)),
                    "name": detail.get("InstrumentName", ""),
                }
        except Exception:
            pass
        if (i + 1) % 500 == 0:
            print(f"  QMT shares: {i + 1}/{len(codes)}")
    return meta


def _collect_baostock_industry(codes: list[str]) -> dict[str, dict]:
    """Collect industry classification from baostock with retry on disconnect."""
    import time
    import baostock as bs

    meta = {}
    batch_size = 100
    max_retries = 3

    for start in range(0, len(codes), batch_size):
        batch = codes[start:start + batch_size]
        for attempt in range(max_retries):
            try:
                bs.login()
                for code in batch:
                    bs_code = f"sh.{code}" if code.startswith(("6", "5")) else f"sz.{code}"
                    try:
                        rs = bs.query_stock_industry(bs_code)
                        while rs.error_code == "0" and rs.next():
                            row = rs.get_row_data()
                            meta[code] = {
                                "csrc_industry": row[3] if len(row) > 3 else "",
                                "sw_industry": row[4] if len(row) > 4 else "",
                            }
                    except Exception:
                        pass
                bs.logout()
                break  # success, no retry
            except Exception as e:
                bs.logout()
                if attempt < max_retries - 1:
                    time.sleep(2 * (attempt + 1))
                else:
                    print(f"  Industry batch {start}-{start+batch_size} failed after {max_retries} attempts")

        if (start + batch_size) % 500 == 0:
            print(f"  Industry: {start + batch_size}/{len(codes)} ({len(meta)} collected)")

    return meta


def build_meta_cache(force: bool = False) -> dict[str, dict]:
    """Build aggregated stock metadata cache.

    Returns: {code: {float_volume, total_volume, name, csrc_industry, sw_industry, sector}}
    """
    cache_path = CACHE_DIR / "stock_meta.pkl"
    if not force and cache_path.exists():
        with open(cache_path, "rb") as f:
            return pickle.load(f)

    # Get stock list from kline data
    kline_path = CACHE_DIR / "kline_all_bs.pkl"
    if kline_path.exists():
        with open(kline_path, "rb") as f:
            kline = pickle.load(f)
        codes = sorted(kline.keys())
    else:
        from stock_monitor.data.baostock import BaostockSource
        codes = BaostockSource().get_stock_list()["code"].tolist()

    print(f"Building stock metadata for {len(codes)} stocks...")

    # Collect from both sources
    qmt_meta = _collect_qmt_shares(codes)
    print(f"  QMT shares collected: {len(qmt_meta)} stocks")

    industry_meta = _collect_baostock_industry(codes)
    print(f"  Industry collected: {len(industry_meta)} stocks")

    # Merge
    merged = {}
    for code in codes:
        entry = {}
        if code in qmt_meta:
            entry.update(qmt_meta[code])
        else:
            entry["float_volume"] = 0.0
            entry["total_volume"] = 0.0
            entry["name"] = ""

        if code in industry_meta:
            entry.update(industry_meta[code])
        else:
            entry["csrc_industry"] = ""
            entry["sw_industry"] = ""

        # Classify sector group
        entry["sector"] = _classify_sector(
            entry.get("sw_industry", "") or entry.get("csrc_industry", "")
        )
        merged[code] = entry

    with open(cache_path, "wb") as f:
        pickle.dump(merged, f)
    print(f"Meta cache saved: {cache_path} ({len(merged)} stocks)")

    return merged


# ═══════════════════════════════════════════════════
# Kline enrichment
# ═══════════════════════════════════════════════════

def enrich_kline(data: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Add total_mv and float_mv columns to kline DataFrames.

    total_mv = close * total_volume
    float_mv = close * float_volume

    Returns enriched data dict (in-place modification + return).
    """
    meta = build_meta_cache()

    enriched = 0
    for code, df in data.items():
        if df is None or code not in meta:
            continue
        m = meta[code]
        float_vol = m.get("float_volume", 0)
        total_vol = m.get("total_volume", 0)

        if float_vol > 0 and "close" in df.columns:
            df["float_mv"] = df["close"] * float_vol
            df["total_mv"] = df["close"] * total_vol if total_vol > 0 else df["float_mv"]
            enriched += 1

    print(f"Enriched {enriched}/{len(data)} stocks with market cap data")
    return data


def get_stock_meta(code: str) -> dict | None:
    """Get metadata for a single stock."""
    meta = build_meta_cache()
    return meta.get(code)


def get_sector_map() -> dict[str, str]:
    """Get code → sector mapping for all stocks."""
    meta = build_meta_cache()
    return {code: m.get("sector", "其他") for code, m in meta.items()}


def get_float_mv(code: str, price: float) -> float:
    """Get float market cap for a stock at a given price."""
    meta = build_meta_cache()
    m = meta.get(code, {})
    return price * m.get("float_volume", 0)


def filter_by_market_cap(
    data: dict[str, pd.DataFrame],
    min_float_mv: float = 50_0000_0000,  # 50 billion
    min_daily_amount: float = 5000_0000,  # 50 million
) -> dict[str, pd.DataFrame]:
    """Filter stocks by market cap and liquidity.

    Args:
        data: kline data dict.
        min_float_mv: minimum float market cap (default 50 billion).
        min_daily_amount: minimum daily turnover (default 50 million).

    Returns: filtered data dict.
    """
    meta = build_meta_cache()

    filtered = {}
    for code, df in data.items():
        if df is None or len(df) < 60:
            continue
        if code not in meta:
            continue

        m = meta[code]
        float_vol = m.get("float_volume", 0)
        if float_vol <= 0:
            continue

        # Use latest close for market cap estimate
        latest_close = df["close"].values[-1]
        float_mv = latest_close * float_vol
        if float_mv < min_float_mv:
            continue

        # Check daily liquidity (average of last 20 days)
        if "amount" in df.columns:
            avg_amount = np.mean(df["amount"].values[-20:])
            if avg_amount < min_daily_amount:
                continue

        # Exclude ST stocks
        name = str(m.get("name", ""))
        if "ST" in name or "退" in name:
            continue

        filtered[code] = df

    return filtered


# ═══════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════

if __name__ == "__main__":
    import sys
    force = "--force" in sys.argv
    meta = build_meta_cache(force=force)
    print(f"\nTotal: {len(meta)} stocks with metadata")

    # Sector distribution
    sectors = {}
    for code, m in meta.items():
        s = m.get("sector", "其他")
        sectors[s] = sectors.get(s, 0) + 1
    print("\nSector distribution:")
    for s, c in sorted(sectors.items(), key=lambda x: x[1], reverse=True):
        print(f"  {s}: {c}")

    # Market cap stats
    float_mvs = []
    for code, m in meta.items():
        fv = m.get("float_volume", 0)
        if fv > 0:
            # Need close price — use approx from kline
            float_mvs.append(fv * 10)  # rough estimate
    if float_mvs:
        print(f"\nFloat MV (rough, in billions):")
        arr = np.array(float_mvs) / 1e9
        print(f"  Min: {np.min(arr):.1f}B  Median: {np.median(arr):.1f}B  Max: {np.max(arr):.1f}B")
        print(f"  >50B: {np.sum(arr > 50)} / {len(arr)}")
