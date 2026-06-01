"""VCP Intraday Breakout Monitor — 5-min bar real-time scanning.

Usage:
    python scripts/vcp_intraday_monitor.py                 # auto-detect VCP stocks
    python scripts/vcp_intraday_monitor.py --codes 300300  # specific stocks
    python scripts/vcp_intraday_monitor.py --all           # scan all A-stocks (slow)

Monitors 5-minute bars during market hours. Alerts when breakout conditions trigger.
"""
import sys, time, json, argparse
from pathlib import Path
from datetime import datetime
from collections import defaultdict

sys.path.insert(0, r"D:\国金证券QMT交易端\bin.x64")
PROJECT = Path(__file__).parent.parent

import numpy as np
from xtquant import xtdata


class IntradayBreakoutMonitor:
    """Real-time 5-min breakout scanner."""

    def __init__(self, codes: list[str]):
        self.codes = codes
        self.qcodes = []
        for c in codes:
            c = c.split(".")[0] if "." in c else c
            suffix = ".SH" if c.startswith(("6", "5")) else ".SZ"
            self.qcodes.append(f"{c}{suffix}")

        self.prev_closes = {}     # yesterday's close
        self.alerted = defaultdict(set)  # code -> set of alerted bars (dedup)
        self.signals = []          # triggered signals

    def connect(self):
        xtdata.connect()
        print(f"[{datetime.now():%H:%M:%S}] QMT connected. Monitoring {len(self.codes)} stocks")

    def download_today(self):
        """Download today's 5-min data for all monitored stocks."""
        today = datetime.now().strftime("%Y%m%d")
        for i, qc in enumerate(self.qcodes):
            try:
                xtdata.download_history_data(qc, "5m", today, today)
            except Exception:
                pass
            if (i + 1) % 20 == 0:
                time.sleep(0.5)

        # Get yesterday's close for change calculation
        for code, qc in zip(self.codes, self.qcodes):
            try:
                daily = xtdata.get_market_data(
                    ["close"], [qc], "1d", "", today, count=2, fill_data=True
                )
                if "close" in daily and qc in daily["close"].index:
                    closes = daily["close"].loc[qc].values
                    if len(closes) >= 2:
                        self.prev_closes[code] = float(closes[-2])
            except Exception:
                pass

        print(f"[{datetime.now():%H:%M:%S}] Data ready. Prev closes: {len(self.prev_closes)} stocks")

    def check_breakout(self, code: str, bar_data: dict, bar_idx: int) -> dict | None:
        """Check if this 5-min bar triggers a VCP breakout entry.

        Conditions:
          1. Gain from prev close >= 3%
          2. Volume >= 1.5x recent 5-min avg
          3. Close > Open (bullish bar)
          4. Close near the high (strength confirmation)
        """
        prev_close = self.prev_closes.get(code)
        if prev_close is None or prev_close <= 0:
            return None

        close = bar_data['close']
        open_p = bar_data['open']
        high = bar_data['high']
        volume = bar_data['volume']
        vol_avg = bar_data.get('vol_avg_5', volume)  # last 5 bars avg

        # Condition 1: Gain >= 3%
        gain = (close - prev_close) / prev_close * 100
        if gain < 3.0:
            return None

        # Condition 2: Volume >= 1.5x recent average
        if vol_avg > 0 and volume / vol_avg < 1.5:
            return None

        # Condition 3: Bullish candle
        if close <= open_p:
            return None

        # Condition 4: Close in upper half of range (strength)
        bar_range = high - open_p if high > open_p else 0.01
        close_position = (close - open_p) / bar_range if bar_range > 0 else 0
        if close_position < 0.4:
            return None

        # All conditions met — compute entry parameters
        atr_est = (high - open_p) * 2  # rough intraday ATR proxy
        entry_px = close
        stop = max(entry_px - atr_est * 2, entry_px * 0.94)
        t1 = entry_px * 1.08
        t2 = entry_px * 1.25

        return {
            'code': code,
            'bar_idx': bar_idx,
            'time': datetime.now().strftime("%H:%M:%S"),
            'entry_price': round(entry_px, 2),
            'stop_loss': round(stop, 2),
            't1_target': round(t1, 2),
            't2_target': round(t2, 2),
            'gain_pct': round(gain, 2),
            'vol_ratio': round(volume / vol_avg, 2) if vol_avg > 0 else 0,
            'intraday': True,
        }

    def scan(self) -> list[dict]:
        """Scan latest 5-min bars for all monitored stocks. Returns new signals."""
        today = datetime.now().strftime("%Y%m%d")
        new_signals = []

        for code, qc in zip(self.codes, self.qcodes):
            try:
                raw = xtdata.get_market_data(
                    ["close", "open", "high", "low", "volume"],
                    [qc], "5m", today, today, fill_data=True
                )
                if "close" not in raw or qc not in raw["close"].index:
                    continue

                closes = raw["close"].loc[qc].values
                opens = raw["open"].loc[qc].values
                highs = raw["high"].loc[qc].values
                volumes = raw["volume"].loc[qc].values

                n_bars = len(closes)
                if n_bars < 5:
                    continue

                # Check the latest 2 bars (in case we missed one)
                for offset in [0, 1]:
                    idx = n_bars - 1 - offset
                    if idx < 4:
                        continue

                    # Skip if already alerted
                    if idx in self.alerted[code]:
                        continue

                    # Compute rolling 5-bar avg volume
                    vol_avg = np.mean(volumes[max(0, idx - 4):idx + 1])

                    bar_data = {
                        'close': closes[idx],
                        'open': opens[idx],
                        'high': highs[idx],
                        'volume': volumes[idx],
                        'vol_avg_5': vol_avg,
                    }

                    result = self.check_breakout(code, bar_data, idx)
                    if result:
                        self.alerted[code].add(idx)
                        new_signals.append(result)

            except Exception:
                pass

        return new_signals

    def run_loop(self, interval: int = 60):
        """Main monitoring loop. Checks every `interval` seconds during market hours."""
        self.connect()
        self.download_today()

        print(f"\n{'='*70}")
        print(f"INTRADAY BREAKOUT MONITOR ACTIVE")
        print(f"Monitoring: {len(self.codes)} stocks | Interval: {interval}s")
        print(f"Conditions: Gain>=3% | Vol>=1.5x | Bullish candle | Close>50% range")
        print(f"Entry: Immediate at bar close | Stop: ATRx2 or -6% | T1:+8% T2:+25%")
        print(f"{'='*70}\n")

        while True:
            now = datetime.now()

            # Check if market is open (9:30-11:30, 13:00-15:00)
            morning = now.hour == 9 and now.minute >= 30 or now.hour == 10 or now.hour == 11 and now.minute <= 30
            afternoon = now.hour == 13 or now.hour == 14 or (now.hour == 15 and now.minute == 0)

            if now.weekday() >= 5:
                print(f"[{now:%H:%M:%S}] Market closed (weekend). Waiting...")
                time.sleep(300)
                continue

            if not (morning or afternoon):
                # Market closed
                if now.hour < 9 or (now.hour == 9 and now.minute < 30):
                    wait = max(60, (9 * 3600 + 30 * 60) - (now.hour * 3600 + now.minute * 60))
                    print(f"[{now:%H:%M:%S}] Pre-market. Waiting {wait // 60}min for open...")
                    time.sleep(min(wait, 300))
                    continue
                elif now.hour == 12 or (now.hour == 11 and now.minute > 30):
                    print(f"[{now:%H:%M:%S}] Lunch break. Waiting for 13:00...")
                    time.sleep(300)
                    continue
                elif now.hour >= 15:
                    print(f"[{now:%H:%M:%S}] Market closed for today.")
                    break

            # Scan
            new = self.scan()
            for sig in new:
                self.signals.append(sig)
                self._alert(sig)

            # Show heartbeat every 5 min
            if now.minute % 5 == 0:
                n_bars = 0
                try:
                    test_qc = self.qcodes[0] if self.qcodes else None
                    if test_qc:
                        raw = xtdata.get_market_data(["close"], [test_qc], "5m", now.strftime("%Y%m%d"), now.strftime("%Y%m%d"), fill_data=True)
                        if "close" in raw and test_qc in raw["close"].index:
                            n_bars = len(raw["close"].loc[test_qc].values)
                except Exception:
                    pass
                print(f"[{now:%H:%M:%S}] Heartbeat | {n_bars} bars today | {len(self.signals)} signals | {len(self.alerted)} alerts")

            time.sleep(interval)

    def _alert(self, sig: dict):
        """Print alert, send Feishu, save to file."""
        entry = sig['entry_price']
        stop = sig['stop_loss']
        t1 = sig['t1_target']
        t2 = sig['t2_target']
        stop_pct = (1 - stop / entry) * 100

        # Console
        print(f"\n{'='*60}")
        print(f">>> INTRADAY BREAKOUT SIGNAL <<<")
        print(f"{'='*60}")
        print(f"  Code:       {sig['code']}")
        print(f"  Time:       {sig['time']}")
        print(f"  Entry:      {entry:.2f} (buy at market)")
        print(f"  Stop loss:  {stop:.2f} (-{stop_pct:.1f}%)")
        print(f"  T1 +8%:     {t1:.2f} (sell 1/3)")
        print(f"  T2 +25%:    {t2:.2f} (sell 1/3)")
        print(f"  Trail:      -15% from peak (remaining 1/3)")
        print(f"  Gain:       {sig['gain_pct']:+.2f}%")
        print(f"  Vol ratio:  {sig['vol_ratio']:.2f}x")
        print(f"{'='*60}\n")

        # Feishu notification
        self._send_feishu(sig)

        # Save to signals file
        sig_file = PROJECT / "results" / "vcp" / "intraday_signals.json"
        sig_file.parent.mkdir(parents=True, exist_ok=True)
        existing = []
        if sig_file.exists():
            try:
                existing = json.loads(sig_file.read_text(encoding='utf-8'))
            except Exception:
                pass
        existing.append(sig)
        sig_file.write_text(json.dumps(existing, ensure_ascii=False, indent=2, default=str), encoding='utf-8')

    def _send_feishu(self, sig: dict):
        """Send breakout alert to Feishu webhook."""
        try:
            from stock_monitor.broker.config import FEISHU_WEBHOOK
            import requests

            if not FEISHU_WEBHOOK:
                return

            entry = sig['entry_price']
            stop = sig['stop_loss']
            t1 = sig['t1_target']
            t2 = sig['t2_target']

            card = {
                "msg_type": "interactive",
                "card": {
                    "header": {
                        "title": {"tag": "plain_text", "content": "🚀 VCP 盘中突破信号"},
                        "template": "red",
                    },
                    "elements": [
                        {
                            "tag": "div",
                            "text": {
                                "tag": "lark_md",
                                "content": (
                                    f"**{sig['code']}** 盘中放量突破！\n\n"
                                    f"⏰ 触发时间：**{sig['time']}**\n"
                                    f"📈 涨幅：**{sig['gain_pct']:+.2f}%** | 量比：**{sig['vol_ratio']:.2f}x**\n\n"
                                    f"💰 入场价：**{entry:.2f}**（市价买入）\n"
                                    f"🛑 止损：**{stop:.2f}**（-{round((1-stop/entry)*100,1)}%）\n"
                                    f"🎯 T1 +8%：**{t1:.2f}**（卖出 1/3）\n"
                                    f"🎯 T2 +25%：**{t2:.2f}**（卖出 1/3）\n"
                                    f"📐 剩余 1/3：移动止盈 -15%"
                                ),
                            },
                        },
                        {"tag": "hr"},
                        {
                            "tag": "note",
                            "elements": [{"tag": "plain_text", "content": "VCP v2.0 分时突破监控 | 自动信号"}],
                        },
                    ],
                },
            }

            resp = requests.post(FEISHU_WEBHOOK, json=card, timeout=10)
            if resp.status_code == 200:
                print(f"  [Feishu] Alert sent OK")
            else:
                print(f"  [Feishu] Send failed: {resp.status_code}")
        except Exception as e:
            print(f"  [Feishu] Error: {e}")


def get_vcp_monitor_codes() -> list[str]:
    """Get codes from latest VCP scan."""
    scan_file = PROJECT / "results" / "scan_latest.json"
    if scan_file.exists():
        data = json.loads(scan_file.read_text(encoding='utf-8'))
        codes = [s['code'] for s in data.get('vcp', [])]
        codes += [s['code'] for s in data.get('retreat', [])]
        return list(set(codes))
    return []


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="VCP Intraday Breakout Monitor")
    ap.add_argument("--codes", nargs="*", help="Stock codes to monitor")
    ap.add_argument("--all", action="store_true", help="Monitor all A-stocks (slow)")
    ap.add_argument("--interval", type=int, default=60, help="Scan interval in seconds")
    ap.add_argument("--once", action="store_true", help="Scan once and exit")
    args = ap.parse_args()

    codes = args.codes or []
    if not codes:
        codes = get_vcp_monitor_codes()

    if args.all:
        raw = xtdata.get_stock_list_in_sector("沪深A股")
        codes = [c.split(".")[0] for c in raw if "." in c and not c.split(".")[0].startswith(("8", "9"))]
        codes = codes[:500]  # Limit to 500 for performance

    if not codes:
        print("No codes to monitor. Run vcp_scanner first or use --codes")
        sys.exit(1)

    monitor = IntradayBreakoutMonitor(codes)

    if args.once:
        monitor.connect()
        monitor.download_today()
        new = monitor.scan()
        print(f"\nScan complete. {len(new)} new signals.")
        for sig in new:
            monitor._alert(sig)
    else:
        monitor.run_loop(interval=args.interval)
