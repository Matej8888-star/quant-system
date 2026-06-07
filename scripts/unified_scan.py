"""Unified daily scan — VCP + Dragon, saves to results/scan_latest.json for UI."""
import sys, pickle, json
from pathlib import Path
from datetime import datetime
import numpy as np

PROJECT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT))


def load_data():
    cache = PROJECT / "quant" / "cache" / "kline_all_qmt.pkl"
    if not cache.exists():
        cache = PROJECT / "quant" / "cache" / "kline_all_bs.pkl"
    if not cache.exists():
        return {}, {}
    data = pickle.load(open(cache, 'rb'))
    meta_path = PROJECT / "quant" / "cache" / "stock_meta.pkl"
    meta = pickle.load(open(meta_path, 'rb')) if meta_path.exists() else {}
    return data, meta


def scan_vcp(data, meta, cfg, lookback=60):
    from stock_monitor.strategy.vcp import detect_vcp
    signals = []
    for code, df in data.items():
        if len(df) < 150:
            continue
        df2 = df.tail(300).reset_index(drop=True)
        n = len(df2)
        best = None
        step_start = max(150, n - lookback)
        for i in range(step_start, n, 10):
            sub = df2.iloc[:i+1]
            try:
                r = detect_vcp(sub, cfg)
                if r and r.get('score', 0) >= 30 and r.get('contractions', 0) >= 2:
                    if r.get('cup_drop', 0) < 0.20 or r.get('vol_decline', 0) < 0.25:
                        continue
                    ep = r['entry_price']
                    m = meta.get(code, {})
                    fv = m.get('float_volume', 0)
                    mcap = float(ep * fv / 1e8) if fv > 0 else 0
                    if mcap < 20 or mcap > 500:
                        continue
                    cur = float(df2['close'].values[-1])
                    cup_low = r.get('cup_low', ep * 0.7)
                    if cur > ep * 1.05 or cur < cup_low * 0.95:
                        continue
                    r['code'] = code
                    r['name'] = str(m.get('name', ''))
                    r['sector'] = str(m.get('sector', ''))
                    r['market_cap'] = round(mcap, 1)
                    r['entry_price'] = round(ep, 2)
                    if best is None or i > best.get('_idx', 0):
                        r['_idx'] = i
                        best = r
            except Exception:
                pass
        if best:
            del best['_idx']
            signals.append(best)
    signals.sort(key=lambda x: x['score'], reverse=True)
    return signals


def scan_dragon(data, meta, cfg, lookback=60):
    from stock_monitor.strategy.retreat import detect_retreat_signal
    signals = []
    for code, df in data.items():
        if len(df) < 150:
            continue
        df2 = df.tail(300).reset_index(drop=True)
        n = len(df2)
        best = None
        step_start = max(150, n - lookback)
        for i in range(step_start, n, 10):
            sub = df2.iloc[:i+1]
            try:
                r = detect_retreat_signal(sub, cfg)
                if r and r.get('score', 0) >= 70:
                    ep = r['entry_price']
                    m = meta.get(code, {})
                    fv = m.get('float_volume', 0)
                    mcap = float(ep * fv / 1e8) if fv > 0 else 0
                    cur = float(df2['close'].values[-1])
                    if mcap < 10 or cur > ep * 1.12 or cur < ep * 0.82:
                        continue
                    r['code'] = code
                    r['name'] = str(m.get('name', ''))
                    r['sector'] = str(m.get('sector', ''))
                    r['market_cap'] = round(mcap, 1)
                    r['entry_price'] = round(ep, 2)
                    if best is None or i > best.get('_idx', 0):
                        r['_idx'] = i
                        best = r
            except Exception:
                pass
        if best:
            del best['_idx']
            signals.append(best)
    signals.sort(key=lambda x: x['score'], reverse=True)
    return signals


if __name__ == "__main__":
    t0 = datetime.now()
    print(f"[{t0:%H:%M:%S}] Loading data...")
    data, meta = load_data()
    print(f"  {len(data)} stocks, {len(meta)} meta entries")

    from stock_monitor.strategy.vcp import VCPConfig
    from stock_monitor.strategy.retreat import RetreatConfig

    vcp_cfg = VCPConfig(min_price=3.0, min_avg_volume=300000)
    dragon_cfg = RetreatConfig(min_score_filter=70)

    print(f"[{datetime.now():%H:%M:%S}] Scanning VCP...")
    vcp = scan_vcp(data, meta, vcp_cfg)

    print(f"[{datetime.now():%H:%M:%S}] Scanning Dragon...")
    dragon = scan_dragon(data, meta, dragon_cfg)

    # Stock name corrections
    NAME_FIX = {
        "301112": "信安世纪",
        # add more as discovered
    }

    def fix_name(code, name):
        if code in NAME_FIX:
            return NAME_FIX[code]
        return name

    # Build output format matching what UI expects
    vcp_out = []
    for s in vcp:
        code = s["code"]
        cup_drop = s.get("cup_drop", 0)
        vol_dec = s.get("vol_decline", 0)
        # cup_drop and vol_decline are already percentages (e.g. 43.5, 30.5), NOT fractions
        vcp_out.append({
            "code": code, "name": fix_name(code, s["name"]),
            "score": round(s["score"], 0),
            "entry_price": s["entry_price"], "sector": s.get("sector", ""),
            "market_cap": s.get("market_cap", 0),
            "contr": s.get("contractions", 0),
            "cup": round(cup_drop, 1) if cup_drop < 1 else round(cup_drop, 1),
            "vol_dec": round(vol_dec, 1) if vol_dec < 1 else round(vol_dec, 1),
        })

    dragon_out = []
    for s in dragon:
        code = s["code"]
        limit_up = s.get("limit_up", {})
        pullback = s.get("pullback", {})
        entry = s["entry_price"]
        stop = pullback.get("stop_loss", s.get("stop_loss", entry * 0.95))
        # T1/T2 based on stop (user-requested formula)
        t1 = round(stop * 1.1, 2)
        t2 = round(stop * 1.2, 2)
        dragon_out.append({
            "code": code, "name": fix_name(code, s["name"]),
            "score": round(s["score"], 0),
            "entry_price": entry,
            "stop": round(stop, 2),
            "t1": t1,
            "t2": t2,
            "sector": s.get("sector", ""), "market_cap": s.get("market_cap", 0),
            "lu_date": str(limit_up.get("limit_up_date", ""))[:10] if limit_up.get("limit_up_date") else "",
            "lu_gain": limit_up.get("limit_up_gain", ""),
            "pb_pct": round(pullback.get("pullback_pct", 0), 1),
            "vol_shrink": round(pullback.get("vol_shrink_ratio", 0) * 100, 1),
        })

    output = {
        "vcp": vcp_out,
        "retreat": dragon_out,
        "scan_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total_scanned": len(data),
    }

    out_path = PROJECT / "results" / "scan_latest.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    json.dump(output, open(out_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=2, default=str)

    # ── Save history CSV ──
    history_file = PROJECT / "results" / "signal_history.csv"
    history_file.parent.mkdir(parents=True, exist_ok=True)
    import pandas as pd
    hrows = []
    for s in dragon_out:
        hrows.append({'scan_time': output['scan_time'], 'code': s['code'], 'name': s['name'],
                      'strategy': '龙回潮', 'score': s['score'], 'entry': s['entry_price'],
                      'stop': s.get('stop',0), 't1': s.get('t1',0), 't2': s.get('t2',0),
                      'sector': s.get('sector',''), 'market_cap': s.get('market_cap',0)})
    for s in vcp_out:
        hrows.append({'scan_time': output['scan_time'], 'code': s['code'], 'name': s['name'],
                      'strategy': 'VCP', 'score': s['score'], 'entry': s['entry_price'],
                      'stop': s.get('stop', s.get('entry_price',0)*0.94), 't1': 0, 't2': 0,
                      'sector': s.get('sector',''), 'market_cap': s.get('market_cap',0),
                      'cup': s.get('cup',''), 'vol_dec': s.get('vol_dec','')})
    hdf = pd.DataFrame(hrows)
    if history_file.exists():
        hdf.to_csv(history_file, mode='a', header=False, index=False, encoding='utf-8-sig')
    else:
        hdf.to_csv(history_file, index=False, encoding='utf-8-sig')

    elapsed = (datetime.now() - t0).total_seconds()
    print(f"\n  VCP: {len(vcp_out)} signals")
    print(f"  Dragon: {len(dragon_out)} signals")
    print(f"  Saved to {out_path}")
    print(f"  History saved to {history_file} ({len(hrows)} records)")
    print(f"  Time: {elapsed:.0f}s")

    # Print summary
    for label, sigs in [("VCP", vcp_out), ("Dragon", dragon_out)]:
        if sigs:
            print(f"\n{'='*60}")
            print(f"{label} SIGNALS:")
            print(f"{'='*60}")
            for s in sigs:
                print(f"  {s['code']} {s['name']:<8} Score:{s['score']:>4.0f} Entry:{s['entry_price']:>8.2f}")
