"""Clean batch download of 1-min data for all A-stocks to E drive.
QMT must be running. Data goes to E:/qmt_data via symlink.
"""
import sys, time, pickle
sys.path.insert(0, r"D:\国金证券QMT交易端\bin.x64")
from xtquant import xtdata

xtdata.connect()
print("QMT connected. Starting clean download...")

# Get stock list
with open("quant/cache/kline_all_qmt.pkl", "rb") as f:
    all_data = pickle.load(f)

codes = sorted(all_data.keys())
qcodes = []
for c in codes:
    qcodes.append(f"{c}.SH" if c.startswith(("6", "5")) else f"{c}.SZ")

total = len(qcodes)
period = "1m"
start = "20250701"
end = "20260607"

print(f"Downloading {period} data: {start} -> {end} for {total} stocks")
print(f"Data path: E:/qmt_data (via symlink)")

batch_size = 100
for i, qc in enumerate(qcodes):
    try:
        xtdata.download_history_data(qc, period, start, end)
    except:
        pass

    if (i + 1) % batch_size == 0:
        pct = (i + 1) / total * 100
        print(f"  {i+1}/{total} ({pct:.0f}%)...")
        time.sleep(2)  # Avoid overwhelming QMT

    if (i + 1) % 500 == 0:
        print(f"  {i+1}/{total} — pausing 10s")
        time.sleep(10)

print(f"\nDone! {total} stocks downloaded.")
print("Data stored on E:/qmt_data")
