"""Track VCP signal performance since signal date using QMT data."""
import sys; sys.path.insert(0, r"D:\国金证券QMT交易端\bin.x64")
from xtquant import xtdata
import numpy as np

xtdata.connect()

signals = [
    ("002583", 11.46, "2026-03-02", 93, 4),
    ("002366", 7.60,  "2026-05-15", 74, 3),
    ("300432", 18.68, "2026-03-16", 66, 2),
    ("002261", 35.83, "2026-03-02", 64, 2),
    ("300300", 14.20, "2026-03-30", 59, 2),
]

print(f"{'Code':<10} {'Signal@':>8} {'Curr@':>8} {'Chg%':>7} {'Hi%':>7} {'Lo%':>7} {'Score':>5} {'Ctr':>4} {'Status'}")
print("-" * 80)
for code, sig_px, sig_date, score, cntr in signals:
    qc = f"{code}.SH" if code.startswith(("6","5")) else f"{code}.SZ"
    # Download daily data first, then fetch
    xtdata.download_history_data(qc, "1d", sig_date, "20260601")
    data = xtdata.get_market_data(
        ["close","high","low"], [qc], "1d", "20260501", "20260601", fill_data=True
    )
    if data is None or "close" not in data:
        print(f"{code:<10} {'--':>8} {'--':>8} {'--':>7} {'--':>7} {'--':>7} {score:>5} {cntr:>4} NO DATA")
        continue

    curr = float(data["close"].values[-1,-1])
    chg = (curr - sig_px) / sig_px * 100
    high_since = float(np.max(data["high"].values))
    low_since = float(np.min(data["low"].values))
    hi_pct = (high_since - sig_px) / sig_px * 100
    lo_pct = (low_since - sig_px) / sig_px * 100

    # T1/T2 triggers
    t1_hit = high_since >= sig_px * 1.08
    t2_hit = high_since >= sig_px * 1.25
    stopped = low_since <= sig_px * 0.92
    status = []
    if t2_hit: status.append("T2+25% HIT")
    elif t1_hit: status.append("T1+8% HIT")
    if stopped: status.append("STOP RISK")
    if not status: status.append("holding")

    print(f"{code:<10} {sig_px:>8.2f} {curr:>8.2f} {chg:>+6.2f}% {hi_pct:>+6.2f}% {lo_pct:>+6.2f}% {score:>5} {cntr:>4} {' | '.join(status)}")
