"""量价共振 · 模拟盘 — paper trading with PnL tracking and Feishu reporting."""
import json, time, pickle
from pathlib import Path
from datetime import datetime
import numpy as np

PROJECT = Path(__file__).parent.parent

STATE_FILE = PROJECT / "data" / "paper_portfolio.json"


class PaperTrader:
    def __init__(self, initial_capital=100000):
        self.capital = initial_capital
        self.positions = {}  # code -> position dict
        self.history = []    # closed trades
        self._load()

    def _load(self):
        if STATE_FILE.exists():
            try:
                with open(STATE_FILE, encoding='utf-8') as f:
                    data = json.load(f)
                self.capital = data.get('capital', self.capital)
                self.positions = data.get('positions', {})
                self.history = data.get('history', [])
            except: pass

    def _save(self):
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(STATE_FILE, 'w', encoding='utf-8') as f:
            json.dump({
                'capital': round(self.capital, 2),
                'positions': self.positions,
                'history': self.history[-100:],
                'updated': datetime.now().isoformat()
            }, f, ensure_ascii=False, indent=2, default=str)

    def open_position(self, code, name, entry_price, stop_loss, t1_target, t2_target, strategy, position_pct=0.25):
        if code in self.positions: return False
        if len(self.positions) >= 5: return False
        alloc = self.capital * position_pct
        self.positions[code] = {
            'name': name, 'entry_price': entry_price, 'stop_loss': stop_loss,
            't1': t1_target, 't2': t2_target, 'strategy': strategy,
            'allocated': round(alloc, 2), 'entry_date': datetime.now().strftime("%Y-%m-%d"),
            'highest': entry_price, 't1_hit': False, 't2_hit': False, 'trail_stop': stop_loss
        }
        self._save()
        self._notify_open(code, name, entry_price, stop_loss, t1_target, t2_target, strategy, alloc)
        return True

    def update_quotes(self, quotes):
        """quotes: {code: {high, low, close}} — update stops and check exits."""
        closed = []
        for code, pos in list(self.positions.items()):
            q = quotes.get(code)
            if q is None: continue
            high, low, close = q.get('high', 0), q.get('low', 0), q.get('close', 0)
            pos['close'] = close  # Track for unrealized PnL
            if high > pos['highest']:
                pos['highest'] = high

            is_dragon = pos['strategy'] == 'Dragon'
            trail_pct = 0.12 if is_dragon else 0.15

            # Check T1
            if not pos['t1_hit'] and high >= pos['t1']:
                pos['t1_hit'] = True
            # Check T2
            if not pos['t2_hit'] and high >= pos['t2']:
                pos['t2_hit'] = True

            # Trail stop
            pos['trail_stop'] = max(pos['stop_loss'], pos['highest'] * (1 - trail_pct))

            # Exit check
            if low <= pos['trail_stop']:
                exit_px = pos['trail_stop']
                # Calculate PnL accounting for partial exits
                if is_dragon:
                    parts = []
                    if pos['t1_hit']: parts.append((pos['t1'] - pos['entry_price']) / pos['entry_price'] * 0.5)
                    if pos['t2_hit']: parts.append((pos['t2'] - pos['entry_price']) / pos['entry_price'] * 0.5)
                    rem_frac = 1.0 - 0.5 * pos['t1_hit'] - 0.5 * pos['t2_hit']
                    parts.append((exit_px - pos['entry_price']) / pos['entry_price'] * rem_frac)
                    pnl_pct = sum(parts)
                else:  # VCP
                    parts = []
                    if pos['t1_hit']: parts.append(0.08 / 3)
                    if pos['t2_hit']: parts.append(0.25 / 3)
                    rem_frac = 1.0 - (1/3) * pos['t1_hit'] - (1/3) * pos['t2_hit']
                    parts.append((exit_px - pos['entry_price']) / pos['entry_price'] * rem_frac)
                    pnl_pct = sum(parts)

                pnl_amount = pos['allocated'] * pnl_pct
                self.capital += pnl_amount
                trade = {
                    'code': code, 'name': pos['name'], 'strategy': pos['strategy'],
                    'entry': pos['entry_price'], 'exit': round(exit_px, 2),
                    'pnl_pct': round(pnl_pct * 100, 2), 'pnl_amount': round(pnl_amount, 2),
                    't1_hit': pos['t1_hit'], 't2_hit': pos['t2_hit'],
                    'entry_date': pos['entry_date'], 'exit_date': datetime.now().strftime("%Y-%m-%d"),
                }
                self.history.append(trade)
                closed.append(code)
                self._notify_close(trade)

        for c in closed:
            del self.positions[c]
        if closed:
            self._save()
        return closed

    def get_summary(self):
        n_pos = len(self.positions)
        n_closed = len(self.history)
        wins = sum(1 for t in self.history if t['pnl_amount'] > 0)
        total_pnl = sum(t['pnl_amount'] for t in self.history)
        wr = wins / n_closed * 100 if n_closed > 0 else 0
        # Unrealized PnL
        unrealized = 0
        for c, p in self.positions.items():
            unrealized += (p.get('close', p['entry_price']) - p['entry_price']) / p['entry_price'] * p['allocated']
        return {
            'capital': round(self.capital + unrealized, 2),
            'total_return': round((self.capital / 100000 - 1) * 100, 1),
            'positions': n_pos,
            'closed_trades': n_closed,
            'win_rate': round(wr, 1),
            'total_pnl': round(total_pnl, 2),
            'unrealized_pnl': round(unrealized, 2),
        }

    def get_positions_summary(self):
        return [{'code': c, 'name': p['name'], 'strategy': p['strategy'],
                 'entry': p['entry_price'], 'stop': round(p['trail_stop'], 2),
                 'allocated': p['allocated'], 'pnl_unrealized': round((p.get('close', p['trail_stop']) - p['entry_price']) / p['entry_price'] * 100, 2)}
                for c, p in self.positions.items()]

    def _get_token(self):
        try:
            import requests
            r = requests.post('https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal',
                json={'app_id': 'cli_aa9720cb00389bc9', 'app_secret': 'AQgHnbC5NoKz18HhEINgEdmU13dstRy0'}, timeout=10)
            return r.json().get('tenant_access_token', '')
        except: return ''

    def _push_feishu(self, text):
        try:
            import requests
            cf = PROJECT / "data" / "feishu_chat.json"
            if not cf.exists(): return
            import json
            cid = json.loads(cf.read_text(encoding='utf-8'))['chat_id']
            token = self._get_token()
            if not token: return
            requests.post(
                f'https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id',
                headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'},
                json={'receive_id': cid, 'msg_type': 'text', 'content': json.dumps({"text": text})}, timeout=10)
        except: pass

    def _notify_open(self, code, name, entry, stop, t1, t2, strategy, alloc):
        emoji = "🏰" if strategy == "Dragon" else "📐"
        self._push_feishu(
            f"{emoji} 模拟仓开仓: {code} {name}\n\n"
            f"策略: {strategy} | 仓位: ¥{alloc:,.0f}\n"
            f"入场: {entry:.2f} | 止损: {stop:.2f}\n"
            f"T1: {t1:.2f} | T2: {t2:.2f}"
        )

    def _notify_close(self, trade):
        emoji = "🟢" if trade['pnl_amount'] > 0 else "🔴"
        self._push_feishu(
            f"{emoji} 模拟仓平仓: {trade['code']} {trade['name']}\n\n"
            f"策略: {trade['strategy']}\n"
            f"入场: {trade['entry']} → 出场: {trade['exit']}\n"
            f"盈亏: {trade['pnl_pct']:+.2f}% (¥{trade['pnl_amount']:+,.2f})\n"
            f"T1触发: {'✅' if trade['t1_hit'] else '❌'} | T2触发: {'✅' if trade['t2_hit'] else '❌'}\n"
            f"日期: {trade['entry_date']} → {trade.get('exit_date','?')}"
        )

    def _notify_summary(self):
        s = self.get_summary()
        self._push_feishu(
            f"📊 模拟盘日报\n\n"
            f"资金: ¥{s['capital']:,.0f} | 收益: {s['total_return']:+.1f}%\n"
            f"持仓: {s['positions']} | 已平: {s['closed_trades']} | 胜率: {s['win_rate']}%"
        )


# CLI
if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", action="store_true", help="Show status")
    ap.add_argument("--open", nargs=5, metavar=("CODE","NAME","ENTRY","STOP","STRATEGY"), help="Open position")
    ap.add_argument("--close", type=str, help="Close position by code")
    args = ap.parse_args()

    pt = PaperTrader()

    if args.status:
        s = pt.get_summary()
        print(f"Capital: {s['capital']:,.0f} | Return: {s['total_return']:+.1f}% | Pos: {s['positions']} | Closed: {s['closed_trades']} | WR: {s['win_rate']}%")
        if pt.positions:
            print("\nActive:")
            for p in pt.get_positions_summary():
                print(f"  {p['code']} {p['name']} {p['strategy']} Entry:{p['entry']} Stop:{p['stop']} PnL:{p['pnl_unrealized']:+.1f}%")

    elif args.open:
        code, name, entry, stop, strat = args.open
        t1 = float(entry) * 1.05 if strat == 'Dragon' else float(entry) * 1.08
        t2 = float(entry) * 1.12 if strat == 'Dragon' else float(entry) * 1.25
        ok = pt.open_position(code, name, float(entry), float(stop), t1, t2, strat)
        print(f"{'OK' if ok else 'FAILED'} — {code} {name} Entry:{entry} Stop:{stop}")

    elif args.close:
        if args.close in pt.positions:
            pt.positions.pop(args.close)
            pt._save()
            print(f"Closed {args.close}")
