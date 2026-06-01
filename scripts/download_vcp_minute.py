"""Download 5-minute data for VCP signal stocks only — lightweight daily update."""
import sys
sys.path.insert(0, r"D:\国金证券QMT交易端\bin.x64")

from xtquant import xtdata
from datetime import datetime, timedelta
import time, json
from pathlib import Path

PROJECT = Path(__file__).parent.parent


def download_for_codes(codes: list[str], period: str = "5m", months: int = 6):
    """Download minute data for specific codes. Much faster than full market."""
    xtdata.connect()
    end = datetime.now()
    start = end - timedelta(days=int(months * 30.5))
    start_str = start.strftime("%Y%m%d")
    end_str = end.strftime("%Y%m%d")

    # Convert to QMT format
    qcodes = []
    for c in codes:
        c = c.split(".")[0] if "." in c else c
        suffix = ".SH" if c.startswith(("6", "5")) else ".SZ"
        qcodes.append(f"{c}{suffix}")

    print(f"Downloading {period} data: {start_str} -> {end_str} for {len(qcodes)} stocks")

    for i, qc in enumerate(qcodes):
        try:
            xtdata.download_history_data(qc, period, start_str, end_str)
        except Exception:
            pass

        if (i + 1) % 20 == 0:
            print(f"  {i+1}/{len(qcodes)}...")
            time.sleep(1)

    print(f"  Done. {len(qcodes)} stocks downloaded.")
    return True


def get_vcp_signal_codes():
    """Get codes from latest VCP scan result."""
    scan_dir = PROJECT / "results" / "vcp"
    if not scan_dir.exists():
        return []

    scans = sorted(scan_dir.glob("scan_*.json"), reverse=True)
    if not scans:
        return []

    with open(scans[0], encoding='utf-8') as f:
        signals = json.load(f)

    return [s['code'] for s in signals]


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--codes", nargs="*", help="Stock codes to download")
    ap.add_argument("--period", default="5m", choices=["1m", "5m"])
    ap.add_argument("--months", type=int, default=6)
    ap.add_argument("--from-scan", action="store_true", help="Download for latest VCP scan codes")
    ap.add_argument("--from-positions", action="store_true", help="Download for active VCP positions")
    args = ap.parse_args()

    codes = args.codes or []

    if args.from_scan:
        scan_codes = get_vcp_signal_codes()
        codes.extend(scan_codes)
        print(f"VCP scan codes: {scan_codes}")

    if args.from_positions:
        try:
            from stock_monitor.strategy.vcp_tracker import VCPTracker
            tracker = VCPTracker()
            pos_codes = tracker.get_active_codes()
            codes.extend(pos_codes)
            print(f"Active position codes: {pos_codes}")
        except Exception:
            pass

    if not codes:
        print("No codes specified. Use --codes, --from-scan, or --from-positions")
        print("Example: python download_vcp_minute.py --from-scan")
        sys.exit(1)

    # Deduplicate
    codes = list(set(codes))
    download_for_codes(codes, period=args.period, months=args.months)
