"""Simulation Runner — paper-trading main loop with risk + alerts."""

import json
from typing import Dict, List, Optional
import time
from pathlib import Path
from datetime import datetime

from src.data_layer.api import DataAPI
from src.strategies.aggregator import SignalAggregator
from src.risk_control.position import PositionSizer
from src.risk_control.stoploss import StopLossTakeProfit
from src.risk_control.global_risk import GlobalRiskManager
from src.core.global_risk_guard import GlobalRiskGuard
from src.alert.manager import AlertManager
from src.alert.filter import AlertSignal
from .portfolio import VirtualPortfolio

# ── Auction module (conditional, disabled by default) ──
try:
    from src.simulation.auction_scheduler import AuctionScheduler
    from src.risk_control.auction_risk_manager import AuctionRiskManager
    _AUCTION_AVAILABLE = True
except ImportError:
    _AUCTION_AVAILABLE = False


class SimulationRunner:
    """Paper-trading loop: scan → risk → execute → alert → report.

    Default cycle: 60 seconds. Stops after 15:05 market close.
    """

    def __init__(self, watchlist: Optional[List[str]] = None):
        self.portfolio = VirtualPortfolio()
        self.aggregator = SignalAggregator()
        self.sizer = PositionSizer()
        self.stoploss = StopLossTakeProfit()
        self.global_risk = GlobalRiskManager()
        self.risk_guard = GlobalRiskGuard()
        self.risk_guard.alert_callback = None  # Set after AlertManager init
        self.alert = AlertManager()
        # Wire risk guard alert callback to existing alert pusher
        self.risk_guard.alert_callback = self.alert.pusher.push_text
        self.data_api = DataAPI()

        self.watchlist = watchlist or []
        self.running = False
        self.log_dir = Path("logs/simulation")
        self.log_dir.mkdir(parents=True, exist_ok=True)

        # Auction module (disabled by default — v3.1-stable pure mode)
        config = getattr(self, '_config', {})
        auction_cfg = config.get('auction', {}) if isinstance(config, dict) else {}
        self.auction_enabled = auction_cfg.get('enabled', False)
        self.auction_shadow = auction_cfg.get('shadow_mode', True)
        if self.auction_enabled and _AUCTION_AVAILABLE:
            self.auction_scheduler = AuctionScheduler()
            self.auction_risk = AuctionRiskManager()
            print("[Auction] One-Two module loaded (shadow={})".format(self.auction_shadow))
        else:
            print("[Auction] One-Two module DISABLED (v3.1-stable pure mode)")

    # ── Helpers ──

    @staticmethod
    def _now() -> str:
        return datetime.now().strftime("%H:%M:%S")

    @staticmethod
    def _today() -> str:
        return datetime.now().strftime("%Y%m%d")

    def _get_prices(self, codes: List[str]) -> Dict[str, float]:
        df = self.data_api.get_realtime_spot(codes)
        if df.empty:
            return {}
        return dict(zip(df['股票代码'], df['最新价']))

    # ── Scanners ──

    def _scan_stoploss(self) -> List[AlertSignal]:
        signals: List[AlertSignal] = []
        codes = list(self.portfolio.positions.keys())
        prices = self._get_prices(codes)
        daily_pnl_pct = self.portfolio.total_pnl_pct(prices)

        for code, pos in self.portfolio.positions.items():
            px = prices.get(code)
            if px is None:
                continue

            # 1) Strategy-level exit check
            sig = self.stoploss.check_exit(code, pos.strategy, {
                'cost_price': pos.cost_price,
                'shares': pos.shares,
                'peak_price': pos.peak_price,
                'sold_50pct': pos.sold_50pct,
            }, px)

            # 2) Global risk guard check (applied after strategy exit)
            guard_result = self.risk_guard.evaluate({
                'code': code,
                'buy_price': pos.cost_price,
                'current_price': px,
                'holding_days': 0,  # not tracked in current portfolio
                'pnl_pct': round(pos.pnl_pct(px), 4),
            }, daily_total_pnl_pct=daily_pnl_pct)

            # Merge: global risk FORCE_EXIT overrides strategy HOLD
            if guard_result["action"] == "FORCE_EXIT":
                if sig:
                    # Override strategy signal with global risk reason + price
                    sig.reason = "[风控覆写] {}".format(guard_result["reason"])
                signals.append(AlertSignal(
                    code=code, name=pos.name, strategy=pos.strategy,
                    action="SELL",
                    price=guard_result["exit_price"] or px,
                    reason=guard_result["reason"],
                ))
            elif sig:
                signals.append(AlertSignal(
                    code=code, name=pos.name, strategy=pos.strategy,
                    action="SELL", price=px, reason=sig.reason,
                ))

        return signals

    def _scan_buy_signals(self) -> List[AlertSignal]:
        return []  # Placeholder: aggregator requires kline data dict

    # ── Risk Filter ──

    def _check_risk(self, signals: List[AlertSignal]) -> List[AlertSignal]:
        if not self.global_risk.can_trade():
            return [s for s in signals
                    if s.action == "SELL" and '止损' in s.reason]
        return signals

    # ── Execute ──

    def _execute(self, signals: List[AlertSignal]):
        for s in signals:
            if s.action == "SELL":
                self.portfolio.sell(s.code, s.price, 0, s.reason, self._today())
            elif s.action == "BUY":
                shares = int(10000 / s.price / 100) * 100
                if shares > 0:
                    self.portfolio.buy(s.code, s.name, s.strategy,
                                       s.price, shares, self._today())

    # ── Report ──

    def _save_daily_report(self) -> dict:
        prices = self._get_prices(list(self.portfolio.positions.keys()))
        report = self.portfolio.get_daily_report(prices, self._today())

        # 1. Save local JSON
        path = self.log_dir / f"report_{self._today()}.json"
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=2)

        # 2. Build Chinese detailed report
        lines = [
            f" 模拟盘收盘报告 {report['date']}",
            "",
            "【账户概览】",
            f"  总资产: {report['total_value']:,.0f} 元",
            f"  初始资金: {self.portfolio.initial_capital:,.0f} 元",
            f"  当日盈亏: {report['total_pnl']:+,.0f} 元 ({report['total_pnl_pct']:+.2f}%)",
            f"  可用现金: {report['cash']:,.0f} 元",
            f"  持仓市值: {report['position_value']:,.0f} 元",
            f"  持仓数量: {report['positions']} 只",
            "",
        ]

        # Position details
        if self.portfolio.positions:
            lines.append("【持仓明细】")
            for code, pos in self.portfolio.positions.items():
                px = prices.get(code, pos.cost_price)
                pnl = (px - pos.cost_price) / pos.cost_price * 100
                lines.append(
                    f"  {code} {pos.name} | {pos.strategy} | "
                    f"{pos.shares}股 | 成本{pos.cost_price:.2f} | "
                    f"现价{px:.2f} | 盈亏{pnl:+.2f}%"
                )
            lines.append("")

        # Today's trades
        if self.portfolio.daily_trades:
            lines.append("【当日交易】")
            for t in self.portfolio.daily_trades:
                action = "买入" if t['action'] == 'BUY' else "卖出"
                lines.append(
                    f"  {action} {t['code']} | {t['shares']}股 | "
                    f"价格{t['price']:.2f} | 手续费{t.get('commission', 0):.2f}"
                )
                if 'reason' in t:
                    lines.append(f"    原因: {t['reason']}")
            lines.append("")

        # Risk status
        risk = self.global_risk.get_status()
        lines.append("【风控状态】")
        trade_ok = "正常" if risk['can_trade'] else "暂停"
        lines.append(f"  可交易: {trade_ok}")
        lines.append(f"  总回撤: {risk['total_drawdown']*100:.2f}%")
        lines.append(f"  连续亏损天数: {risk['consecutive_loss_days']} 天")
        lines.append(f"  仓位限制: {risk['position_limit']*100:.0f}%")
        lines.append("")

        # Signal stats
        lines.append("【今日信号】")
        lines.append(f"  总信号数: {len(self.portfolio.daily_trades)}")
        lines.append(f"  累计手续费: {report['commission']:.2f} 元")
        lines.append("")
        lines.append("—— 五大战法量化系统 ——")

        msg = "\n".join(lines)

        # 3. Push to Feishu
        self.alert.pusher.push_text(msg)
        print(f"[{self._now()}] Report saved & pushed: {path}")
        print(msg)

        return report

    # ── Loop ──

    def run_once(self):
        current_time = self._now()[:5]  # HH:MM

        # Auction window: skip 6-strategy scan to avoid conflict
        if self.auction_enabled and self._is_auction_window(current_time):
            self._run_auction_phase(current_time)
            return

        print(f"\n{'='*50}")
        print(f"[{self._now()}] Simulation scan start")

        if not self.data_api.is_qmt_connected():
            print("QMT not connected, skip")
            return

        stop_signals = self._scan_stoploss()
        buy_signals = self._scan_buy_signals()
        print(f"Stop signals: {len(stop_signals)} | Buy signals: {len(buy_signals)}")

        all_signals = stop_signals + buy_signals
        valid = self._check_risk(all_signals)
        self._execute(valid)
        self.alert.filter_and_push(valid, 'normal')

        codes = list(self.portfolio.positions.keys()) + self.watchlist
        prices = self._get_prices(codes)
        self.portfolio.update_prices(prices)

        report = self.portfolio.get_daily_report(prices, self._today())
        print(f"Value: {report['total_value']:,.0f} | "
              f"P&L: {report['total_pnl_pct']}% | "
              f"Positions: {report['positions']}")
        print(f"[{self._now()}] Scan complete")

    # ── Auction integration (disabled until auction.enabled=true) ──

    @staticmethod
    def _is_auction_window(current_time):
        return current_time in [
            '09:25','09:26','09:27','09:28','09:29',
            '09:30','09:31','09:32','09:33','14:50']

    def _run_auction_phase(self, current_time):
        """Auction phase handler. SHADOW mode: logs only, no real trade."""
        if current_time == '09:25':
            print("[Auction 09:25] Generating signals...")
            try:
                candidates = self.auction_scheduler.run_0925()
                for cand in (candidates or []):
                    cand['strategy'] = 'auction_1to2'
                    if cand.get('signal_level') in ('S', 'A'):
                        self._notify_auction_signal(cand, 'INITIAL')
            except Exception as e:
                print("[Auction 09:25] Error: {}".format(e))

        elif current_time == '09:33':
            print("[Auction 09:33] Confirming signals...")
            try:
                final = self.auction_scheduler.run_0933()
                for sig in (final or []):
                    if not self.auction_risk.is_blacklisted(sig.get('code', '')):
                        if self.auction_shadow:
                            self._shadow_log(sig)
                        else:
                            pass  # TODO: real auction execute (future)
            except Exception as e:
                print("[Auction 09:33] Error: {}".format(e))

        elif current_time == '14:50':
            print("[Auction 14:50] Risk scan...")
            try:
                triggers = self.auction_risk.scan_positions()
                for t in (triggers or []):
                    self._notify_auction_risk(t)
            except Exception as e:
                print("[Auction 14:50] Error: {}".format(e))

    def _notify_auction_signal(self, sig, stage):
        """Push auction signal to Feishu with prefix."""
        msg = "[OneTwo {}] {} | score={} | level={}".format(
            stage, sig.get('code','?'), sig.get('auction_score',0),
            sig.get('signal_level','?'))
        try:
            self.alert.pusher.push_text(msg)
        except Exception:
            pass

    def _notify_auction_risk(self, trigger):
        msg = "[OneTwo RISK] {} | reason={}".format(
            trigger.get('code','?'), trigger.get('reason','?'))
        try:
            self.alert.pusher.push_text(msg)
        except Exception:
            pass

    def _shadow_log(self, sig):
        """Shadow log: record without trading."""
        print("[Auction SHADOW] {} action=SHADOW_BUY score={}".format(
            sig.get('code','?'), sig.get('auction_score',0)))
        with open("logs/auction_shadow_signals.log", "a", encoding="utf-8") as f:
            f.write("{}|{}|{}\n".format(
                datetime.now().strftime('%Y%m%d %H:%M:%S'),
                sig.get('code',''), sig.get('auction_score',0)))

    def run(self, interval: int = 60):
        self.running = True
        print(f"Simulation started | Capital: {self.portfolio.initial_capital:,.0f}")

        while self.running:
            try:
                self.run_once()
            except Exception as e:
                print(f"[ERROR] {e}")

            if self._now() >= "15:05:00":
                self._save_daily_report()
                print("Market closed. Simulation done.")
                break

            time.sleep(interval)

    def stop(self):
        self.running = False
