"""Quick VCP/Dragon scan directly from QMT daily data — 500-bar fetch."""
import sys, json, time, pickle, random
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd

PROJECT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, r"D:\国金证券QMT交易端\bin.x64")

from xtquant import xtdata


def fetch_daily_kline(code: str, days: int = 500):
    """Fetch daily kline as DataFrame from QMT."""
    qc = code + (".SH" if code.startswith(("6", "5")) else ".SZ")
    try:
        data = xtdata.get_market_data(
            ["close", "open", "high", "low", "volume"],
            [qc], "1d", "", "", count=days, fill_data=True
        )
        if "close" not in data or qc not in data["close"].index:
            return None

        closes = data["close"].loc[qc].values
        opens = data["open"].loc[qc].values
        highs = data["high"].loc[qc].values
        lows = data["low"].loc[qc].values
        volumes = data["volume"].loc[qc].values

        df = pd.DataFrame({
            "date": range(len(closes)),
            "open": opens, "high": highs, "low": lows, "close": closes, "volume": volumes,
        })
        df = df.dropna()
        if len(df) < 150:
            return None
        return df
    except Exception:
        return None


def scan_vcp(codes, cfg, meta):
    from stock_monitor.strategy.vcp import detect_vcp

    signals = []
    for i, code in enumerate(codes):
        if (i + 1) % 100 == 0:
            print(f"  VCP: {i+1}/{len(codes)}... found {len(signals)}")

        df = fetch_daily_kline(code)
        if df is None:
            continue

        try:
            result = detect_vcp(df, cfg)
            if not result or result.get('score', 0) < 30:
                continue
            if result.get('contractions', 0) < 2:
                continue
            if result.get('cup_drop', 100) < 20:
                continue
            if result.get('vol_decline', 100) < 25:
                continue

            ep = result['entry_price']
            m = meta.get(code, {})
            fv = m.get('float_volume', 0)
            mcap = float(ep * fv / 1e8) if fv > 0 else 0
            if mcap < 20 or mcap > 500:
                continue

            current = float(df['close'].values[-1])
            cup_low = result.get('cup_low', ep * 0.7)
            if current > ep * 1.05 or current < cup_low * 0.95:
                continue

            result['code'] = code
            result['name'] = m.get('name', '')
            result['sector'] = m.get('sector', '')
            result['market_cap'] = mcap
            signals.append(result)
        except Exception:
            pass

    return signals


def scan_dragon(codes, cfg, meta):
    from stock_monitor.strategy.retreat import detect_retreat_signal

    signals = []
    for i, code in enumerate(codes):
        if (i + 1) % 100 == 0:
            print(f"  Dragon: {i+1}/{len(codes)}... found {len(signals)}")

        df = fetch_daily_kline(code)
        if df is None:
            continue

        try:
            result = detect_retreat_signal(df, cfg)
            if not result or result.get('score', 0) < 70:
                continue

            ep = result['entry_price']
            m = meta.get(code, {})
            fv = m.get('float_volume', 0)
            mcap = float(ep * fv / 1e8) if fv > 0 else 0
            if mcap < 10:
                continue

            current = float(df['close'].values[-1])
            if current > ep * 1.12:
                continue

            result['code'] = code
            result['name'] = m.get('name', '')
            result['sector'] = m.get('sector', '')
            result['market_cap'] = mcap
            signals.append(result)
        except Exception:
            pass

    return signals


if __name__ == "__main__":
    xtdata.connect()
    t0 = datetime.now()
    print(f"QMT connected. Time: {t0:%Y-%m-%d %H:%M:%S}\n")

    # Load meta
    meta_path = Path("quant/cache/stock_meta.pkl")
    meta = pickle.load(open(meta_path, 'rb')) if meta_path.exists() else {}
    print(f"Meta: {len(meta)} entries")

    # Get A-stocks
    all_raw = xtdata.get_stock_list_in_sector("沪深A股")
    all_codes = [c.split(".")[0] for c in all_raw if "." in c and not c.split(".")[0].startswith(("8", "9"))]
    print(f"A-stocks: {len(all_codes)}")

    # Sample
    random.seed(42)
    sample = random.sample(all_codes, min(800, len(all_codes)))
    print(f"Sample: {len(sample)} stocks (500-bar fetch)\n")

    # VCP
    print("=" * 70)
    print("VCP SCAN (500 bars)")
    print("=" * 70)
    from stock_monitor.strategy.vcp import VCPConfig
    vcp_cfg = VCPConfig(min_price=3.0, min_avg_volume=300000)
    vcp_signals = scan_vcp(sample, vcp_cfg, meta)
    vcp_signals.sort(key=lambda x: x['score'], reverse=True)

    if vcp_signals:
        print(f"\n  {'Code':<10} {'Score':>6} {'Cntr':>4} {'Cup%':>6} {'VolDec%':>7} {'Mcap':>7} {'Price':>8} {'Name'}")
        print("  " + "-" * 70)
        for s in vcp_signals[:20]:
            print(f"  {s['code']:<10} {s['score']:>6.0f} {s['contractions']:>4} "
                  f"{s['cup_drop']*100:>5.1f}% {s['vol_decline']*100:>6.1f}% {s['market_cap']:>6.0f}B "
                  f"{s['entry_price']:>8.2f} {s.get('name', '')}")
    print(f"\n  VCP signals: {len(vcp_signals)}")

    # Dragon
    print("\n" + "=" * 70)
    print("DRAGON SCAN (500 bars)")
    print("=" * 70)
    from stock_monitor.strategy.retreat import RetreatConfig
    dragon_cfg = RetreatConfig(min_score_filter=70)
    dragon_signals = scan_dragon(sample, dragon_cfg, meta)
    dragon_signals.sort(key=lambda x: x['score'], reverse=True)

    if dragon_signals:
        print(f"\n  {'Code':<10} {'Score':>6} {'Entry':>8} {'Stop':>8} {'Name'}")
        print("  " + "-" * 50)
        for s in dragon_signals[:20]:
            print(f"  {s['code']:<10} {s['score']:>6.0f} {s['entry_price']:>8.2f} "
                  f"{s.get('stop_loss', 0):>8.2f} {s.get('name', '')}")
    print(f"\n  Dragon signals: {len(dragon_signals)}")

    # Save
    if vcp_signals or dragon_signals:
        out = PROJECT / "results" / "vcp" / f"qmt_scan_{datetime.now().strftime('%Y%m%d_%H%M')}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        payload = {"vcp": vcp_signals[:30], "dragon": dragon_signals[:30],
                    "scan_time": str(datetime.now()), "total_scanned": len(sample)}
        json.dump(payload, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=2, default=str)
        print(f"\n  Saved to {out}")

    elapsed = (datetime.now() - t0).total_seconds()
    print(f"\n{'='*70}")
    print(f"SCAN COMPLETE: {len(vcp_signals)} VCP + {len(dragon_signals)} Dragon signals")
    print(f"Scanned {len(sample)} stocks in {elapsed:.0f}s")
    print(f"{'='*70}")
