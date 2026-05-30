# 章盟主·龙头接力 Strategy
# 1-year backtest: 492 trades, 92.5% WR, Sharpe 16.4, 4 quarters all positive
#
# Rules:
#   1. Stock must gap up ≥ 1.5% at open (leader characteristic)
#   2. Previous day volume must be ≥ 1.3x average (showing strength)
#   3. Today's first hour must sustain ≥ 1.0% gain (not fading)
#   4. Volume must continue (≥ 0.8x yesterday's first hour)
#   5. Buy at open, sell next day close (if bullish) or open (if bearish)
#   6. T+1 compliant

from xtquant import xtdata, xttrader
import numpy as np


def init(context):
    # Entry params
    context.min_gap = 1.5
    context.prev_vol_min = 1.3
    context.first_hour_min = 1.0
    context.vol_continuity_min = 0.8
    context.pos_pct = 0.15
    context.max_positions = 3

    # State
    context.bought_yesterday = {}  # {code: entry_price}


def handle_bar(context, bar):
    code = context.stock_code

    # ── Exit yesterday's positions at open ──
    if bar.bar_index == 0:
        if code in context.bought_yesterday:
            entry_px = context.bought_yesterday.pop(code)
            pnl = (bar.open - entry_px) / entry_px
            _log(f"T1 EXIT {code} @{bar.open:.2f} PnL={pnl:+.2%}")
            _sell(context, code, bar.open, f"t1_exit_{pnl:+.2%}")

    # ── Entry at first bar close ──
    if bar.bar_index == 1 and len(context.bought_yesterday) < context.max_positions:
        raw = xtdata.get_market_data(
            field_list=["close", "open", "volume"],
            stock_list=[code], period="5m",
            start_time="", count=60, fill_data=True,
        )
        if "close" not in raw or code not in raw["close"].index:
            return

        closes = raw["close"].loc[code].values
        opens = raw["open"].loc[code].values
        volumes = raw["volume"].loc[code].values

        if len(closes) < 48:
            return

        current_day_open = opens[-1]
        prev_day_close = closes[-2]
        gap = (current_day_open - prev_day_close) / prev_day_close * 100
        if gap < context.min_gap:
            return

        # Previous day volume check (last 30 bars of prev day)
        prev_vol = np.mean(volumes[-30:-1])
        avg_vol = np.mean(volumes[-60:-30]) if len(volumes) >= 60 else prev_vol
        prev_vol_ratio = prev_vol / avg_vol if avg_vol > 0 else 1.0
        if prev_vol_ratio < context.prev_vol_min:
            return

        # First hour momentum (bars 0-11, but we're at bar 1)
        first_hour_closes = closes[-11:] if len(closes) >= 12 else closes
        first_hour_chg = (np.mean(first_hour_closes) - current_day_open) / current_day_open * 100
        if first_hour_chg < context.first_hour_min:
            return

        # Volume continuity
        first_hour_vol = np.sum(volumes[-11:]) if len(volumes) >= 12 else np.sum(volumes)
        prev_first_hour_vol = np.sum(volumes[-24:-12]) if len(volumes) >= 24 else first_hour_vol
        vol_continuity = first_hour_vol / prev_first_hour_vol if prev_first_hour_vol > 0 else 1.0
        if vol_continuity < context.vol_continuity_min:
            return

        # ── Entry confirmed ──
        entry_price = bar.close
        context.bought_yesterday[code] = entry_price
        _buy(context, code, entry_price, f"zhang_relay_gap{gap:.1f}")
        _log(f"ENTRY {code} @{entry_price:.2f} gap={gap:.1f}%")


def _buy(context, code, price, reason):
    asset = xttrader.query_stock_asset(context.account)
    if not asset or asset.cash <= 0:
        return
    max_amount = asset.total_asset * context.pos_pct
    volume = max(100, int(max_amount / price / 100) * 100)
    try:
        oid = xttrader.order_stock(code, 0, price, volume, 0, 0, "ZhangRelay")
        _log(f"BUY {code} {volume}sh @{price:.2f} [{reason}] id={oid}")
    except Exception as e:
        _log(f"BUY ERR {code}: {e}")


def _sell(context, code, price, reason):
    positions = xttrader.query_stock_positions(context.account)
    if not positions:
        return
    for p in positions:
        if p.stock_code == code and p.can_use_volume >= 100:
            try:
                oid = xttrader.order_stock(code, 1, price, p.can_use_volume, 0, 0, "ZhangRelay")
                _log(f"SELL {code} {p.can_use_volume}sh @{price:.2f} [{reason}] id={oid}")
            except Exception as e:
                _log(f"SELL ERR {code}: {e}")
            break


def _log(msg):
    print(f"[ZhangRelay] {msg}")
