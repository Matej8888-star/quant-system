# -*- coding: utf-8 -*-
"""Daily Data Snapshot — dump QMT data to local Parquet.

Schedule: Windows Task Scheduler, daily at 8:30 AM.
Run: "D:/国金证券QMT交易端/bin.x64/python.exe" scripts/daily_snapshot.py
"""
import sys, os, csv, time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, r"D:\国金证券QMT交易端\bin.x64\Lib\site-packages")

LOG_DIR = ROOT / "logs" / "snapshot"
LOG_DIR.mkdir(parents=True, exist_ok=True)
today = datetime.now().strftime("%Y%m%d")
LOG_FILE = LOG_DIR / f"snapshot_{today}.log"

def log(msg):
    ts = datetime.now().strftime("%H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")

# ── Connect ──
log("Daily Snapshot starting...")

try:
    from xtquant import xtdata
    codes = xtdata.get_stock_list_in_sector('沪深A股')
    log(f"QMT connected: {len(codes)} stocks")
except Exception as e:
    log(f"QMT connection failed: {e}")
    log("Exiting gracefully.")
    sys.exit(0)

# ── 1. Stock Info ──
log("1/4 Stock info...")
info_path = ROOT / "data" / "raw_akshare" / "stock_info" / f"stock_info_{today}.csv"
with open(info_path, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["code","name","total_mv","float_mv"])
    for i, code in enumerate(codes):
        try:
            d = xtdata.get_instrument_detail(code)
            if d:
                w.writerow([
                    code.split(".")[0],
                    d.get("InstrumentName",""),
                    d.get("TotalVolume",0),
                    d.get("FloatVolume",0),
                ])
        except: pass
    log(f"  Saved: {info_path}")

# ── 2. Financial ──
log("2/4 Financial...")
fin_path = ROOT / "data" / "raw_akshare" / "financial" / f"financial_{today}.csv"
# Incremental: only if not already done today
if not fin_path.exists():
    with open(fin_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["code","report_date","gross_margin","roe","revenue_growth","net_profit_growth","debt_ratio"])
        for i, code in enumerate(codes[:500]):  # Sample 500 for speed
            try:
                data = xtdata.get_financial_data([code], ['PershareIndex'],
                                                  start_time='', end_time='', report_type='report_time')
                if not data or code not in data or 'PershareIndex' not in data[code]:
                    continue
                df = data[code]['PershareIndex']
                if df.empty: continue
                r = df.iloc[-1]
                def sf(v): return round(float(v)/100, 4) if v and v!=0 else 0.0
                w.writerow([code.split(".")[0], str(r.get('m_anntime','')),
                           sf(r.get('sales_gross_profit',0)), sf(r.get('net_roe',0)),
                           sf(r.get('inc_revenue_rate',0)), sf(r.get('inc_net_profit_rate',0)),
                           sf(r.get('gear_ratio',0))])
                time.sleep(0.01)
            except: pass
    log(f"  Saved: {fin_path}")

# ── 3. Sentiment ──
log("3/4 Sentiment...")
sent_path = ROOT / "data" / "raw_akshare" / f"sentiment_{today}.csv"
try:
    ticks = xtdata.get_full_tick(codes[:500])
    lu = sum(1 for t in ticks.values() if t.get('changePct', 0) >= 9.5)
    ld = sum(1 for t in ticks.values() if t.get('changePct', 0) <= -9.5)
    with open(sent_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["date","limit_up","limit_down","ratio"])
        ratio = lu / max(ld, 1)
        w.writerow([today, lu, ld, round(ratio, 2)])
    log(f"  Saved: {sent_path} | LU={lu} LD={ld}")
except Exception as e:
    log(f"  Sentiment failed: {e}")

# ── 4. Sector ──
log("4/4 Sector data...")
sector_path = ROOT / "data" / "raw_akshare" / f"sector_{today}.csv"
try:
    sectors = xtdata.get_sector_list()
    with open(sector_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["sector","code"])
        for sec in sectors[:50]:  # Limit for speed
            stocks = xtdata.get_stock_list_in_sector(sec)
            for s in stocks:
                w.writerow([sec, s.split(".")[0]])
    log(f"  Saved: {sector_path} | {len(sectors)} sectors")
except Exception as e:
    log(f"  Sector failed: {e}")

log("Daily Snapshot complete.")
