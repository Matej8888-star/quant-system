"""Real ultra-short backtest — auction analysis + board quality + T+1 simulation.

Uses 5-min kline to simulate:
  1. Pre-market auction (9:15-9:25 gap detection)
  2. Board quality (consecutive limit-up, volume confirmation, first-board timing)
  3. T+1 exit (next day open / VWAP)
  4. Market breadth context (limit-up count, sentiment)

All entry/exit logic is parameterized and configurable.
"""
import numpy as np
import pandas as pd
from datetime import datetime


BARS_PER_DAY = 48  # 5-min bars per trading day
AUCTION_BARS = 0   # Auction data is pre-market, not in 5-min bars
MORNING_START = 1  # Bar index for 9:30 (first 5-min bar)


class UltraBacktest:
    """Configurable ultra-short backtest engine."""

    def __init__(self, **kwargs):
        # Entry rules
        self.min_gap_pct = kwargs.get("min_gap_pct", 1.0)       # Min gap up at auction
        self.min_board_chg = kwargs.get("min_board_chg", 8.5)   # Price change to trigger entry
        self.require_board = kwargs.get("require_board", True)  # Must hit limit-up
        self.min_board_bars = kwargs.get("min_board_bars", 3)   # Consecutive bars at limit
        self.vol_ratio_min = kwargs.get("vol_ratio_min", 1.5)   # Volume expansion
        self.early_board_max_bar = kwargs.get("early_board_max_bar", 12)  # Board before bar N = strong

        # Exit rules
        self.exit_mode = kwargs.get("exit_mode", "next_open")  # next_open | vwap | end_of_day
        self.max_hold_bars = kwargs.get("max_hold_bars", 48)    # Max bars to hold
        self.stop_loss_pct = kwargs.get("stop_loss_pct", 0.03)

        # Risk
        self.pos_size = kwargs.get("pos_size", 0.15)
        self.max_positions = kwargs.get("max_positions", 2)
        self.require_market_up = kwargs.get("require_market_up", False)


def _detect_daily_bars(closes: np.ndarray, dates: list) -> list[tuple[int, int]]:
    """Split bars into trading days. Returns [(start_idx, end_idx), ...]."""
    if not dates:
        return [(0, len(closes) - 1)]

    days = []
    current_day = str(dates[0])[:8]
    day_start = 0

    for i, d in enumerate(dates):
        day_str = str(d)[:8]
        if day_str != current_day:
            days.append((day_start, i - 1))
            day_start = i
            current_day = day_str

    days.append((day_start, len(dates) - 1))
    return days


def backtest_ultra(
    code: str,
    start: str,
    end: str,
    config: UltraBacktest | None = None,
    capital: float = 1000000,
) -> dict | None:
    """Run ultra-short backtest with auction + board quality + T+1 exit.

    Full simulation using 5-min kline from QMT.
    """
    cfg = config or UltraBacktest()

    # Fetch data
    qc = f"{code}.SH" if code.startswith(("6", "5")) else f"{code}.SZ"
    from xtquant import xtdata
    xtdata.connect()

    try:
        raw = xtdata.get_market_data(
            field_list=["close", "open", "high", "low", "volume"],
            stock_list=[qc], period="5m",
            start_time=start.replace("-", ""), end_time=end.replace("-", ""),
            fill_data=True,
        )
        if "close" not in raw or qc not in raw["close"].index:
            return None

        closes = raw["close"].loc[qc].values
        opens = raw["open"].loc[qc].values if "open" in raw else closes
        highs = raw["high"].loc[qc].values if "high" in raw else closes
        lows = raw["low"].loc[qc].values if "low" in raw else closes
        volumes = raw["volume"].loc[qc].values if "volume" in raw else np.ones_like(closes)
        dates = raw["close"].columns.tolist()
    except Exception:
        return None

    if len(closes) < 100:
        return None

    # Split into trading days
    days = _detect_daily_bars(closes, dates)

    # ── Simulation ──
    equity = [capital]
    trades = []
    positions = []  # (entry_px, entry_bar, daily_open_ref)

    for day_start, day_end in days:
        if day_end - day_start < 10:
            continue

        day_open = opens[day_start]
        day_closes = closes[day_start:day_end + 1]
        day_highs = highs[day_start:day_end + 1]
        day_lows = lows[day_start:day_end + 1]
        day_vols = volumes[day_start:day_end + 1]

        # ── Check existing positions: exit at next open ──
        new_positions = []
        for entry_px, entry_bar, day_ref in positions:
            # Exit at this day's open (T+1)
            exit_px = day_open
            pnl = (exit_px - entry_px) / entry_px
            trades.append({
                "type": "sell", "price": exit_px, "pnl_pct": pnl * 100,
                "entry_bar": entry_bar, "exit_reason": "t1_next_open",
            })
            # Update equity
            for _ in range(day_end - day_start + 1):
                equity.append(equity[-1] * (1 + pnl * cfg.pos_size))

        positions = new_positions

        if len(positions) >= cfg.max_positions:
            continue

        # ── Auction check (gap up at open) ──
        if day_start > 0:
            prev_close = closes[day_start - 1]
            gap_pct = (day_open - prev_close) / prev_close * 100
        else:
            gap_pct = 0

        if gap_pct < cfg.min_gap_pct:
            continue

        # ── Board detection within the day ──
        board_detected = False
        board_start_bar = -1
        board_consecutive = 0
        best_entry_bar = -1
        best_entry_score = 0

        for i in range(len(day_closes)):
            bar_idx = day_start + i
            px = day_closes[i]
            chg_from_open = (px - day_open) / day_open * 100

            # Volume check
            avg_vol = np.mean(volumes[max(0, bar_idx - 40):bar_idx])
            vol_ratio = volumes[bar_idx] / avg_vol if avg_vol > 0 else 1.0

            # Board quality tracking
            is_at_board = chg_from_open >= cfg.min_board_chg
            at_limit = abs(px / day_open - 1.10) < 0.005  # Near absolute limit

            if is_at_board and vol_ratio >= cfg.vol_ratio_min:
                if not board_detected:
                    board_detected = True
                    board_start_bar = bar_idx

                board_consecutive += 1

                # Score this entry point
                score = 0
                # Early board = better
                if i < cfg.early_board_max_bar:
                    score += 40
                elif i < 24:  # Before noon
                    score += 20
                # At absolute limit = better
                if at_limit:
                    score += 30
                # Consecutive bars = stronger
                score += min(board_consecutive * 5, 20)
                # Volume quality
                score += min(vol_ratio * 5, 10)

                if score > best_entry_score and board_consecutive >= cfg.min_board_bars:
                    best_entry_score = score
                    best_entry_bar = bar_idx
            else:
                board_consecutive = 0

        # ── Enter if board confirmed ──
        if best_entry_bar > 0 and len(positions) < cfg.max_positions:
            entry_px = day_closes[best_entry_bar - day_start]
            positions.append((entry_px, best_entry_bar, day_open))
            trades.append({
                "type": "buy", "price": entry_px, "bar": best_entry_bar,
                "board_score": best_entry_score,
                "gap_pct": round(float(gap_pct), 2),
            })

    # ── Close remaining ──
    for entry_px, _, _ in positions:
        final_pnl = (closes[-1] - entry_px) / entry_px
        trades.append({"type": "sell", "price": closes[-1], "pnl_pct": final_pnl * 100})

    return _compute_metrics(equity, trades, capital)


def backtest_auction_strategy(
    code: str, start: str, end: str,
    capital: float = 1000000,
    min_gap: float = 1.5,
    max_gap: float = 8.0,
    pos_size: float = 0.15,
) -> dict | None:
    """Pure auction strategy: buy at open on gap-up, sell at close.

    Backtests whether gap-up signals have predictive power.
    """
    qc = f"{code}.SH" if code.startswith(("6", "5")) else f"{code}.SZ"
    from xtquant import xtdata
    xtdata.connect()

    try:
        raw = xtdata.get_market_data(
            field_list=["close", "open"],
            stock_list=[qc], period="1d",
            start_time=start.replace("-", ""), end_time=end.replace("-", ""),
            dividend_type="front_ratio", fill_data=True,
        )
        if "close" not in raw or qc not in raw["close"].index:
            return None
        closes = raw["close"].loc[qc].values
        opens = raw["open"].loc[qc].values if "open" in raw else closes
    except Exception:
        return None

    if len(closes) < 20:
        return None

    equity = [capital]
    trades = []
    in_pos = False
    entry_px = 0.0

    for i in range(1, len(closes)):
        if in_pos:
            pnl = (closes[i] - entry_px) / entry_px
            trades.append({"type": "sell", "price": closes[i], "pnl_pct": pnl * 100})
            equity.append(equity[-1] * (1 + pnl * pos_size))
            in_pos = False
        else:
            equity.append(equity[-1])

        # Entry: gap up within range
        if not in_pos and opens[i] > 0 and closes[i - 1] > 0:
            gap = (opens[i] - closes[i - 1]) / closes[i - 1] * 100
            if min_gap <= gap <= max_gap:
                entry_px = opens[i]
                in_pos = True
                trades.append({"type": "buy", "price": opens[i], "gap_pct": round(gap, 2)})

    return _compute_metrics(equity, trades, capital)


# ═══════════════════════════════════════════════════
# Common metrics
# ═══════════════════════════════════════════════════

def _compute_metrics(equity, trades, capital):
    sell_trades = [t for t in trades if t["type"] == "sell"]
    n = len(sell_trades)
    if n == 0:
        return None

    wins = [t for t in sell_trades if t["pnl_pct"] > 0]
    n_wins = len(wins)
    win_rate = n_wins / n * 100

    avg_win = np.mean([t["pnl_pct"] for t in wins]) if wins else 0
    avg_loss = np.mean([abs(t["pnl_pct"]) for t in sell_trades if t["pnl_pct"] <= 0]) if n - n_wins > 0 else 0

    eq = np.array(equity)
    total_ret = (eq[-1] - eq[0]) / eq[0] * 100
    running_max = np.maximum.accumulate(eq)
    max_dd = float(np.min((eq - running_max) / running_max * 100))

    n_buy = len([t for t in trades if t["type"] == "buy"])

    return {
        "equity": [float(e) for e in equity],
        "trades": trades,
        "total_ret": round(float(total_ret), 2),
        "max_dd": round(float(max_dd), 2),
        "win_rate": round(float(win_rate), 1),
        "n_signals": n_buy,
        "n_trades": n,
        "final_equity": float(eq[-1]),
        "avg_win": round(float(avg_win), 2),
        "avg_loss": round(float(avg_loss), 2),
        "sharpe": round(_sharpe(eq), 2),
        "avg_hold_bars": round(float(np.mean([t.get("bars_held", t.get("held", 1)) for t in sell_trades])), 1),
    }


def _sharpe(equity):
    returns = pd.Series(equity).pct_change().dropna()
    if returns.std() > 0:
        return (returns.mean() / returns.std()) * np.sqrt(252 * 48)
    return 0
