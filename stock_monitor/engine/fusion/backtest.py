"""V1.0.0 融合引擎 — T+1回测模块."""
import numpy as np
from stock_monitor.engine.fusion.scanner import run_fusion_scan


def run_fusion_backtest(data: dict, cfg=None) -> dict:
    """T+1融合回测：按日期遍历，每日持仓管理+信号执行.

    Returns: {trades, equity, metrics, daily_stats}
    """
    if cfg is None:
        from stock_monitor.engine.fusion.config import DEFAULT_CONFIG as cfg
    from stock_monitor.engine.fusion.scorer import score_main_wave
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
