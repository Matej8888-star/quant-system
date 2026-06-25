#!/usr/bin/env python3
"""Create placeholder financial Parquet files for Chokepoint link verification.

Run: python scripts/create_mock_financial.py
"""
import os, sys
from pathlib import Path
from datetime import datetime

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
FIN_DIR = ROOT / "data" / "raw_akshare" / "financial"
INFO_DIR = ROOT / "data" / "raw_akshare" / "stock_info"
FIN_DIR.mkdir(parents=True, exist_ok=True)
INFO_DIR.mkdir(parents=True, exist_ok=True)
today = datetime.now().strftime("%Y%m%d")

# 1. Get real codes from QMT data directory
qmt_dir = Path("E:/quant_data/raw/1d/")
if qmt_dir.exists():
    codes = sorted(set(
        f.split('_')[0] for f in os.listdir(qmt_dir)
        if f.endswith('_1d.csv')
    ))
else:
    codes = ['000001', '000651', '600519', '300750', '300985', '002971',
             '001337', '300346', '300497', '300552', '600897', '688117',
             '002046', '001400', '002194', '002941', '603280', '600803',
             '002864', '601900']

print(f"Generating placeholder data: {len(codes)} stocks")

# 2. Financial indicators (random per sector)
np.random.seed(42)
records = []
for code in codes:
    if code.startswith(('60', '00')):
        gm = np.random.uniform(0.15, 0.35)
        roe = np.random.uniform(0.08, 0.18)
        rg = np.random.uniform(-0.05, 0.25)
    else:
        gm = np.random.uniform(0.25, 0.55)
        roe = np.random.uniform(0.05, 0.25)
        rg = np.random.uniform(-0.10, 0.40)
    records.append({
        'code': str(code).zfill(6),
        'report_date': '2026-03-31',
        'gross_margin': round(gm, 4),
        'roe': round(roe, 4),
        'revenue_growth': round(rg, 4),
        'net_profit_growth': round(rg * np.random.uniform(0.8, 1.2), 4),
        'debt_ratio': round(np.random.uniform(0.30, 0.70), 4),
    })

df_fin = pd.DataFrame(records)
fin_path = FIN_DIR / f"financial_{today}.parquet"
df_fin.to_parquet(fin_path, index=False)
print(f"  Financial: {fin_path} ({len(df_fin)} records)")

# 3. Stock info (market cap per sector)
info_records = []
for code in codes:
    if code.startswith('60'):
        mv = np.random.uniform(50, 2000)
    elif code.startswith('00'):
        mv = np.random.uniform(20, 800)
    else:
        mv = np.random.uniform(10, 500)
    info_records.append({
        'code': str(code).zfill(6),
        'name': f'Stock_{code}',
        'price': round(np.random.uniform(5, 150), 2),
        'total_mv': round(mv, 2),
        'float_mv': round(mv * np.random.uniform(0.3, 0.8), 2),
        'industry': f'Industry_{np.random.randint(1, 10)}',
        'pe': round(np.random.uniform(10, 80), 2),
    })

df_info = pd.DataFrame(info_records)
info_path = INFO_DIR / f"stock_info_{today}.parquet"
df_info.to_parquet(info_path, index=False)
print(f"  Info: {info_path} ({len(df_info)} records)")

print("\n[MOCK] Placeholder data ready — link verification only!")
print("Replace with real data: python scripts/download_financial.py")
