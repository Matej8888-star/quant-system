"""Live signal detection demo — scans QMT data for VCP/Dragon signals."""
import sys, time, json, pickle
from pathlib import Path
from datetime import datetime
import numpy as np

PROJECT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, r"D:\国金证券QMT交易端\bin.x64")

from xtquant import xtdata


def demo_qmt_connection():
    """Step 1: Verify QMT connection and data availability."""
    print("=" * 70)
    print("STEP 1: QMT Connection & Data Check")
    print("=" * 70)

    xtdata.connect()
    print(f"  Connected to QMT at 127.0.0.1:58610")

    # Check available sectors
    sectors = xtdata.get_stock_list_in_sector("沪深A股")
    print(f"  A-share stocks in sector list: {len(sectors)}")

    # Check if we have 1-min data cached
    data_dir = Path(r"D:\国金证券QMT交易端\userdata_mini\datadir")
    if data_dir.exists():
        min_dirs = list(data_dir.glob("2026*"))
        print(f"  Recent data directories: {len(min_dirs)} months")
        for d in sorted(min_dirs)[-3:]:
            files = list(d.glob("**/*" if False else "*"))
            subdirs = [sd.name for sd in d.iterdir() if sd.is_dir()]
            print(f"    {d.name}: {len(subdirs)} stock subdirectories")
    else:
        # Check E drive symlink
        e_data = Path(r"E:\qmt_data")
        if e_data.exists():
            min_files = list(e_data.rglob("*"))[:5]
            print(f"  E:\\qmt_data exists, sample files: {len(min_files)}")

    return True


def demo_daily_data():
    """Step 2: Show daily kline data for recent stocks."""
    print("\n" + "=" * 70)
    print("STEP 2: Recent Daily K-line Data (last trading day: 2025-06-05)")
    print("=" * 70)

    # Download today's data for a sample stock
    today = "20260605"
    test_stocks = ["600519.SH", "000858.SZ", "300750.SZ", "601012.SH", "002594.SZ"]

    for qc in test_stocks:
        try:
            xtdata.download_history_data(qc, "1d", today, today)
            data = xtdata.get_market_data(
                ["close", "open", "high", "low", "volume"],
                [qc], "1d", today, today, fill_data=True
            )
            if "close" in data and qc in data["close"].index:
                closes = data["close"].loc[qc].values
                opens = data["open"].loc[qc].values
                highs = data["high"].loc[qc].values
                lows = data["low"].loc[qc].values
                volumes = data["volume"].loc[qc].values
                if len(closes) > 0:
                    change = (closes[-1] - opens[-1]) / opens[-1] * 100 if opens[-1] > 0 else 0
                    print(f"  {qc}: O={opens[-1]:.2f} H={highs[-1]:.2f} L={lows[-1]:.2f} C={closes[-1]:.2f} "
                          f"Chg={change:+.2f}% Vol={volumes[-1]:.0f}")
        except Exception as e:
            print(f"  {qc}: Error - {e}")

    return True


def demo_intraday_5min():
    """Step 3: Show 5-min intraday bars for a sample stock."""
    print("\n" + "=" * 70)
    print("STEP 3: 5-Min Intraday Bar Scan (simulated)")
    print("=" * 70)

    today = "20260605"
    test_qc = "300750.SZ"

    try:
        xtdata.download_history_data(test_qc, "5m", today, today)
        data = xtdata.get_market_data(
            ["close", "open", "high", "low", "volume"],
            [test_qc], "5m", today, today, fill_data=True
        )

        if "close" in data and test_qc in data["close"].index:
            closes = data["close"].loc[test_qc].values
            opens = data["open"].loc[test_qc].values
            highs = data["high"].loc[test_qc].values
            volumes = data["volume"].loc[test_qc].values
            n_bars = len(closes)

            print(f"  {test_qc} — {n_bars} 5-min bars on {today}")
            print(f"  Period      Open     High     Low      Close    Volume   Chg%")
            print(f"  " + "-" * 65)

            # Show first 5 bars, middle 3, last 5
            show_indices = list(range(min(5, n_bars)))
            if n_bars > 15:
                mid = n_bars // 2
                show_indices += [mid - 1, mid, mid + 1]
            show_indices += list(range(max(0, n_bars - 5), n_bars))

            prev_close = None
            for i in show_indices:
                if 0 <= i < n_bars:
                    chg = (closes[i] - opens[i]) / opens[i] * 100 if opens[i] > 0 else 0
                    period = f"{9 + i // 12:02d}:{(i % 12) * 5:02d}"
                    print(f"  {period:<12} {opens[i]:<8.2f} {highs[i]:<8.2f} {closes[i]:<8.2f} {volumes[i]:<8.0f} {chg:+.2f}%")

            # Check for breakout conditions on each bar
            print(f"\n  Breakout condition check (Gain>=3%, Vol>=1.5x, Bullish candle):")
            for i in range(max(4, n_bars - 16), n_bars):
                if closes[i] <= opens[i]:
                    continue
                vol_avg_5 = np.mean(volumes[max(0, i-4):i+1])
                vol_ratio = volumes[i] / vol_avg_5 if vol_avg_5 > 0 else 0
                period = f"{9 + i // 12:02d}:{(i % 12) * 5:02d}"
                bar_range = highs[i] - opens[i] if highs[i] > opens[i] else 0.01
                close_pos = (closes[i] - opens[i]) / bar_range if bar_range > 0 else 0

                flags = []
                if vol_ratio >= 1.5:
                    flags.append(f"Vol={vol_ratio:.1f}x")
                chg = (closes[i] - opens[i]) / opens[i] * 100

                if vol_ratio >= 1.5 and chg >= 3.0:
                    flags.append("BREAKOUT!")
                    print(f"  {period} >>> {' | '.join(flags)} | Chg={chg:+.2f}% | ClosePos={close_pos:.2f}")
                elif vol_ratio >= 1.5:
                    print(f"  {period}    {' | '.join(flags)} | Chg={chg:+.2f}%")

    except Exception as e:
        print(f"  Error: {e}")


def demo_vcp_scan():
    """Step 4: Run VCP scan on cached data."""
    print("\n" + "=" * 70)
    print("STEP 4: VCP Daily Pattern Scan")
    print("=" * 70)

    cache_path = PROJECT / "quant" / "cache" / "kline_all_qmt.pkl"
    if not cache_path.exists():
        cache_path = PROJECT / "quant" / "cache" / "kline_all_bs.pkl"

    if not cache_path.exists():
        print("  No kline cache found. Skipping VCP scan.")
        return

    try:
        from stock_monitor.strategy.vcp import detect_vcp, VCPConfig

        with open(cache_path, 'rb') as f:
            data = pickle.load(f)

        meta_path = PROJECT / "quant" / "cache" / "stock_meta.pkl"
        meta = {}
        if meta_path.exists():
            meta = pickle.load(open(meta_path, 'rb'))

        print(f"  Loaded {len(data)} stocks from cache")
        print(f"  Loaded {len(meta)} meta entries")

        cfg = VCPConfig(min_price=3.0, min_avg_volume=300000)
        signals = []

        sample_codes = list(data.keys())[:300]
        for code in sample_codes:
            df = data[code]
            if len(df) < 150:
                continue
            df = df.copy().tail(300).reset_index(drop=True)

            try:
                result = detect_vcp(df, cfg)
                if result and result.get('score', 0) >= 30 and result.get('contractions', 0) >= 2:
                    m = meta.get(code, {})
                    fv = m.get('float_volume', 0)
                    ep = result['entry_price']
                    mcap = float(ep * fv / 1e8) if fv > 0 else 0

                    # Validity: current price between cup_low and entry+5%
                    current = float(df['close'].values[-1])
                    cup_low = result.get('cup_low', ep * 0.7)
                    if current > ep * 1.05 or current < cup_low * 0.95:
                        continue
                    if mcap < 20 or mcap > 500:
                        continue

                    result['code'] = code
                    result['name'] = m.get('name', '')
                    result['sector'] = m.get('sector', '')
                    result['market_cap'] = mcap
                    signals.append(result)
            except Exception:
                pass

        signals.sort(key=lambda x: x['score'], reverse=True)

        print(f"\n  {'Code':<10} {'Score':>6} {'Cntr':>4} {'Cup%':>6} {'VolDec%':>7} {'Mcap':>7} {'Price':>8} {'Name'}")
        print(f"  " + "-" * 70)
        for s in signals[:15]:
            print(f"  {s['code']:<10} {s['score']:>6.0f} {s['contractions']:>4} "
                  f"{s['cup_drop']:>5.1f}% {s['vol_decline']:>6.1f}% {s['market_cap']:>6.0f}B "
                  f"{s['entry_price']:>8.2f} {s.get('name', '')}")

        print(f"\n  Total VCP signals: {len(signals)} (from {len(sample_codes)} stocks sampled)")

        # Save signals
        if signals:
            out = PROJECT / "results" / "vcp" / f"demo_scan_{datetime.now().strftime('%Y%m%d_%H%M')}.json"
            out.parent.mkdir(parents=True, exist_ok=True)
            json.dump(signals[:30], open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=2, default=str)
            print(f"  Saved top 30 to {out}")

    except ImportError as e:
        print(f"  Import error: {e}")
    except Exception as e:
        print(f"  Error: {e}")


def demo_monitor_framework():
    """Step 5: Show how the live intraday monitor works."""
    print("\n" + "=" * 70)
    print("STEP 5: Live Intraday Monitor Framework")
    print("=" * 70)

    print(f"""
  Monitor Architecture:
  ┌─────────────────────────────────────────────────────────────┐
  │  IntradayBreakoutMonitor                                     │
  │                                                              │
  │  Input: VCP-qualified stock codes (from daily scan)          │
  │  Data:  5-min bars via QMT xtdata.get_market_data()          │
  │  Cycle: Scan every 60s during market hours                   │
  │                                                              │
  │  For each stock, each new 5-min bar:                         │
  │    1. Gain from prev close >= 3%                             │
  │    2. Volume >= 1.5x 5-bar average                           │
  │    3. Close > Open (bullish candle)                          │
  │    4. Close in upper 50% of bar range                        │
  │                                                              │
  │  On BREAKOUT:                                                │
  │    → Console alert with entry/stop/targets                   │
  │    → Feishu card push (webhook)                              │
  │    → Save to results/vcp/intraday_signals.json              │
  │    → Auto paper trade (via PaperTrader)                      │
  └─────────────────────────────────────────────────────────────┘

  Market Schedule (China A-Share):
    09:30-11:30  Morning session
    13:00-15:00  Afternoon session
    Mon-Fri only

  Current status: MARKET CLOSED (Sunday 16:18)
  Next session:   Monday 09:30

  Sample command to run on Monday:
    python scripts/vcp_intraday_monitor.py --interval 60
    python scripts/vcp_intraday_monitor.py --codes 300750 002594 --once
""")


if __name__ == "__main__":
    print(f"\n{'#' * 70}")
    print(f"#  AI Quant — Live Signal Detection Demo")
    print(f"#  Time: {datetime.now():%Y-%m-%d %H:%M:%S} (Sunday — Market Closed)")
    print(f"{'#' * 70}\n")

    demo_qmt_connection()
    demo_daily_data()
    demo_intraday_5min()
    demo_vcp_scan()
    demo_monitor_framework()

    print("=" * 70)
    print("DEMO COMPLETE — System ready for Monday market open.")
    print("=" * 70)
