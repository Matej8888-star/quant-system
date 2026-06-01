"""VCP daily scanner — fetch data, scan for VCP patterns, output ranked signals."""
import sys, pickle, json
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd

PROJECT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT))


def load_data(use_cache=True):
    """Load kline data from cache or fetch fresh."""
    cache_path = PROJECT / "quant" / "cache" / "kline_all_bs.pkl"
    if use_cache and cache_path.exists():
        with open(cache_path, 'rb') as f:
            return pickle.load(f)
    # Fallback to akshare
    from stock_monitor.data.akshare import AkshareSource
    src = AkshareSource()
    return src.fetch_all_kline()


def scan(use_cache=True, min_score=30):
    """Run VCP scan and return sorted signal list."""
    from stock_monitor.strategy.vcp import detect_vcp, VCPConfig

    data = load_data(use_cache)
    meta = pickle.load(open(PROJECT / "quant" / "cache" / "stock_meta.pkl", 'rb'))

    cfg = VCPConfig()
    signals = []

    for code, df in data.items():
        if len(df) < 150:
            continue
        df = df.copy()
        df['date'] = df['date'].astype(str)
        if len(df) < 150:
            continue

        m = meta.get(code, {})
        fv = m.get('float_volume', 0)

        # Only scan the last 200 bars for daily use
        df = df.tail(300).reset_index(drop=True)
        try:
            result = detect_vcp(df, cfg)
            if result and result['score'] >= min_score:
                # Apply standard filters
                if result['contractions'] < 2:
                    continue
                if result['cup_drop'] < 20:
                    continue
                if result['vol_decline'] < 25:
                    continue

                ep = result['entry_price']
                mcap = float(ep * fv / 1e8) if fv > 0 else 0
                if mcap < 20 or mcap > 500:
                    continue

                result['code'] = code
                result['name'] = m.get('name', '')
                result['sector'] = m.get('sector', '')
                result['market_cap'] = mcap
                result['scan_date'] = datetime.now().strftime("%Y-%m-%d %H:%M")
                signals.append(result)
        except Exception:
            pass

    signals.sort(key=lambda x: x['score'], reverse=True)
    return signals


def print_signals(signals, top_n=20):
    """Print signals in a readable table."""
    print(f"\n{'='*90}")
    print(f"VCP SCAN RESULTS — {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"{'='*90}")
    print(f"{'Code':<10} {'Name':<10} {'Score':>5} {'Cntr':>4} {'Cup%':>6} {'VolDec%':>7} {'Mcap':>7} {'Price':>8} {'Sector':<12}")
    print("-" * 90)
    for s in signals[:top_n]:
        print(f"{s['code']:<10} {s['name']:<10} {s['score']:>5} {s['contractions']:>4} "
              f"{s['cup_drop']:>5.1f}% {s['vol_decline']:>6.1f}% {s['market_cap']:>6.0f}B "
              f"{s['entry_price']:>8.2f} {s['sector']:<12}")

    if not signals:
        print("  (no signals found)")
    print(f"\nTotal: {len(signals)} signals")


def save_signals(signals):
    """Save signals to JSON for the dashboard."""
    out_dir = PROJECT / "results" / "vcp"
    out_dir.mkdir(parents=True, exist_ok=True)
    fname = f"scan_{datetime.now().strftime('%Y%m%d_%H%M')}.json"
    with open(out_dir / fname, 'w', encoding='utf-8') as f:
        json.dump(signals, f, ensure_ascii=False, indent=2, default=str)
    print(f"Saved to {out_dir / fname}")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-score", type=int, default=30, help="Minimum VCP score")
    ap.add_argument("--no-cache", action="store_true", help="Force fresh data fetch")
    ap.add_argument("--save", action="store_true", help="Save to JSON")
    ap.add_argument("--top", type=int, default=20, help="Number of signals to show")
    args = ap.parse_args()

    signals = scan(use_cache=not args.no_cache, min_score=args.min_score)
    print_signals(signals, top_n=args.top)
    if args.save:
        save_signals(signals)
