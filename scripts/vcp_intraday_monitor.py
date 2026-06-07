"""VCP/Dragon Intraday Breakout Monitor — 5-min scan + 1-min confirm + Feishu push.

Usage:
    python scripts/vcp_intraday_monitor.py                    # auto-load from scan
    python scripts/vcp_intraday_monitor.py --codes 000807 300448
    python scripts/vcp_intraday_monitor.py --once             # scan once and exit
"""
import sys, time, json, argparse
from pathlib import Path
from datetime import datetime
from collections import defaultdict

PROJECT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, r"D:\国金证券QMT交易端\bin.x64")

import numpy as np
import requests
from xtquant import xtdata


class IntradayBreakoutMonitor:
    """5-min primary breakout detection + 1-min confirmation + Feishu alert."""

    def __init__(self, codes: list[str]):
        self.codes = codes
        self.qcodes = []
        for c in codes:
            c = c.split(".")[0] if "." in c else c
            suffix = ".SH" if c.startswith(("6", "5")) else ".SZ"
            self.qcodes.append(f"{c}{suffix}")

        self.prev_closes = {}
        self.alerted_5m = defaultdict(set)
        self.alerted_1m = defaultdict(set)
        self.signals = []
        self.today = datetime.now().strftime("%Y%m%d")

        # Feishu webhook
        self.webhook = None
        try:
            from stock_monitor.broker.config import FEISHU_WEBHOOK
            self.webhook = FEISHU_WEBHOOK
        except Exception:
            pass
        if not self.webhook:
            self.webhook = "https://open.feishu.cn/open-apis/bot/v2/hook/a1a0f54b-e873-40f6-9dcd-1ab915912096"

    def connect(self):
        xtdata.connect()
        print(f"[{datetime.now():%H:%M:%S}] QMT connected. Monitoring {len(self.codes)} stocks")
        print(f"  Feishu push: {'ON' if self.webhook else 'OFF'}")
        print(f"  Mode: 5-min scan + 1-min confirmation\n")

    def download_today(self):
        """Download today's 5-min and 1-min data for all monitored stocks."""
        today = datetime.now().strftime("%Y%m%d")
        self.today = today

        for i, qc in enumerate(self.qcodes):
            try:
                xtdata.download_history_data(qc, "5m", today, today)
                xtdata.download_history_data(qc, "1m", today, today)
            except Exception:
                pass
            if (i + 1) % 20 == 0:
                time.sleep(0.3)

        # Get yesterday's close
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

    def _check_1m_confirmation(self, code: str) -> dict | None:
        """Check 1-min bars for micro-structure confirmation.

        Returns confirmation strength dict or None if not confirmed.
        """
        qc = [q for c, q in zip(self.codes, self.qcodes) if c == code]
        if not qc:
            return None
        qc = qc[0]

        try:
            data = xtdata.get_market_data(
                ["close", "high", "low", "volume"],
                [qc], "1m", self.today, self.today, fill_data=True
            )
            if "close" not in data or qc not in data["close"].index:
                return None

            closes = data["close"].loc[qc].values
            highs = data["high"].loc[qc].values
            lows = data["low"].loc[qc].values
            volumes = data["volume"].loc[qc].values
            n = len(closes)

            if n < 5:
                return None

            # Check last 5 1-min bars
            last_5_close = closes[-5:]
            last_5_high = highs[-5:]
            last_5_low = lows[-5:]
            last_5_vol = volumes[-5:]

            # 1. Higher lows (uptrend micro-structure)
            lows_rising = all(last_5_low[i] <= last_5_low[i+1] for i in range(len(last_5_low)-2))

            # 2. Volume increasing (last 2 bars > avg of first 3)
            vol_early_avg = np.mean(last_5_vol[:3]) if len(last_5_vol) >= 3 else 0
            vol_late_avg = np.mean(last_5_vol[-2:]) if len(last_5_vol) >= 2 else 0
            vol_surging = vol_late_avg > vol_early_avg * 1.3 if vol_early_avg > 0 else True

            # 3. Close near high (bullish bars)
            last_bar_range = last_5_high[-1] - last_5_low[-1]
            close_position = (last_5_close[-1] - last_5_low[-1]) / last_bar_range if last_bar_range > 0 else 0.5

            # 4. Price acceleration (last bar gain > avg of previous bars)
            bar_gains = np.diff(last_5_close) / last_5_close[:-1] * 100
            last_gain = bar_gains[-1] if len(bar_gains) > 0 else 0
            avg_gain = np.mean(bar_gains[:-1]) if len(bar_gains) > 1 else 0
            accelerating = last_gain > avg_gain

            # Score the confirmation (0-100)
            score = 0
            if lows_rising: score += 30
            if vol_surging: score += 30
            if close_position > 0.6: score += 20
            if accelerating: score += 20

            return {
                "confirmed": score >= 40,
                "score": score,
                "lows_rising": lows_rising,
                "vol_surging": vol_surging,
                "close_position": round(close_position, 2),
                "accelerating": accelerating,
            }
        except Exception:
            return None

    def check_5m_breakout(self, code: str, bar_data: dict, bar_idx: int) -> dict | None:
        """5-min bar breakout detection (primary signal)."""
        prev_close = self.prev_closes.get(code)
        if prev_close is None or prev_close <= 0:
            return None

        close = bar_data['close']
        open_p = bar_data['open']
        high = bar_data['high']
        volume = bar_data['volume']
        vol_avg = bar_data.get('vol_avg_5', volume)

        # Gain from yesterday close >= 3%
        gain = (close - prev_close) / prev_close * 100
        if gain < 3.0:
            return None

        # Volume >= 1.5x recent average
        if vol_avg > 0 and volume / vol_avg < 1.5:
            return None

        # Bullish candle
        if close <= open_p:
            return None

        # Close in upper 40% of range
        bar_range = high - open_p if high > open_p else 0.01
        close_pos = (close - open_p) / bar_range if bar_range > 0 else 0
        if close_pos < 0.4:
            return None

        # VCP entry parameters
        atr = (high - open_p) * 2
        entry = close
        stop = max(entry - atr * 2, entry * 0.94)
        t1 = entry * 1.08
        t2 = entry * 1.25

        return {
            'code': code,
            'bar_idx': bar_idx,
            'time': datetime.now().strftime("%H:%M:%S"),
            'entry_price': round(entry, 2),
            'stop_loss': round(stop, 2),
            't1_target': round(t1, 2),
            't2_target': round(t2, 2),
            'gain_pct': round(gain, 2),
            'vol_ratio': round(volume / vol_avg, 2) if vol_avg > 0 else 0,
            'intraday': True,
            'period': '5m',
        }

    def scan(self) -> list[dict]:
        """Scan latest 5-min bars, confirm with 1-min, return confirmed signals."""
        new_signals = []

        for code, qc in zip(self.codes, self.qcodes):
            try:
                raw = xtdata.get_market_data(
                    ["close", "open", "high", "low", "volume"],
                    [qc], "5m", self.today, self.today, fill_data=True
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

                # Check latest 2 bars
                for offset in [0, 1]:
                    idx = n_bars - 1 - offset
                    if idx < 4 or idx in self.alerted_5m[code]:
                        continue

                    vol_avg_5 = np.mean(volumes[max(0, idx - 4):idx + 1])
                    bar_data = {
                        'close': closes[idx], 'open': opens[idx],
                        'high': highs[idx], 'volume': volumes[idx],
                        'vol_avg_5': vol_avg_5,
                    }

                    result = self.check_5m_breakout(code, bar_data, idx)
                    if not result:
                        continue

                    # 1-min confirmation
                    confirm = self._check_1m_confirmation(code)
                    if confirm:
                        result['confirm_score'] = confirm['score']
                        result['confirm_detail'] = {
                            'lows_rising': confirm['lows_rising'],
                            'vol_surging': confirm['vol_surging'],
                            'close_position': confirm['close_position'],
                            'accelerating': confirm['accelerating'],
                        }
                        if confirm['confirmed']:
                            result['confirmed'] = True
                        else:
                            result['confirmed'] = False
                    else:
                        result['confirm_score'] = 0
                        result['confirmed'] = False

                    self.alerted_5m[code].add(idx)
                    new_signals.append(result)

                    # Only alert once per stock per day for confirmed signals
                    if result['confirmed']:
                        break

            except Exception:
                pass

        # Sort: confirmed first, then by gain
        new_signals.sort(key=lambda x: (x['confirmed'], x['gain_pct']), reverse=True)
        return new_signals

    def run_loop(self, interval: int = 60):
        """Main monitoring loop."""
        self.connect()
        self.download_today()

        print(f"{'='*70}")
        print(f"INTRADAY BREAKOUT MONITOR ACTIVE")
        print(f"Monitoring: {len(self.codes)} stocks | Interval: {interval}s")
        print(f"5-min: Gain>=3% | Vol>=1.5x | Bullish | Close>40% range")
        print(f"1-min: Higher lows | Vol surging | Close near high | Acceleration")
        print(f"Entry: Immediate | Stop: -6% | T1:+8% | T2:+25% | Trail:-15%")
        print(f"Feishu: {'ON' if self.webhook else 'OFF'}")
        print(f"{'='*70}\n")

        while True:
            now = datetime.now()

            # Market hours check
            morning = (now.hour == 9 and now.minute >= 30) or now.hour == 10 or (now.hour == 11 and now.minute <= 30)
            afternoon = now.hour == 13 or now.hour == 14 or (now.hour == 15 and now.minute == 0)

            if now.weekday() >= 5:
                print(f"[{now:%H:%M:%S}] Weekend. Waiting...")
                time.sleep(300)
                continue

            if not (morning or afternoon):
                if now.hour < 9 or (now.hour == 9 and now.minute < 30):
                    wait = max(60, (9*3600+30*60) - (now.hour*3600+now.minute*60))
                    print(f"[{now:%H:%M:%S}] Pre-market. {wait//60}min to open...")
                    time.sleep(min(wait, 300))
                    continue
                elif now.hour == 12 or (now.hour == 11 and now.minute > 30):
                    print(f"[{now:%H:%M:%S}] Lunch break...")
                    time.sleep(300)
                    continue
                elif now.hour >= 15:
                    print(f"[{now:%H:%M:%S}] Market closed.")
                    break

            # Scan
            new = self.scan()
            for sig in new:
                self.signals.append(sig)
                self._alert(sig)

            # Heartbeat every 5 min
            if now.minute % 5 == 0 and now.second < interval:
                n_5m = 0
                try:
                    if self.qcodes:
                        raw = xtdata.get_market_data(["close"], [self.qcodes[0]], "5m",
                                                       now.strftime("%Y%m%d"), now.strftime("%Y%m%d"), fill_data=True)
                        if "close" in raw and self.qcodes[0] in raw["close"].index:
                            n_5m = len(raw["close"].loc[self.qcodes[0]].values)
                except Exception:
                    pass
                print(f"[{now:%H:%M:%S}] Heartbeat | {n_5m} 5-min bars | {len(self.signals)} signals today | {len(self.alerted_5m)} stocks alerted")

            time.sleep(interval)

    def _alert(self, sig: dict):
        """Console + Feishu alert."""
        entry = sig['entry_price']
        stop = sig['stop_loss']
        t1 = sig['t1_target']
        t2 = sig['t2_target']
        stop_pct = (1 - stop / entry) * 100
        confirmed = sig.get('confirmed', False)
        confirm_score = sig.get('confirm_score', 0)

        # Console
        status = "CONFIRMED" if confirmed else f"WEAK({confirm_score})"
        print(f"\n{'='*60}")
        print(f">>> BREAKOUT SIGNAL [{status}] <<<")
        print(f"  Code:       {sig['code']}")
        print(f"  Time:       5-min bar at {sig['time']}")
        print(f"  Entry:      {entry:.2f}")
        print(f"  Stop:       {stop:.2f} (-{stop_pct:.1f}%)")
        print(f"  T1 +8%:     {t1:.2f} | T2 +25%: {t2:.2f}")
        print(f"  Gain:       {sig['gain_pct']:+.2f}% | Vol: {sig['vol_ratio']:.2f}x")
        if 'confirm_detail' in sig:
            d = sig['confirm_detail']
            print(f"  1-min确认: 低点抬高={d['lows_rising']} 放量={d['vol_surging']} "
                  f"收盘位置={d['close_position']:.2f} 加速={d['accelerating']}")
        print(f"{'='*60}\n")

        # Feishu
        self._push_feishu(sig)

        # Save to file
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

    def _push_feishu(self, sig: dict):
        """Push breakout alert to Feishu webhook."""
        if not self.webhook:
            return

        entry = sig['entry_price']
        stop = sig['stop_loss']
        t1 = sig['t1_target']
        t2 = sig['t2_target']
        confirmed = sig.get('confirmed', False)
        confirm_score = sig.get('confirm_score', 0)

        emoji = "🚀" if confirmed else "👀"
        confirm_text = f"1分钟确认评分: **{confirm_score}/100**" if confirm_score > 0 else "1分钟数据不可用"

        try:
            card = {
                "msg_type": "interactive",
                "card": {
                    "header": {
                        "title": {"tag": "plain_text", "content": f"{emoji} 盘中突破信号 — {sig['code']}"},
                        "template": "red" if confirmed else "orange",
                    },
                    "elements": [
                        {
                            "tag": "div",
                            "text": {
                                "tag": "lark_md",
                                "content": (
                                    f"**{sig['code']}** 盘中放量突破！\n\n"
                                    f"⏰ 触发时间：**{sig['time']}**（5分钟K线）\n"
                                    f"📈 涨幅：**{sig['gain_pct']:+.2f}%** | 量比：**{sig['vol_ratio']:.2f}x**\n\n"
                                    f"💰 入场价：**{entry:.2f}**（市价买入）\n"
                                    f"🛑 止损：**{stop:.2f}**（-{round((1-stop/entry)*100,1)}%）\n"
                                    f"🎯 T1 +8%：**{t1:.2f}** | T2 +25%：**{t2:.2f}**\n"
                                    f"📐 剩余 1/3：移动止盈 -15%\n\n"
                                    f"📊 {confirm_text}"
                                ),
                            },
                        },
                        {"tag": "hr"},
                        {
                            "tag": "note",
                            "elements": [{"tag": "plain_text", "content": "VCP v2.0 | 5分钟主扫描 + 1分钟确认 | 自动信号"}],
                        },
                    ],
                },
            }
            resp = requests.post(self.webhook, json=card, timeout=10)
            if resp.status_code == 200:
                print(f"  [Feishu] Alert pushed OK")
            else:
                print(f"  [Feishu] Failed: {resp.status_code} {resp.text}")
        except Exception as e:
            print(f"  [Feishu] Error: {e}")


def get_monitor_codes() -> list[str]:
    """Get codes from unified scan + watchpool."""
    codes = []

    # Source 1: Latest scan results
    scan_file = PROJECT / "results" / "scan_latest.json"
    if scan_file.exists():
        data = json.loads(scan_file.read_text(encoding='utf-8'))
        codes += [s['code'] for s in data.get('vcp', [])]
        codes += [s['code'] for s in data.get('retreat', [])]

    # Source 2: Watchpool (manually added via UI)
    watchpool = PROJECT / "watchpool.txt"
    if watchpool.exists():
        for line in watchpool.read_text(encoding='utf-8').strip().split('\n'):
            if line:
                codes.append(line.split(',')[0])

    return list(set(codes))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="VCP/Dragon Intraday Breakout Monitor")
    ap.add_argument("--codes", nargs="*", help="Stock codes to monitor")
    ap.add_argument("--interval", type=int, default=60, help="Scan interval in seconds")
    ap.add_argument("--once", action="store_true", help="Scan once and exit")
    args = ap.parse_args()

    codes = args.codes or []
    if not codes:
        codes = get_monitor_codes()
        print(f"Loaded {len(codes)} codes from scan_latest.json")

    if not codes:
        print("No codes to monitor. Run unified_scan first or use --codes")
        print("  python scripts/unified_scan.py")
        sys.exit(1)

    monitor = IntradayBreakoutMonitor(codes)

    if args.once:
        monitor.connect()
        monitor.download_today()
        new = monitor.scan()
        print(f"\nScan complete: {len(new)} signals")
        for sig in new:
            monitor._alert(sig)
    else:
        monitor.run_loop(interval=args.interval)
