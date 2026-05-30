"""QMT Trading executor — order placement, position sync, trade logging.

Connects to Mini QMT via xttrader on configured host:port.
All orders go through this module for safety checks and logging.
"""
import json
from datetime import datetime

from stock_monitor.broker.qmt.connection import connect_xttrader, get_account
from stock_monitor.core.config import ROOT

TRADE_LOG = ROOT / "results" / "trade_log.jsonl"


def get_asset() -> dict | None:
    """Get current account asset snapshot."""
    _ACC, _ACCOUNT = connect_xttrader()
    if _ACC is None:
        return None
    try:
        asset = _ACC.query_stock_asset(_ACCOUNT)
        return {
            "cash": float(asset.cash),
            "market_value": float(asset.market_value),
            "total_asset": float(asset.total_asset),
            "available": float(asset.cash),
            "frozen": 0.0,
        }
    except Exception as e:
        print(f"Asset query error: {e}")
        return None


def get_positions() -> list[dict]:
    """Get current positions."""
    _ACC, _ACCOUNT = connect_xttrader()
    if _ACC is None:
        return []
    try:
        pos_list = _ACC.query_stock_positions(_ACCOUNT)
        if not pos_list:
            return []
        return [{
            "code": p.stock_code.split(".")[0] if "." in p.stock_code else p.stock_code,
            "name": getattr(p, "stock_name", ""),
            "volume": int(p.volume),
            "available": int(p.can_use_volume) if hasattr(p, "can_use_volume") else int(p.volume),
            "avg_price": float(p.avg_price),
            "market_price": float(getattr(p, "market_price", 0)),
            "profit_pct": round(float(getattr(p, "profit_ratio", 0)) * 100, 2),
            "market_value": float(getattr(p, "market_value", 0)),
        } for p in pos_list]
    except Exception as e:
        print(f"Position query error: {e}")
        return []


def get_orders() -> list[dict]:
    """Get today's orders."""
    _ACC, _ACCOUNT = connect_xttrader()
    if _ACC is None:
        return []
    try:
        orders = _ACC.query_stock_orders(_ACCOUNT)
        if not orders:
            return []
        return [{
            "code": o.stock_code.split(".")[0] if "." in o.stock_code else o.stock_code,
            "name": getattr(o, "stock_name", ""),
            "order_type": "buy" if o.order_type == 0 else "sell",
            "price": float(o.price),
            "volume": int(o.volume),
            "filled_volume": int(getattr(o, "filled_volume", 0)),
            "status": str(getattr(o, "order_status", "")),
            "time": str(getattr(o, "order_time", "")),
        } for o in orders]
    except Exception as e:
        print(f"Order query error: {e}")
        return []


def get_trades() -> list[dict]:
    """Get today's filled trades."""
    _ACC, _ACCOUNT = connect_xttrader()
    if _ACC is None:
        return []
    try:
        trades = _ACC.query_stock_trades(_ACCOUNT)
        if not trades:
            return []
        return [{
            "code": t.stock_code.split(".")[0] if "." in t.stock_code else t.stock_code,
            "name": getattr(t, "stock_name", ""),
            "direction": "buy" if t.order_type == 0 else "sell",
            "price": float(t.traded_price),
            "volume": int(t.traded_volume),
            "amount": float(t.traded_amount),
            "time": str(getattr(t, "traded_time", "")),
        } for t in trades]
    except Exception as e:
        print(f"Trade query error: {e}")
        return []


def place_order(
    code: str,
    price: float,
    volume: int,
    direction: str = "buy",
    order_type: str = "limit",
) -> int | None:
    """Place an order through Mini QMT.

    Args:
        code: stock code (e.g., '600519').
        price: order price (0 = market price).
        volume: number of shares (must be multiple of 100).
        direction: 'buy' or 'sell'.
        order_type: 'limit' or 'market'.

    Returns: order_id on success, None on failure.
    """
    _ACC, _ACCOUNT = connect_xttrader()
    if _ACC is None:
        print("Executor not connected")
        return None

    # Validate volume
    if volume % 100 != 0:
        volume = (volume // 100) * 100
        print(f"Volume adjusted to {volume} (round lot)")

    if volume <= 0:
        print(f"Invalid volume: {volume}")
        return None

    # QMT code format
    qmt_code = f"{code}.SH" if code.startswith(("6", "5")) else f"{code}.SZ"

    dir_val = 0 if direction == "buy" else 1
    type_val = 0 if order_type == "limit" else 1

    try:
        order_id = _ACC.order_stock(
            qmt_code,
            dir_val,
            price,
            volume,
            type_val,
            0,  # default strategy
            "大圣AI",
        )
        if order_id is not None and order_id > 0:
            _log_trade(code, direction, price, volume, order_id)
            return order_id
        print(f"Order rejected: id={order_id}")
        return None
    except Exception as e:
        print(f"Order error: {e}")
        return None


def cancel_order(order_id: int) -> bool:
    """Cancel a pending order."""
    _ACC, _ACCOUNT = connect_xttrader()
    if _ACC is None:
        return False
    try:
        _ACC.cancel_order(order_id)
        return True
    except Exception as e:
        print(f"Cancel error: {e}")
        return False


def _log_trade(code, direction, price, volume, order_id):
    """Log trade to file."""
    TRADE_LOG.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "code": code,
        "direction": direction,
        "price": price,
        "volume": volume,
        "order_id": order_id,
    }
    with open(TRADE_LOG, "a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def place_signal_order(signal: dict, position_pct: float = 0.15) -> int | None:
    """Place an order based on a strategy signal.

    Signal format (from screener/retreat/main_wave):
    {
        'code': str, 'name': str,
        'close': float, 'entry_zone': [low, high],
        'stop_loss': float, 'score': float,
        'chan_signal': {'type': str, 'confidence': float},
    }

    Calculates volume based on account equity and position_pct.
    """
    asset = get_asset()
    if not asset or asset["cash"] <= 0:
        print("No cash available")
        return None

    code = signal["code"]
    close = signal.get("close", 0)

    # Entry price = mid of entry zone or current close
    entry_zone = signal.get("entry_zone", [close, close])
    if isinstance(entry_zone, (list, tuple)) and len(entry_zone) >= 2:
        entry_price = (entry_zone[0] + entry_zone[1]) / 2
    else:
        entry_price = close

    # Volume calculation
    max_amount = asset["total_asset"] * position_pct
    volume = int(max_amount / entry_price / 100) * 100
    if volume < 100:
        volume = 100

    return place_order(code, entry_price, volume, "buy", "limit")
