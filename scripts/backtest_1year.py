#!/usr/bin/env python3
"""VCP 1-Year Backtest — calendar-day simulation with proper cash tracking."""
import sys, os, json, time, warnings
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

START = "20250619"; END = "20260619"
CASH0 = 1_000_000; MAX_POS = 5; POS_PCT = 0.15
COMM = 0.00025; STAMP = 0.001; MIN_SCORE = 55

print("=" * 60)
print("VCP 1-Year Backtest: {} ~ {}".format(START, END))
print("=" * 60)

# ── 1. Load ──
t0 = time.time()
ddir = ROOT / "data" / "history" / "daily"
all_data = {}
for f in sorted(ddir.glob("*.parquet")):
    code = f.stem.split(".")[0]
    if code.isdigit() and len(code) == 6:
        df = pd.read_parquet(f)
        if "datetime" in df.columns:
            df["date"] = pd.to_datetime(df["datetime"]).dt.strftime("%Y%m%d")
        if len(df) >= 40:
            all_data[code] = df
ncodes = len(all_data)
print("[1/3] {} stocks ({:.0f}s)".format(ncodes, time.time() - t0))

# ── 2. Run one scan per month ──
from src.strategies.vcp import VCPStrategy
from stock_monitor.strategy.base import StrategyConfig
vcp = VCPStrategy(StrategyConfig(name="vcp", min_score=MIN_SCORE))

# Get all trading dates in period
all_dates = set()
for df in all_data.values():
    all_dates.update(df[(df["date"] >= START) & (df["date"] <= END)]["date"])
tdates = sorted(d for d in all_dates if START <= d <= END)

# Scan monthly (1st trading day of each month)
scan_dates = []
seen_months = set()
for d in tdates:
    m = d[:6]
    if m not in seen_months:
        scan_dates.append(d)
        seen_months.add(m)

signals = []
for sd in scan_dates:
    snap = {}
    for code, df in all_data.items():
        h = df[df["date"] <= sd].tail(200)
        if len(h) >= 40:
            snap[code] = h.set_index("datetime").sort_index() if "datetime" in h.columns else h
    if len(snap) < 100:
        continue
    try:
        for s in vcp.scan(snap):
            s.scan_date = sd
            signals.append(s)
    except:
        pass
    print("  {} scan: {} signals".format(sd, len(signals)))

# Dedup: best score per code (across all months)
best_sig = {}
for s in signals:
    if s.code not in best_sig or s.score > best_sig[s.code].score:
        best_sig[s.code] = s
signals = sorted(best_sig.values(), key=lambda s: -s.score)
print("[2/3] {} unique signals ({:.0f}s)".format(len(signals), time.time() - t0))

# ── 3. Calendar-day simulation ──
# Track positions and check exit conditions each trading day
class Position:
    def __init__(self, code, ep, shares, entry_date):
        self.code = code; self.ep = ep; self.shares = shares
        self.remaining = shares; self.highest = ep
        self.entry_date = entry_date; self.sold_half = False

cash = CASH0
positions = {}  # code → Position
trades = []
trade_id = 0
equity_curve = []  # (date, total_value)

for day_idx, today in enumerate(tdates):
    # Check exit conditions for all open positions
    closed = []
    for code, pos in list(positions.items()):
        df = all_data.get(code)
        if df is None:
            continue
        rows = df[df["date"] == today]
        if rows.empty:
            continue
        idx = rows.index[0]
        hi = float(df.iloc[idx]["high_price"])
        lo = float(df.iloc[idx]["low_price"])
        cl = float(df.iloc[idx]["close_price"])

        if hi > pos.highest:
            pos.highest = hi

        # TP1 +25% → sell 50%
        if not pos.sold_half and hi >= pos.ep * 1.25:
            ss = pos.shares // 2
            cash += pos.ep * 1.25 * ss * (1 - COMM - STAMP)
            pos.remaining -= ss
            pos.sold_half = True

        # Stops
        trail = pos.highest * 0.85
        hard = pos.ep * 0.92
        stop = max(trail, hard)
        exit_now = lo <= stop

        # Time stop (60 days)
        entry_dt = datetime.strptime(pos.entry_date, "%Y%m%d")
        today_dt = datetime.strptime(today, "%Y%m%d")
        time_stop = (today_dt - entry_dt).days >= 60

        if exit_now or time_stop:
            ex_px = stop if exit_now else cl
            reason = "trail" if (exit_now and trail > hard) else \
                     "hard" if exit_now else "time"
            if pos.remaining > 0:
                cash += ex_px * pos.remaining * (1 - COMM - STAMP)
            trade_id += 1
            trades.append({
                "id": trade_id, "code": code,
                "entry_date": pos.entry_date, "entry_price": round(pos.ep, 2),
                "exit_date": today, "exit_price": round(ex_px, 2),
                "exit_reason": reason + ("_tp1" if pos.sold_half else ""),
                "pnl_pct": round((ex_px / pos.ep - 1) * 100, 2),
                "is_win": ex_px > pos.ep,
            })
            closed.append(code)

    for c in closed:
        del positions[c]

    # Enter new positions if we have room
    # Find signals whose scan_date <= today and not yet entered
    for s in signals:
        if s.scan_date > today:
            continue
        if len(positions) >= MAX_POS:
            break
        if s.code in positions:
            continue
        # Skip already traded
        if any(t["code"] == s.code for t in trades):
            continue

        df = all_data.get(s.code)
        if df is None:
            continue
        rows = df[df["date"] == today]
        if rows.empty:
            continue
        si = rows.index[0]
        if si + 1 >= len(df):
            continue

        ep = float(df.iloc[si + 1]["open_price"]) if si + 1 < len(df) else float(rows["open_price"].iloc[0])
        if ep <= 0:
            continue

        pos_cap = cash * POS_PCT
        shares = int(pos_cap / ep / 100) * 100
        if shares < 100:
            continue
        cost = shares * ep
        fee_in = cost * COMM
        if cost + fee_in > cash * 0.20:
            continue

        cash -= cost + fee_in
        positions[s.code] = Position(s.code, ep, shares, today)

    # Track equity (cash + position market value)
    pos_value = 0
    for code, pos in positions.items():
        df = all_data.get(code)
        if df is not None:
            rows = df[df["date"] == today]
            if not rows.empty:
                pos_value += float(rows["close_price"].iloc[0]) * pos.remaining
    equity_curve.append((today, cash + pos_value))

    if (day_idx + 1) % 50 == 0:
        print("  {}: {} pos, {} trades, cash={:,.0f} eq={:,.0f}".format(
            today, len(positions), len(trades), cash, cash + pos_value))

# Close any remaining positions at end
for code, pos in list(positions.items()):
    df = all_data.get(code)
    last_row = df[df["date"] <= END]
    ex = float(last_row["close_price"].iloc[-1]) if not last_row.empty else pos.ep
    cash += ex * pos.remaining * (1 - COMM - STAMP)
    trades.append({
        "id": trade_id + 1, "code": code,
        "entry_date": pos.entry_date, "entry_price": round(pos.ep, 2),
        "exit_date": END, "exit_price": round(ex, 2),
        "exit_reason": "eod",
        "pnl_pct": round((ex / pos.ep - 1) * 100, 2),
        "is_win": ex > pos.ep,
    })
    trade_id += 1

# ── 4. Report ──
n = len(trades)
if n > 0:
    wins = [t for t in trades if t["is_win"]]
    losses = [t for t in trades if not t["is_win"]]
    wr = len(wins) / n * 100
    aw = np.mean([t["pnl_pct"] for t in wins]) if wins else 0
    al = abs(np.mean([t["pnl_pct"] for t in losses])) if losses else 0
    wsum = sum(t["pnl_pct"] for t in wins)
    lsum = abs(sum(t["pnl_pct"] for t in losses))
    pf = wsum / lsum if lsum > 0 else float("inf")
    ret = (cash - CASH0) / CASH0 * 100
    reasons = {}
    for t in trades:
        r = t["exit_reason"]; reasons[r] = reasons.get(r, 0) + 1
    # Max DD from daily equity curve
    eq_values = np.array([v for _, v in equity_curve])
    peak = np.maximum.accumulate(eq_values)
    dd_pct = (eq_values - peak) / peak * 100
    mdd = float(dd_pct.min())
    # Sharpe from daily equity returns
    daily_rets = np.diff(eq_values) / eq_values[:-1]
    sharpe = (np.mean(daily_rets) / np.std(daily_rets) * np.sqrt(252)
              if len(daily_rets) > 1 and np.std(daily_rets) > 0 else 0)
else:
    wr = aw = al = pf = ret = mdd = sharpe = 0; reasons = {}

elapsed = time.time() - t0
print("\n[3/3] {} trades in {:.0f}s".format(n, elapsed))

print("\n" + "=" * 60)
print("  VCP 1-YEAR BACKTEST RESULTS")
print("=" * 60)
print("  Period:      {} ~ {}".format(START, END))
print("  Stocks:      {}".format(ncodes))
print("  Signals:     {}".format(len(signals)))
print("  Initial:     {:>12,.0f} CNY".format(CASH0))
print("  Final:       {:>12,.0f} CNY".format(cash))
print("  Return:      {:>+12.1f}%".format(ret))
print("  Trades:      {:>12}".format(n))
print("  Win Rate:    {:>11.1f}%".format(wr))
print("  Avg Win:     {:>+11.2f}%".format(aw))
print("  Avg Loss:    {:>+11.2f}%".format(-al))
print("  Profit Fact: {:>11.2f}".format(pf))
print("  Max DD:      {:>11.1f}%".format(mdd))
print("  Sharpe:      {:>11.2f}".format(sharpe))
print("  Exits:       {}".format(reasons))
print("  Time:        {:>10.0f}s".format(elapsed))
print("=" * 60)

rpt = {
    "config": {"start": START, "end": END, "capital": CASH0, "max_pos": MAX_POS,
               "pos_size": POS_PCT, "min_score": MIN_SCORE},
    "summary": {"stocks": ncodes, "signals": len(signals), "trades": n,
                "win_rate_pct": round(wr, 1), "avg_win_pct": round(aw, 2),
                "avg_loss_pct": round(al, 2), "profit_factor": round(pf, 2),
                "total_return_pct": round(ret, 1), "final_capital": round(cash, 2),
                "max_drawdown_pct": round(mdd, 1), "sharpe": round(sharpe, 2),
                "exit_reasons": reasons, "elapsed_s": round(elapsed, 0)},
}
path = ROOT / "reports" / "vcp_1year_{}.json".format(datetime.now().strftime("%Y%m%d_%H%M"))
with open(path, "w", encoding="utf-8") as f:
    json.dump(rpt, f, ensure_ascii=False, indent=2, default=str)
print("\nReport: {}".format(path))
if trades:
    pd.DataFrame(trades).to_csv(str(path).replace(".json", ".csv"), index=False, encoding="utf-8-sig")
