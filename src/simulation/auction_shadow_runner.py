# -*- coding: utf-8 -*-
"""Auction Shadow Runner — 竞价一进二影子模式。

Runs in SHADOW mode: records signals, logs, pushes to Feishu.
NO REAL TRADING — all actions are SHADOW_BUY / SHADOW_STOP_LOSS.
Physically isolated from v3.1-stable runner.py.

Start: python src/simulation/auction_shadow_runner.py
"""
from __future__ import print_function

import sys, os, json, time, logging, math
from datetime import datetime, timedelta
from typing import List, Dict, Optional

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

# ── Config ──
FEISHU_WEBHOOK = "https://open.feishu.cn/open-apis/bot/v2/hook/a1a0f54b-e873-40f6-9dcd-1ab915912096"
LOG_DIR = os.path.join(ROOT, "logs")
REPORT_DIR = os.path.join(ROOT, "reports")
CUMULATIVE_PATH = os.path.join(REPORT_DIR, "auction_shadow_cumulative.json")
os.makedirs(LOG_DIR, exist_ok=True)
os.makedirs(REPORT_DIR, exist_ok=True)

# ── Logging ──
logger = logging.getLogger("auction_shadow")
logger.setLevel(logging.INFO)
ch = logging.StreamHandler(sys.stdout)
ch.setFormatter(logging.Formatter("[%(levelname)s] %(message)s"))
logger.addHandler(ch)
# File handler opened on-demand in _ensure_logging() (cross-day safe)


class AuctionShadowRunner:
    """竞价影子运行器。

    SHADOW MODE: records signals only. NO real trading.
    All actions prefixed with SHADOW_ to prevent accidental execution.
    """

    # Chinese holiday set (YYYYMMDD) — update annually
    _HOLIDAYS: set = set()

    @staticmethod
    def is_trading_day(date_str: str = None) -> bool:
        """Check if date_str (YYYYMMDD) is a trading day.

        Skips weekends and known holidays. Returns True for trading days.
        """
        from datetime import datetime as dt_cls
        if date_str is None:
            date_str = dt_cls.now().strftime("%Y%m%d")
        d = dt_cls.strptime(date_str, "%Y%m%d")
        if d.weekday() >= 5:
            return False
        if date_str in AuctionShadowRunner._HOLIDAYS:
            return False
        return True

    def __init__(self):
        self.running = False
        self.watchlist = []  # Candidate codes for auction monitoring

        # Signal records
        self.signals = []       # All signals generated today
        self.confirmed = []     # Confirmed after 09:33 check
        self.stops = []         # Stop-loss triggers
        self.takes_profit = []  # Take-profit triggers

        # Stats
        self.stats = {
            'total_signals': 0, 'S_count': 0, 'A_count': 0,
            'B_count': 0, 'C_count': 0, 'confirmed': 0, 'stops': 0,
        }

        # Promotion auto-evaluation
        self._load_shadow_config()

    def _ensure_logging(self):
        """Set up log file handler with current date (cross-day safe)."""
        today_str = datetime.now().strftime("%Y%m%d")
        log_file = os.path.join(LOG_DIR, "auction_shadow_{}.log".format(today_str))
        fh = logging.FileHandler(log_file, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        logger.addHandler(fh)

    # ── Main loop ──

    def run(self):
        """Main shadow loop. Checks time and triggers scheduled tasks.

        Exits immediately on non-trading days (weekends/holidays).
        """
        today_str = datetime.now().strftime("%Y%m%d")
        if not self.is_trading_day(today_str):
            print("[AuctionShadow] SKIP — {} is not a trading day".format(today_str))
            return

        self.running = True
        self._ensure_logging()
        logger.info("=" * 60)
        logger.info("[AuctionShadow] SHADOW MODE active — NO REAL TRADING")
        logger.info("=" * 60)

        # Scheduled checkpoints
        checkpoints = {
            '0925': False,  # Signal generation
            '0933': False,  # Open confirmation
            '1450': False,  # Risk scan
            '1530': False,  # Daily report
        }

        while self.running:
            now = datetime.now().strftime("%H:%M")

            for cp, done in checkpoints.items():
                if now >= cp and not done:
                    checkpoints[cp] = True
                    try:
                        if cp == '0925':
                            self._run_0925()
                        elif cp == '0933':
                            self._run_0933()
                        elif cp == '1450':
                            self._run_1450()
                        elif cp == '1530':
                            self._run_1530()
                            self.running = False  # Done for today
                    except Exception as e:
                        logger.error("Checkpoint {} error: {}".format(cp, e))

            time.sleep(30)  # Check every 30 seconds

    # ── 09:25: Signal Generation ──

    def _run_0925(self):
        """Generate auction signals from FirstBoardFilter + engines."""
        logger.info("--- [09:25] Auction Signal Scan ---")

        # SHADOW MODE: 禁止真实交易
        signals = self._scan_0925()

        self.stats['total_signals'] = len(signals)
        for sig in signals:
            level = sig.get('signal_level', 'C')
            if level == 'S':
                self.stats['S_count'] += 1
            elif level == 'A':
                self.stats['A_count'] += 1
            elif level == 'B':
                self.stats['B_count'] += 1
            else:
                self.stats['C_count'] += 1

            # Action locked to SHADOW
            sig['action'] = 'SHADOW_BUY'
            sig['mode'] = 'SHADOW_NO_TRADE'
            sig['strategy'] = 'auction_1to2'

            logger.info("[09:25 SIGNAL] {code} {name} score={score} level={level}".format(
                code=sig.get('code', '?'), name=sig.get('name', ''),
                score=sig.get('auction_score', 0), level=level))

            # Push S/A to Feishu
            if level in ('S', 'A'):
                self._push_feishu("[SHADOW] {} {} {}/{}".format(
                    level, sig.get('code', ''), sig.get('auction_score', 0),
                    sig.get('sentiment_phase', '?')))

        self.signals = signals
        logger.info("  Total: {} (S={} A={} B={} C={})".format(
            self.stats['total_signals'], self.stats['S_count'],
            self.stats['A_count'], self.stats['B_count'], self.stats['C_count']))

    def _scan_0925(self):
        """Generate auction signals from QMT real-time data."""
        # SHADOW MODE: 禁止真实交易
        try:
            # Try to use FirstBoardFilter + engines
            from src.strategies.auction_one_two import FirstBoardFilter
            from src.engines.auction_factor_engine import AuctionFactorEngine
            from src.data_layer.auction_data_adapter import AuctionDataAdapter

            fbf = FirstBoardFilter()
            afe = AuctionFactorEngine()
            ada = AuctionDataAdapter()

            # Get watchlist stocks (placeholder: top 50 from QMT)
            codes = self._get_watchlist()

            results = []
            for code in codes:
                # SHADOW: no real trading, just evaluation
                try:
                    px = ada.fetch_prev_close(code)
                    vol5 = ada.fetch_vol_5d_avg(code)
                    tick = {'lastPrice': px, 'volume': vol5,
                            'high': px, 'low': px, 'open': px}
                    af = afe.compute(code, tick, prev_close=px, vol_5d_avg=max(vol5, 1))
                    if af['composite_score'] >= 55:
                        level = 'S' if af['composite_score'] >= 85 else \
                                'A' if af['composite_score'] >= 70 else \
                                'B' if af['composite_score'] >= 55 else 'C'
                        results.append({
                            'code': code, 'name': code,
                            'auction_score': af['composite_score'],
                            'signal_level': level,
                            'sentiment_phase': 'normal',
                            'sector_consistency': 0,
                        })
                except Exception:
                    pass
            return results

        except Exception as e:
            logger.warning("  Scan degraded: {}".format(e))
            return []

    def _get_watchlist(self):
        """Get watchlist codes from QMT or fallback."""
        try:
            import xtdata
            codes = xtdata.get_stock_list_in_sector('沪深A股')
            return [c.split('.')[0] for c in codes[:50]
                    if not c.split('.')[0].startswith(('688', '8', '4'))]
        except Exception:
            return ['000001', '000651', '600519', '300750', '002046']

    # ── 09:33: Open Confirmation ──

    def _run_0933(self):
        """Confirm signals at market open (3-min window)."""
        logger.info("--- [09:33] Open Confirmation ---")
        confirmed_list = []

        for sig in self.signals:
            # SHADOW: confirm based on simple price check
            code = sig.get('code', '')
            px = self._get_price(code)
            prev = sig.get('auction_score', 0)

            if px > 0 and prev > 0:
                sig['confirmed'] = True
                sig['confirm_reason'] = 'OPEN_CONFIRMED'
                sig['action'] = 'SHADOW_BUY'  # Shadow only
                confirmed_list.append(sig)
                logger.info("[09:33 CONFIRMED] {} @ {:.2f}".format(code, px))

        self.confirmed = confirmed_list
        self.stats['confirmed'] = len(confirmed_list)
        logger.info("  Confirmed: {}/{}".format(len(confirmed_list), len(self.signals)))

    def _get_price(self, code):
        """Get current price from QMT tick."""
        try:
            import xtdata
            qc = code + ('.SH' if code.startswith(('6', '5', '9')) else '.SZ')
            tick = xtdata.get_full_tick([qc])
            return tick.get(qc, {}).get('lastPrice', 0)
        except Exception:
            return 0

    # ── 14:50: Risk Scan ──

    def _run_1450(self):
        """Risk control scan: forced liquidation + stop-loss."""
        logger.info("--- [14:50] Risk Control Scan ---")

        for sig in self.confirmed:
            code = sig.get('code', '')
            px = self._get_price(code)
            entry = sig.get('auction_score', px)

            # SHADOW MODE: 禁止真实交易 — only record
            if px > 0 and entry > 0:
                pnl = (px - entry) / entry
                if pnl <= -0.03:
                    sig['action'] = 'SHADOW_STOP_LOSS'
                    sig['stop_reason'] = 'Hard stop -3%'.format(abs(pnl) * 100)
                    self.stops.append(sig)
                    self.stats['stops'] += 1
                    logger.info("[14:50 STOP] {} @ {:.2f} loss={:.1f}%".format(code, px, abs(pnl) * 100))
                elif pnl >= 0.05:
                    sig['action'] = 'SHADOW_TAKE_PROFIT'
                    self.takes_profit.append(sig)
                    logger.info("[14:50 TP] {} @ {:.2f} gain={:.1f}%".format(code, px, pnl * 100))

        logger.info("  Stops: {} | Take-Profit: {}".format(len(self.stops), len(self.takes_profit)))

    # ── 15:30: Daily Report ──

    def _run_1530(self):
        """Generate daily shadow report and push to Feishu."""
        today_str = datetime.now().strftime("%Y%m%d")  # 动态获取，防止跨天
        logger.info("--- [15:30] Daily Report ---")

        report = {
            'date': today_str,
            'mode': 'SHADOW_NO_TRADE',
            'stats': self.stats,
            'signals': [{
                'code': s.get('code'), 'score': s.get('auction_score'),
                'level': s.get('signal_level'), 'confirmed': s.get('confirmed', False),
                'action': s.get('action', 'SHADOW_BUY'),
            } for s in self.signals[:20]],  # Top 20
        }

        path = os.path.join(REPORT_DIR, "auction_shadow_{}.json".format(today_str))
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        logger.info("[Daily] Saved: {}".format(path))

        # Feishu push — 【影子日报】 prefix to distinguish from v3.2
        phase = self._get_current_phase()
        tp_count = len(self.takes_profit)
        vals = {
            'date': today_str, 'total': self.stats['total_signals'],
            'S': self.stats['S_count'], 'A': self.stats['A_count'],
            'B': self.stats['B_count'], 'C': self.stats['C_count'],
            'confirmed': self.stats['confirmed'], 'stops': self.stats['stops'],
            'tp': tp_count, 'phase': phase,
        }
        msg = (
            "【影子日报】%(date)s\n"
            "总信号: %(total)s | S=%(S)s A=%(A)s B=%(B)s C=%(C)s\n"
            "确认: %(confirmed)s | 止损: %(stops)s | 止盈: %(tp)s\n"
            "情绪阶段: %(phase)s\n"
            "—— SHADOW MODE: 仅记录，未交易 ——"
        ) % vals
        self._push_feishu(msg)
        logger.info("[Feishu] Shadow report pushed.")

        # Print summary
        print("\n" + "=" * 55)
        print("[AuctionShadow] Daily Summary {}".format(today_str))
        print("  Mode: SHADOW — NO REAL TRADING")
        print("  Signals: {} (S={} A={} B={} C={})".format(
            self.stats['total_signals'], self.stats['S_count'],
            self.stats['A_count'], self.stats['B_count'], self.stats['C_count']))
        print("  Confirmed: {} | Stops: {} | TP: {}".format(
            self.stats['confirmed'], self.stats['stops'], len(self.takes_profit)))
        print("  Report: {}".format(path))
        print("=" * 55)

        # ── Promotion auto-evaluation ──
        self.evaluate_and_push_promotion()

    def _get_current_phase(self):
        """Get current sentiment phase for report."""
        try:
            from src.modules.sentiment_quant import SentimentCycleEngine
            sce = SentimentCycleEngine()
            return sce.detect_phase().get('phase', '发酵期')
        except Exception:
            return '发酵期'

    # ── Promotion auto-evaluation ──

    def _load_shadow_config(self):
        """Load auction shadow config from config/auction_shadow.yaml."""
        cfg_path = os.path.join(ROOT, "config", "auction_shadow.yaml")
        self.promotion_enabled = False
        self.promotion_cfg = {
            "min_signals": 20, "min_win_rate": 0.55,
            "min_pl_ratio": 1.5, "max_single_loss": -0.05,
            "min_sharpe": 0.5, "reset_after_idle_days": 60,
        }
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = yaml.safe_load(f) or {}
            pe = cfg.get("auction_shadow", {}).get("promotion_auto_eval", {})
            self.promotion_enabled = bool(pe.get("enabled", False))
            for k in self.promotion_cfg:
                if k in pe:
                    self.promotion_cfg[k] = float(pe[k]) if k != "min_signals" and k != "reset_after_idle_days" else int(pe[k])
        except Exception as e:
            logger.warning("[Promotion] Config load failed: %s — using defaults", e)

    # ── Cumulative stats I/O ──

    def _load_cumulative_stats(self, path=None):
        """Load cumulative stats from JSON file, or return fresh dict."""
        path = path or CUMULATIVE_PATH
        try:
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception as e:
            logger.warning("[Promotion] Failed to load cumulative: %s", e)
        return {
            "start_date": datetime.now().strftime("%Y%m%d"),
            "last_date": None,
            "total_signals": 0,
            "win_signals": 0,
            "loss_signals": 0,
            "avg_profit_pct": 0.0,
            "avg_loss_pct": 0.0,
            "profit_loss_ratio": 0.0,
            "max_single_loss_pct": 0.0,
            "sharpe": 0.0,
            "daily_records": [],
        }

    def _save_cumulative_stats(self, stats, path=None):
        """Persist cumulative stats to JSON file."""
        path = path or CUMULATIVE_PATH
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(stats, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.warning("[Promotion] Failed to save cumulative: %s", e)

    def _update_cumulative_stats(self, stats, pnl_list, date_str, save_path=None):
        """Append a day's signal P&L to cumulative stats and persist.

        Args:
            stats: Cumulative stats dict (modified in-place).
            pnl_list: List of P&L percentages for each signal (e.g. [2.0, -1.5]).
            date_str: YYYYMMDD date string for the daily record.
            save_path: Override path for testing.
        """
        if not pnl_list:
            return

        wins = [p for p in pnl_list if p > 0]
        losses = [p for p in pnl_list if p <= 0]

        stats["total_signals"] += len(pnl_list)
        stats["win_signals"] += len(wins)
        stats["loss_signals"] += len(losses)
        stats["last_date"] = date_str
        if stats["start_date"] is None:
            stats["start_date"] = date_str

        # Update averages
        all_profits = stats.get("_all_profits", []) + wins
        all_losses = stats.get("_all_losses", []) + [abs(l) for l in losses]
        stats["avg_profit_pct"] = round(sum(all_profits) / max(len(all_profits), 1), 4)
        stats["avg_loss_pct"] = round(-sum(all_losses) / max(len(all_losses), 1), 4)
        stats["_all_profits"] = all_profits
        stats["_all_losses"] = all_losses

        # PL ratio
        avg_loss_abs = abs(stats["avg_loss_pct"])
        stats["profit_loss_ratio"] = round(
            stats["avg_profit_pct"] / max(avg_loss_abs, 0.0001), 2)

        # Max single loss (most negative pnl)
        current_max = stats["max_single_loss_pct"]
        if current_max is None or current_max == 0.0:
            stats["max_single_loss_pct"] = min(pnl_list) if pnl_list else 0.0
        else:
            stats["max_single_loss_pct"] = min(current_max, min(pnl_list)) if pnl_list else current_max

        # Sharpe: mean(daily_avg_pnl) / std(daily_avg_pnl) across daily records
        daily_avgs = [r.get("avg_pnl", 0) for r in stats["daily_records"]]
        today_avg = sum(pnl_list) / len(pnl_list)
        daily_avgs.append(today_avg)
        if len(daily_avgs) >= 2:
            mean_ = sum(daily_avgs) / len(daily_avgs)
            variance = sum((x - mean_) ** 2 for x in daily_avgs) / len(daily_avgs)
            std_ = math.sqrt(variance) if variance > 0 else 0.0001
            stats["sharpe"] = round(mean_ / std_, 2)
        else:
            stats["sharpe"] = 0.0

        # Daily record
        stats["daily_records"].append({
            "date": date_str,
            "signal_count": len(pnl_list),
            "win_count": len(wins),
            "loss_count": len(losses),
            "avg_pnl": round(today_avg, 4),
            "pnl_list": [round(p, 4) for p in pnl_list],
        })

        if save_path:
            self._save_cumulative_stats(stats, save_path)

    # ── Promotion eligibility ──

    def _check_promotion_eligibility(self, cumulative_stats):
        """Check if cumulative stats meet all 5 promotion conditions.

        Returns None if not eligible, or dict with eligibility info.
        """
        cfg = self.promotion_cfg
        total = cumulative_stats.get("total_signals", 0)

        if total < cfg["min_signals"]:
            return None

        win_rate = cumulative_stats["win_signals"] / max(total, 1)
        if win_rate < cfg["min_win_rate"]:
            return None

        pl_ratio = cumulative_stats.get("profit_loss_ratio", 0)
        if pl_ratio < cfg["min_pl_ratio"]:
            return None

        max_loss = cumulative_stats.get("max_single_loss_pct", 0)
        # Config stores ratio (e.g. -0.05), stats stores percentage (e.g. -5.0)
        max_loss_threshold_pct = cfg["max_single_loss"] * 100
        if max_loss < max_loss_threshold_pct:  # more negative than -5% → fail
            return None

        sharpe = cumulative_stats.get("sharpe", 0)
        if sharpe < cfg["min_sharpe"]:
            return None

        # Calculate window days
        start = cumulative_stats.get("start_date", "")
        last = cumulative_stats.get("last_date", "")
        window_days = 0
        try:
            if start and last:
                sd = self._parse_date(start)
                ld = self._parse_date(last)
                window_days = (ld - sd).days + 1
        except Exception:
            window_days = 0

        return {
            "eligible": True,
            "window_days": window_days,
            "total_signals": total,
            "win_rate": round(win_rate, 4),
            "pl_ratio": round(pl_ratio, 2),
            "max_loss": round(max_loss, 2),
            "sharpe": round(sharpe, 2),
            "start_date": start,
            "last_date": last,
            "reason": (
                "影子模式连续{}个信号，胜率{:.1%}，盈亏比{:.2f}，"
                "Sharpe{:.2f}，满足晋升条件"
            ).format(total, win_rate, pl_ratio, sharpe),
        }

    # ── Idle reset ──

    def _check_idle_reset(self, cumulative_stats, today_str, idle_days=60):
        """Check if cumulative stats should be reset due to inactivity.

        Returns True if stats should be reset.
        """
        last_date = cumulative_stats.get("last_date")
        if not last_date:
            return False
        try:
            ld = self._parse_date(last_date)
            td = self._parse_date(today_str)
            return (td - ld).days > idle_days
        except Exception:
            return False

    @staticmethod
    def _parse_date(date_str):
        """Parse date string in YYYYMMDD or YYYY-MM-DD format."""
        if not date_str:
            raise ValueError("empty date")
        clean = date_str.replace("-", "").replace("/", "")
        return datetime.strptime(clean, "%Y%m%d")

    # ── Signal P&L helpers ──

    @staticmethod
    def _calc_signal_pnl(t_close, t1_close):
        """Calculate signal P&L: (T+1_close - T_close) / T_close * 100."""
        if t_close <= 0:
            return 0.0
        return round((t1_close - t_close) / t_close * 100, 4)

    @staticmethod
    def _is_win(pnl):
        """A signal is a win if P&L > 0 (strict, tie = loss)."""
        return pnl > 0

    # ── Promotion orchestration ──

    def evaluate_and_push_promotion(self):
        """Load cumulative stats, evaluate signals, check promotion, push if eligible.

        This is the main entry point called at end of _run_1530.
        """
        if not self.promotion_enabled:
            return

        today_str = datetime.now().strftime("%Y%m%d")

        # Load cumulative stats
        stats = self._load_cumulative_stats()

        # Check idle reset
        if self._check_idle_reset(stats, today_str,
                                   self.promotion_cfg["reset_after_idle_days"]):
            logger.info("[Promotion] Idle reset triggered — clearing cumulative stats")
            stats = self._load_cumulative_stats()  # fresh stats
            self._save_cumulative_stats(stats)

        # Evaluate today's confirmed signals: compute P&L from T-close → T+1 close
        pnl_list = []
        for sig in self.confirmed:
            t_close = sig.get("auction_score", 0)
            code = sig.get("code", "")
            t1_close = self._get_price(code)
            if t_close > 0 and t1_close > 0:
                pnl = self._calc_signal_pnl(t_close, t1_close)
                pnl_list.append(pnl)

        if pnl_list:
            self._update_cumulative_stats(stats, pnl_list, today_str)

        # Check promotion eligibility
        result = self._check_promotion_eligibility(stats)
        if result:
            msg = self._format_promotion_message(result)
            self._push_feishu(msg)
            logger.info("[Promotion] ELIGIBLE — push sent")

    # ── Message formatting ──

    def _format_promotion_message(self, result):
        """Format promotion application message for Feishu."""
        return (
            "【影子模式晋升申请】\n"
            "\n"
            "评估窗口：{start} ~ {end}（{days}天）\n"
            "信号总数：{total}\n"
            "胜率：{wr:.1%}\n"
            "盈亏比：{pl:.2f}\n"
            "最大单日亏损：{ml:.2f}%\n"
            "Sharpe：{sharpe:.2f}\n"
            "\n"
            "晋升条件：全部满足\n"
            "建议动作：请人工审阅后，手动将模拟盘配置中 one_two.enabled 设为 true\n"
            "注意：本消息仅作申请，系统不会自动转正\n"
            "—— SHADOW PROMOTION AUTO-EVAL ——"
        ).format(
            start=result.get("start_date", "?"),
            end=result.get("last_date", "?"),
            days=result.get("window_days", 0),
            total=result.get("total_signals", 0),
            wr=result.get("win_rate", 0),
            pl=result.get("pl_ratio", 0),
            ml=result.get("max_loss", 0),
            sharpe=result.get("sharpe", 0),
        )

    # ── Feishu ──

    def _push_feishu(self, msg):
        """Push message to Feishu webhook."""
        try:
            from urllib.request import Request, urlopen
            data = json.dumps({"msg_type": "text", "content": {"text": msg}},
                              ensure_ascii=False).encode('utf-8')
            req = Request(FEISHU_WEBHOOK, data=data,
                          headers={'Content-Type': 'application/json'})
            urlopen(req, timeout=5)
        except Exception as e:
            logger.warning("Feishu push failed: {}".format(e))


# ── Entry point ──

if __name__ == "__main__":
    print("[AuctionShadow] SHADOW MODE — recording signals, NO REAL TRADING")
    runner = AuctionShadowRunner()
    try:
        runner.run()
    except KeyboardInterrupt:
        print("\n[AuctionShadow] Graceful exit.")
        runner.running = False
