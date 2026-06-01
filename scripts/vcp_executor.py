"""VCP order executor — converts VCP signals to QMT orders with partial exit management."""
import sys, json, time
from pathlib import Path
from datetime import datetime

PROJECT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT))


def enter_position(signal: dict, capital: float = 100000) -> dict | None:
    """Place a VCP entry order. Position size = 25% of capital, T+1 market order.

    Returns order result dict or None if position limit reached.
    """
    from stock_monitor.strategy.vcp_tracker import VCPTracker, VCPPosition
    from stock_monitor.broker.qmt.executor import place_order, get_asset

    tracker = VCPTracker()
    if not tracker.can_add_position(max_positions=3):
        print(f"Position limit reached ({tracker.get_position_count()}/3)")
        return None

    code = signal['code']
    entry_px = signal['entry_price']

    # Calculate shares (25% of capital, round to 100s)
    shares = int(capital * 0.25 / entry_px / 100) * 100
    if shares < 100:
        shares = 100

    # Place T+1 market order (price=0 for market)
    order_id = place_order(code, 0, shares, direction='buy', order_type='market')
    if order_id is None:
        return {'status': 'failed', 'code': code, 'reason': 'Order rejected'}

    # Create position tracker entry
    pos = VCPPosition(
        code=code,
        name=signal.get('name', ''),
        entry_date=datetime.now().strftime("%Y-%m-%d"),
        entry_price=entry_px,
        stop_loss=entry_px * 0.92,   # Initial ATR stop approximated
        t1_target=entry_px * 1.08,
        t2_target=entry_px * 1.25,
        highest_price=entry_px,
    )
    tracker.add_position(pos)

    return {
        'status': 'entered',
        'code': code,
        'name': signal.get('name', ''),
        'entry_price': entry_px,
        'shares': shares,
        'order_id': order_id,
        'stop_loss': pos.stop_loss,
        't1': pos.t1_target,
        't2': pos.t2_target,
    }


def manage_positions(quotes: dict[str, dict]) -> list[dict]:
    """Check all active positions and execute partial exits / stops.

    Args:
        quotes: {code: {high, low, close, open}} for all positions

    Returns list of executed actions.
    """
    from stock_monitor.strategy.vcp_tracker import VCPTracker
    from stock_monitor.broker.qmt.executor import place_order, get_positions

    tracker = VCPTracker()
    actions = tracker.update_all(quotes)

    executed = []
    for action in actions:
        code = action['code']

        if action['action'] == 'sell_t1':
            # Sell 1/3 of position
            positions = get_positions()
            pos_info = next((p for p in positions if p['code'] == code), None)
            if pos_info:
                sell_vol = int(pos_info['volume'] / 3 / 100) * 100
                if sell_vol >= 100:
                    oid = place_order(code, action['price'], sell_vol, 'sell', 'limit')
                    action['order_id'] = oid
                    executed.append(action)

        elif action['action'] == 'sell_t2':
            # Sell another 1/3 (of original)
            positions = get_positions()
            pos_info = next((p for p in positions if p['code'] == code), None)
            if pos_info:
                current_vol = int(pos_info['available'])
                sell_vol = int(current_vol / 2 / 100) * 100  # Half of what's left
                if sell_vol >= 100:
                    oid = place_order(code, action['price'], sell_vol, 'sell', 'limit')
                    action['order_id'] = oid
                    executed.append(action)

        elif action['action'] == 'sell_all':
            # Sell remaining at market
            oid = place_order(code, 0, 0, 'sell', 'market')  # 0=all
            action['order_id'] = oid
            executed.append(action)
            # Log to history
            from stock_monitor.core.logger import tradelog
            tradelog.info(f"VCP EXIT {code} {action['reason']} @{action['price']:.2f}")

    return executed


def run_daily_cycle(capital: float = 100000):
    """Complete daily VCP cycle: scan -> filter -> enter -> manage."""
    print(f"\n{'='*60}")
    print(f"VCP Daily Cycle — {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"{'='*60}")

    # 1. Manage existing positions
    print("\n1. Managing existing positions...")
    try:
        from stock_monitor.broker.qmt.executor import get_positions
        from stock_monitor.engine.live.realtime import get_market_snapshot

        positions = get_positions()
        if positions:
            codes = [p['code'] for p in positions]
            quotes_raw = get_market_snapshot(codes)
            # Format quotes
            quotes = {}
            for c in codes:
                quotes[c] = {
                    'high': 0, 'low': 0, 'close': 0  # Will be filled from snapshot
                }
            actions = manage_positions(quotes)
            print(f"   Actions: {len(actions)}")
            for a in actions:
                print(f"   - {a['code']}: {a['action']} @ {a.get('price', '?')}")
        else:
            print("   No active positions")
    except Exception as e:
        print(f"   Position management skipped: {e}")

    # 2. Scan for new signals
    print("\n2. Scanning for VCP signals...")
    from scripts.vcp_scanner import scan
    signals = scan(use_cache=True, min_score=40)

    if not signals:
        print("   No signals found")
        return

    print(f"   Found {len(signals)} signals. Top 3:")
    for s in signals[:3]:
        print(f"   - {s['code']} {s['name']}: score={s['score']} cup={s['cup_drop']}% cntr={s['contractions']}")

    # 3. Enter new positions
    from stock_monitor.strategy.vcp_tracker import VCPTracker
    tracker = VCPTracker()

    if tracker.can_add_position():
        print("\n3. Entering new positions...")
        entered = 0
        for sig in signals[:5]:
            if not tracker.can_add_position():
                break
            result = enter_position(sig, capital)
            if result and result['status'] == 'entered':
                print(f"   + {sig['code']} {sig['name']} @ {sig['entry_price']:.2f} "
                      f"(stop={result['stop_loss']:.2f} T1={result['t1']:.2f} T2={result['t2']:.2f})")
                entered += 1
        if entered == 0:
            print("   No positions entered (limit reached or orders failed)")
    else:
        print(f"\n3. Position limit reached ({tracker.get_position_count()}/3)")

    print(f"\n{'='*60}")
    print("Daily cycle complete.")
    print(f"{'='*60}")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--capital", type=float, default=100000, help="Total capital")
    ap.add_argument("--scan-only", action="store_true", help="Only scan, no trading")
    args = ap.parse_args()

    if args.scan_only:
        from scripts.vcp_scanner import scan, print_signals
        signals = scan(use_cache=True)
        print_signals(signals)
    else:
        run_daily_cycle(capital=args.capital)
