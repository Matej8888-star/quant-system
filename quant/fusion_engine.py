"""V1.0.0 融合引擎 — 五层信号集成：情绪→评分→援军→盘中→资金."""
import numpy as np
import pandas as pd
from datetime import datetime

def run_fusion_scan(data: dict[str, pd.DataFrame], cfg=None) -> pd.DataFrame:
    """全市场融合扫描：主升浪≥60分 + 援军≥3星 → 输出信号列表.

    Args:
        data: {code: DataFrame} from QMT.
        cfg: FusionConfig.

    Returns: DataFrame of fusion signals sorted by strength.
    """
    if cfg is None:
        from quant.fusion_config import DEFAULT_CONFIG as cfg
    from quant.fusion_scorer import score_main_wave
    from quant.fusion_retreat import check_retreat_signal

    signals = []
    for code, df in data.items():
        if df is None or len(df) < 120:
            continue

        # Layer 1: Filter (market cap, ST, etc.) — done externally
        # Layer 2: Main wave scoring
        score = score_main_wave(df, cfg)
        if score["total"] < cfg.main_wave_buy_threshold:
            continue

        # Layer 3: Retreat signal
        retreat = check_retreat_signal(df, score, cfg)
        if not retreat["triggered"]:
            continue

        # Layer 4: Intraday confirm (simplified — use last bar)
        close = df["close"].values[-1]
        ma5 = np.mean(df["close"].values[-5:])
        intraday_ok = close > ma5

        # Layer 5: Position sizing
        met = retreat["core_met"] + retreat["extra_met"]
        if met >= 8:
            layers, pos_pct = 5, cfg.fusion_5star_pos
        elif met >= 6:
            layers, pos_pct = 4, cfg.fusion_4star_pos
        elif met >= 5:
            layers, pos_pct = 3, cfg.fusion_3star_pos
        else:
            continue

        signals.append({
            "code": code,
            "name": str(df["name"].iloc[-1]) if "name" in df.columns else "",
            "score_total": score["total"],
            "score_stage": score["stage"],
            "retreat_strength": retreat["signal_strength"],
            "layers": layers,
            "pos_pct": pos_pct,
            "entry_price": retreat["entry_price"],
            "stop_loss": retreat["stop_loss"],
            "target": retreat["target"],
            "score_detail": score,
            "retreat_detail": retreat,
            "intraday_ok": intraday_ok,
        })

    df_sig = pd.DataFrame(signals)
    if not df_sig.empty:
        df_sig["_sort"] = df_sig["layers"] * 100 + df_sig["score_total"]
        df_sig = df_sig.sort_values("_sort", ascending=False).drop(columns=["_sort"])
    return df_sig


def run_fusion_backtest(data: dict, cfg=None) -> dict:
    """T+1融合回测：按日期遍历，每日持仓管理+信号执行.

    Returns: {trades, equity, metrics, daily_stats}
    """
    if cfg is None:
        from quant.fusion_config import DEFAULT_CONFIG as cfg
    from quant.fusion_scorer import score_main_wave
    from quant.fusion_retreat import check_retreat_signal

    # Collect all dates
    all_dates = set()
    for df in data.values():
        all_dates.update(df["date"].astype(str).values)
    all_dates = sorted(all_dates)

    # Filter date range
    all_dates = [d for d in all_dates if cfg.start_date.replace("-","") <= d[:8] <= cfg.end_date.replace("-","")]

    equity = [cfg.initial_capital]
    positions = {}  # {code: {entry_price, entry_date, pos_pct}}
    trades = []
    daily_stats = []

    for di, date in enumerate(all_dates):
        date_str = date[:8]
        cash = equity[-1] * (1 - sum(p["pos_pct"] for p in positions.values()))

        # ── Morning: Check exits ──
        to_sell = []
        for code, pos in list(positions.items()):
            df = data.get(code)
            if df is None: continue
            # Find today's row
            today_data = df[df["date"].astype(str).str[:8] == date_str]
            if today_data.empty: continue

            px = today_data["open"].values[0]
            pnl = (px - pos["entry_price"]) / pos["entry_price"]

            score = score_main_wave(
                df[df["date"].astype(str).str[:8] <= date_str].tail(120)
            )

            # Exit conditions
            sell = False; reason = ""
            if pnl <= cfg.stop_loss:
                sell = True; reason = "止损"
            elif pnl >= cfg.take_profit:
                sell = True; reason = "止盈"
            elif score["total"] < cfg.main_wave_sell_threshold:
                sell = True; reason = "评分跌破阈值"

            if sell:
                to_sell.append((code, px, pnl, reason))

        for code, px, pnl, reason in to_sell:
            pos = positions.pop(code)
            cost = (px * pos["pos_pct"] * cfg.initial_capital / pos["entry_price"]) * (cfg.commission_rate * 2 + cfg.stamp_tax)
            net_pnl = pnl * pos["pos_pct"] - cost / cfg.initial_capital
            equity.append(equity[-1] * (1 + net_pnl))
            trades.append({"code": code, "type": "sell", "date": date_str, "price": px,
                           "pnl_pct": round(pnl * 100, 2), "reason": reason})

        # ── Afternoon: Scan for entries (simplified: use EOD data) ──
        if len(positions) < cfg.max_positions and cash > cfg.initial_capital * 0.1:
            # Build snapshot of data up to today
            snapshot = {}
            for code, df in data.items():
                hist = df[df["date"].astype(str).str[:8] <= date_str].tail(120)
                if len(hist) >= 60:
                    snapshot[code] = hist

            sigs = run_fusion_scan(snapshot, cfg)
            new_entries = 0

            for _, sig in sigs.iterrows():
                code = sig["code"]
                if code in positions: continue
                if new_entries >= cfg.max_daily_orders: break

                pos_pct = sig["pos_pct"] / 100
                positions[code] = {"entry_price": sig["entry_price"], "entry_date": date_str,
                                   "pos_pct": pos_pct}
                trades.append({"code": code, "type": "buy", "date": date_str,
                               "price": sig["entry_price"], "pos_pct": pos_pct,
                               "score": sig["score_total"], "strength": sig["retreat_strength"]})
                new_entries += 1

        # ── Close remaining at end ──
        if di == len(all_dates) - 1:
            for code, pos in list(positions.items()):
                df = data.get(code)
                if df is None: continue
                px = df["close"].values[-1]
                pnl = (px - pos["entry_price"]) / pos["entry_price"]
                equity.append(equity[-1] * (1 + pnl * pos["pos_pct"]))
                trades.append({"code": code, "type": "sell", "date": date_str, "price": px,
                               "pnl_pct": round(pnl * 100, 2), "reason": "回测结束"})

    # ── Metrics ──
    eq = np.array(equity)
    total_ret = (eq[-1] - eq[0]) / eq[0] * 100
    running_max = np.maximum.accumulate(eq)
    max_dd = float(np.min((eq - running_max) / running_max * 100))
    sell_trades = [t for t in trades if t["type"] == "sell"]
    n_sells = len(sell_trades)
    wins = [t for t in sell_trades if t.get("pnl_pct", 0) > 0]
    wr = len(wins) / n_sells * 100 if n_sells > 0 else 0
    avg_win = np.mean([t["pnl_pct"] for t in wins]) if wins else 0
    avg_loss = np.mean([abs(t["pnl_pct"]) for t in sell_trades if t.get("pnl_pct", 0) <= 0]) if n_sells > len(wins) else 0
    sharpe = (eq[-1] / eq[0] - 1) / (np.std(np.diff(eq) / eq[:-1]) * np.sqrt(252)) if len(eq) > 252 else 0

    return {
        "trades": trades,
        "equity": [float(e) for e in equity],
        "total_ret": round(float(total_ret), 2),
        "max_dd": round(float(max_dd), 2),
        "win_rate": round(float(wr), 1),
        "n_trades": n_sells,
        "n_buys": len([t for t in trades if t["type"] == "buy"]),
        "avg_win": round(float(avg_win), 2),
        "avg_loss": round(float(avg_loss), 2),
        "sharpe": round(float(sharpe), 2),
        "annual_ret": round(float(total_ret / 5), 2),  # 5 years
    }
