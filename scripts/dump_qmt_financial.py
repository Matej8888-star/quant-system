#!/usr/bin/env python3
"""Export financial data from QMT xtdata to Parquet.

Run with QMT Python:
    "D:/国金证券QMT交易端/bin.x64/python.exe" scripts/dump_qmt_financial.py

Must run while QMT client is open and connected.
"""
import sys, os, time
from pathlib import Path
from datetime import datetime

sys.path.insert(0, r"D:\国金证券QMT交易端\bin.x64\Lib\site-packages")
import pandas as pd
from xtquant import xtdata

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "raw_akshare" / "financial"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# Financial tables available in QMT
TABLES = ['PershareIndex']  # Contains ROE, gross margin proxies
FIELDS_NEEDED = ['roe', 'gross_profit_ratio', 'total_operate_revenue_sq']


def main():
    print("=" * 55)
    print("QMT Financial Dumper")
    print("=" * 55)

    # Get all A-share codes
    codes = xtdata.get_stock_list_in_sector('沪深A股')
    print(f"Total codes: {len(codes)}")

    # Download financial data to local cache
    print("Downloading financial data (this may take a while)...")
    xtdata.download_financial_data(codes, TABLES)
    print("Download done. Fetching...")

    # Fetch per-code
    records = []
    failed = 0
    batch = 100

    for i, code in enumerate(codes):
        if i % batch == 0:
            print(f"  {i}/{len(codes)}...")
        try:
            # get_financial_data returns {stock: {table: DataFrame}}
            data = xtdata.get_financial_data(
                [code], TABLES, start_time='', end_time='',
                report_type='report_time'
            )
            if not data or code not in data:
                failed += 1
                continue

            stock_data = data[code]
            if 'PershareIndex' not in stock_data:
                failed += 1
                continue

            df = stock_data['PershareIndex']
            if df.empty:
                failed += 1
                continue

            # Take latest report period
            latest = df.iloc[-1]

            def safe_float(val):
                try:
                    v = float(val)
                    return v if not pd.isna(v) else 0.0
                except (ValueError, TypeError):
                    return 0.0

            records.append({
                'code': code.split('.')[0] if '.' in code else code,
                'report_date': str(latest.name) if hasattr(latest, 'name') else '',
                'gross_margin': round(safe_float(latest.get('grossProfitRatio', 0)), 4),
                'roe': round(safe_float(latest.get('roe', 0)), 4),
                'revenue_growth': round(safe_float(latest.get('totalOperatingRevenueSq', 0)), 4),
                'net_profit_growth': 0.0,  # Not in PershareIndex
                'debt_ratio': 0.0,
            })
            time.sleep(0.01)
        except Exception as e:
            failed += 1

    if records:
        df = pd.DataFrame(records)
        today = datetime.now().strftime("%Y%m%d")
        path = OUT_DIR / f"financial_{today}.parquet"
        df.to_parquet(path, index=False)
        print(f"\nSaved: {path}")
        print(f"OK: {len(records)}  Failed: {failed}")

        # Quick stats
        nonzero = (df['gross_margin'] != 0) | (df['roe'] != 0)
        print(f"Nonzero data: {nonzero.sum()}/{len(df)}")
    else:
        print("\n[WARN] No records fetched. QMT may not have PershareIndex data.")


if __name__ == "__main__":
    main()
