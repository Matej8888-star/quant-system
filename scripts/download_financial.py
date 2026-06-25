#!/usr/bin/env python3
"""Download full-market financial data via akshare → Parquet.

Run on a machine with network access (not QMT Python).
Output: data/raw_akshare/financial/ + stock_info/
"""
import os, sys, time
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
FIN_DIR = ROOT / "data" / "raw_akshare" / "financial"
INFO_DIR = ROOT / "data" / "raw_akshare" / "stock_info"
FIN_DIR.mkdir(parents=True, exist_ok=True)
INFO_DIR.mkdir(parents=True, exist_ok=True)


def download_stock_info():
    print("[1/3] Downloading stock info...")
    try:
        import akshare as ak
        df = ak.stock_zh_a_spot_em()
        cols = ['代码', '名称', '最新价', '总市值', '流通市值', '所属行业', '市盈率']
        df = df[cols].copy()
        df.columns = ['code', 'name', 'price', 'total_mv', 'float_mv', 'industry', 'pe']
        df['code'] = df['code'].astype(str).str.zfill(6)
        df['total_mv'] = pd.to_numeric(df['total_mv'], errors='coerce')
        df['float_mv'] = pd.to_numeric(df['float_mv'], errors='coerce')

        path = INFO_DIR / f"stock_info_{datetime.now():%Y%m%d}.parquet"
        df.to_parquet(path, index=False)
        print(f"  Saved: {path} | {len(df)} stocks")
        return df
    except Exception as e:
        print(f"  Failed: {e}")
        return None


def download_financial_indicators(codes):
    print(f"[2/3] Downloading financials ({len(codes)} stocks)...")
    import akshare as ak

    records = []
    failed = []

    for i, code in enumerate(codes):
        if i % 100 == 0:
            print(f"  {i}/{len(codes)}...")

        try:
            df = ak.stock_financial_analysis_indicator(symbol=code)
            if df is None or df.empty:
                failed.append(code)
                continue
            row = df.iloc[0]

            def get_val(*keys):
                for k in keys:
                    if k in row.index:
                        v = row[k]
                        if pd.notna(v) and v != '':
                            try:
                                return float(str(v).replace('%', '')) / 100
                            except (ValueError, TypeError):
                                continue
                return 0.0

            records.append({
                'code': str(code).zfill(6),
                'report_date': str(row.get('报告期', '')),
                'gross_margin': get_val('毛利率', '销售毛利率'),
                'roe': get_val('净资产收益率', 'ROE', '净资产收益率(加权)'),
                'revenue_growth': get_val('营业收入同比增长率', '营收增长率'),
                'net_profit_growth': get_val('净利润同比增长率'),
                'debt_ratio': get_val('资产负债率'),
            })
            time.sleep(0.05)
        except Exception as e:
            failed.append(code)

    if records:
        df = pd.DataFrame(records)
        path = FIN_DIR / f"financial_{datetime.now():%Y%m%d}.parquet"
        df.to_parquet(path, index=False)
        print(f"  Saved: {path} | OK={len(records)} Failed={len(failed)}")
        return df, failed
    return None, failed


def main():
    print("=" * 55)
    print("Financial Data Downloader")
    print("=" * 55)

    info_df = download_stock_info()
    if info_df is None or info_df.empty:
        print("[ERROR] Stock info download failed, abort.")
        return

    codes = info_df['code'].tolist()
    fin_df, failed = download_financial_indicators(codes)

    if failed:
        fail_path = FIN_DIR / f"failed_{datetime.now():%Y%m%d}.txt"
        fail_path.write_text('\n'.join(failed))
        print(f"[3/3] Failed list: {fail_path}")

    print("\nDone.")


if __name__ == "__main__":
    main()
