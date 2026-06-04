"""量价共振 · 实时流水线

Continuous pipeline:
  1. Every 5 min: scan all stocks for VCP signals
  2. New signals -> add to monitor pool
  3. Download 5-min data for new additions
  4. Every 30s: check all pool stocks for intraday breakout
  5. Breakout -> push to Feishu (DM + webhook)
  6. Triggered/expired signals -> remove from pool
"""
import sys, json, time
from pathlib import Path
from datetime import datetime
from collections import defaultdict

PROJECT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, r"D:\国金证券QMT交易端\bin.x64")

import numpy as np
import requests
from xtquant import xtdata


APP_ID = "cli_aa9720cb00389bc9"
APP_SECRET = "AQgHnbC5NoKz18HhEINgEdmU13dstRy0"


class LivePipeline:
    def __init__(self):
        self.pool = {}          # code -> {signal_info}
        self.alerted = set()    # (code, bar_idx) already alerted
        self.prev_closes = {}   # code -> yesterday close
        self.scan_count = 0
        self.breakout_count = 0
        self.kline_data = None  # Loaded once for pool cleanup
        from scripts.paper_trader import PaperTrader
        self.trader = PaperTrader()

    def log(self, msg):
        print(f"[{datetime.now():%H:%M:%S}] {msg}")

    # ── Feishu push ──
    def get_token(self):
        r = requests.post(
            "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
            json={"app_id": APP_ID, "app_secret": APP_SECRET}, timeout=10
        )
        return r.json().get("tenant_access_token", "")

    def push_dm(self, signal):
        try:
            cf = PROJECT / "data" / "feishu_chat.json"
            if not cf.exists(): return
            chat = json.loads(cf.read_text(encoding="utf-8"))
            token = self.get_token()
            card = json.dumps({
                "config": {"wide_screen_mode": True},
                "header": {"title": {"tag": "plain_text", "content": "🚀 分时突破！"}, "template": "red"},
                "elements": [{"tag": "div", "text": {"tag": "lark_md", "content": (
                    f"**{signal['code']} {signal.get('name','')}**\n\n"
                    f"⏰ {signal['time']}\n"
                    f"💰 入场: **{signal['entry_price']:.2f}**\n"
                    f"📈 涨幅: **{signal['gain_pct']:+.2f}%** | 量比: **{signal['vol_ratio']:.2f}x**\n\n"
                    f"🛑 止损: {signal['stop_loss']:.2f} (-{signal['stop_pct']:.1f}%)\n"
                    f"🎯 T1: {signal['t1_target']:.2f} | T2: {signal['t2_target']:.2f}"
                )}}],
            })
            requests.post(
                "https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id",
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json={"receive_id": chat["chat_id"], "msg_type": "interactive", "content": card},
                timeout=10,
            )
        except Exception as e:
            self.log(f"DM push error: {e}")

    def push_webhook(self, signal):
        try:
            from stock_monitor.broker.config import FEISHU_WEBHOOK
            if not FEISHU_WEBHOOK: return
            card = {
                "msg_type": "interactive",
                "card": {
                    "header": {"title": {"tag": "plain_text", "content": "🚀 分时突破信号！"}, "template": "red"},
                    "elements": [{"tag": "div", "text": {"tag": "lark_md", "content": (
                        f"**{signal['code']} {signal.get('name','')}**\n"
                        f"⏰ {signal['time']} | 📈 +{signal['gain_pct']:.2f}% | 📊 {signal['vol_ratio']:.2f}x\n"
                        f"💰 入场: {signal['entry_price']:.2f} | 🛑 止损: {signal['stop_loss']:.2f}\n"
                        f"🎯 T1: {signal['t1_target']:.2f} | T2: {signal['t2_target']:.2f}"
                    )}}],
                },
            }
            requests.post(FEISHU_WEBHOOK, json=card, timeout=10)
        except Exception:
            pass

    # ── VCP Scanner ──
    def scan_vcp(self):
        """Scan for VCP signals with pattern validity check (not date-based).

        VCP staleness: a pattern is expired if price broke above entry+3% (breakout done)
        or dropped below cup support (pattern failed). Otherwise still valid.
        """
        try:
            from stock_monitor.strategy.vcp import detect_vcp, VCPConfig
            import pickle
            with open('quant/cache/kline_all_qmt.pkl', 'rb') as f:
                all_data = pickle.load(f)
            with open('quant/cache/stock_meta.pkl', 'rb') as f:
                meta = pickle.load(f)

            cfg = VCPConfig()
            new_signals = []

            for code, df in all_data.items():
                if code in self.pool: continue
                if len(df) < 150: continue
                df = df.copy()
                df['date'] = df['date'].astype(str)
                df = df.tail(400).reset_index(drop=True)
                if len(df) < 150: continue

                m = meta.get(code, {})
                fv = m.get('float_volume', 0)
                n = len(df)
                current_close = df['close'].values[-1]

                for i in range(max(150, n-80), n, 5):
                    sub = df.iloc[:i+1]
                    try:
                        r = detect_vcp(sub, cfg)
                        if r and r['score'] >= 30 and r['contractions'] >= 1:
                            ep = r['entry_price']
                            mcap = float(ep * fv / 1e8) if fv > 0 else 0
                            if mcap < 10: continue
                            if r['cup_drop'] < 15 and r['vol_decline'] < 15: continue

                            # Pattern validity check (not date-based)
                            cup_low = r.get('cup_low', ep * 0.7)
                            # Pattern FAILED: price broke below support
                            if current_close < cup_low * 0.95:
                                continue
                            # Breakout ALREADY happened: price surged past entry
                            if current_close > ep * 1.05:
                                continue
                            # Pattern still valid — add to pool

                            new_signals.append({
                                'code': code,
                                'name': m.get('name', ''),
                                'score': r['score'],
                                'entry_price': ep,
                                'contractions': r['contractions'],
                                'cup_drop': r['cup_drop'],
                                'vol_decline': r['vol_decline'],
                                'sector': m.get('sector', ''),
                                'signal_date': str(df['date'].iloc[i]),
                                'cup_low': round(cup_low, 2),
                            })
                            break  # One signal per stock
                    except: pass

            return new_signals
        except Exception as e:
            self.log(f"VCP scan error: {e}")
            return []

    def scan_retreat(self):
        """Scan for fresh Retreat signals (limit-up pullback, today/yesterday only)."""
        try:
            from stock_monitor.strategy.retreat import detect_retreat_signal, RetreatConfig
            import pickle
            with open('quant/cache/kline_all_qmt.pkl', 'rb') as f: all_data = pickle.load(f)
            with open('quant/cache/stock_meta.pkl', 'rb') as f: meta = pickle.load(f)

            cfg = RetreatConfig()
            signals = []
            seen = set()
            today = datetime.now().strftime("%Y%m%d")
            cutoff = (datetime.now().strftime("%Y%m%d")[:-2] + str(int(datetime.now().strftime("%Y%m%d")[-2:]) - 2).zfill(2))  # 2 days ago

            for code, df in all_data.items():
                if code in self.pool: continue
                if len(df) < 150: continue
                df = df.copy(); df['date'] = df['date'].astype(str)
                df = df.tail(100).reset_index(drop=True)
                if len(df) < 30: continue
                m = meta.get(code, {})
                n = len(df)

                for i in range(max(20, n-15), n, 3):
                    sub = df.iloc[:i+1]
                    sig_date = str(df['date'].iloc[i])
                    if sig_date < cutoff: continue  # Freshness check
                    try:
                        r = detect_retreat_signal(sub, cfg)
                        if r and r['score'] >= cfg.min_score_filter:
                            lu = r.get('limit_up', {})
                            pb = r.get('pullback', {})
                            lu_date = lu.get('limit_up_date', '')
                            if lu_date < cutoff: continue  # Limit-up too old
                            key = (code, lu_date)
                            if key in seen: continue
                            seen.add(key)
                            signals.append({
                                'code': code, 'name': m.get('name', ''),
                                'type': 'Retreat', 'score': r['score'],
                                'entry_price': pb.get('entry_price', r.get('entry_price', 0)),
                                'limit_up_date': lu_date[:10],
                                'limit_up_gain': lu.get('limit_up_gain', 0),
                                'pullback_pct': pb.get('pullback_pct', 0),
                                'pullback_days': pb.get('pullback_days', 0),
                                'vol_shrink': pb.get('vol_shrink_ratio', 0),
                                'signal_date': sig_date,
                            })
                    except: pass
            return signals
        except Exception as e:
            self.log(f"Retreat scan error: {e}")
            return []

    def push_retreat_signals(self, signals):
        """Push 龙回潮 signals to Feishu DM + webhook (ready to enter)."""
        try:
            token = self.get_token()
            cf = PROJECT / "data" / "feishu_chat.json"
            for sig in signals[:5]:
                ep = sig['entry_price']
                stop = ep * 0.95
                # DM push
                if cf.exists():
                    chat = json.loads(cf.read_text(encoding="utf-8"))
                    card = json.dumps({
                        "config": {"wide_screen_mode": True},
                        "header": {"title": {"tag": "plain_text", "content": "🏰 龙回潮 · 入场信号"}, "template": "indigo"},
                        "elements": [{"tag": "div", "text": {"tag": "lark_md", "content": (
                            f"**{sig['code']} {sig['name']}** | Score:{sig['score']:.0f} | {sig.get('sector','')}\n\n"
                            f"涨停: {sig.get('limit_up_date','?')} +{sig.get('limit_up_gain',0):.1f}%\n"
                            f"回踩: -{sig.get('pullback_pct',0):.1f}% | 缩量: {sig.get('vol_shrink',0):.0%}\n\n"
                            f"💰 入场: **{ep:.2f}**\n"
                            f"🛑 止损: **{stop:.2f}** (-5%)\n"
                            f"🎯 T1: **{ep*1.05:.2f}** (+5% 卖50%)\n"
                            f"🎯 T2: **{ep*1.12:.2f}** (+12% 卖50%)\n"
                            f"📐 移动止盈: -12%"
                        )}}],
                    })
                    requests.post("https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id",
                        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                        json={"receive_id": chat["chat_id"], "msg_type": "interactive", "content": card}, timeout=10)
                # Webhook push
                self.push_webhook({
                    'code': sig['code'], 'name': sig['name'],
                    'time': sig.get('signal_date',''), 'entry_price': ep,
                    'stop_loss': stop, 'stop_pct': 5.0,
                    't1_target': round(ep*1.05,2), 't2_target': round(ep*1.12,2),
                    'gain_pct': sig.get('limit_up_gain',0), 'vol_ratio': sig.get('vol_shrink',0),
                })
                # Auto paper trade
                self.trader.open_position(sig['code'], sig['name'], ep, stop,
                    round(ep*1.05,2), round(ep*1.12,2), 'Dragon')
        except Exception as e:
            self.log(f"Retreat push error: {e}")

    # ── Intraday monitor ──
    def add_to_pool(self, signals):
        """Add new signals to monitoring pool and download 5-min data."""
        today = datetime.now().strftime("%Y%m%d")
        added = 0
        for sig in signals:
            code = sig['code']
            if code in self.pool: continue

            qc = f"{code}.SH" if code.startswith(("6", "5")) else f"{code}.SZ"
            try:
                xtdata.download_history_data(qc, "5m", today, today)

                # Get prev close
                daily = xtdata.get_market_data(["close"], [qc], "1d", "", today, count=2, fill_data=True)
                if "close" in daily and qc in daily["close"].index:
                    cvals = daily["close"].loc[qc].values
                    if len(cvals) >= 2:
                        self.prev_closes[code] = float(cvals[-2])

                self.pool[code] = sig
                added += 1
            except Exception as e:
                self.log(f"Add pool error {code}: {e}")

        if added:
            self.log(f"Added {added} to pool. Pool size: {len(self.pool)}")
            # Push notification about new VCP signals
            for sig in signals[:3]:
                try:
                    token = self.get_token()
                    cf = PROJECT / "data" / "feishu_chat.json"
                    if cf.exists():
                        chat = json.loads(cf.read_text(encoding="utf-8"))
                        ep = sig['entry_price']
                        card = json.dumps({
                            "config": {"wide_screen_mode": True},
                            "header": {"title": {"tag": "plain_text", "content": "📐 VCP 入库 · 分时监控中"}, "template": "blue"},
                            "elements": [{"tag": "div", "text": {"tag": "lark_md", "content": (
                                f"**{sig['code']} {sig['name']}** | Score:{sig['score']:.0f} | {sig.get('sector','')}\n\n"
                                f"形态: {sig['contractions']}次收缩 | 杯深{sig['cup_drop']}% | 量缩{sig['vol_decline']}%\n"
                                f"参考入场: **{ep:.2f}**\n\n"
                                f"⏳ 等待分时突破确认 (涨幅≥3% + 放量≥1.5x)\n"
                                f"触发后推送精确买卖点"
                            )}}],
                        })
                        requests.post(
                            "https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id",
                            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                            json={"receive_id": chat["chat_id"], "msg_type": "text", "content": msg},
                            timeout=10,
                        )
                except: pass

    def check_breakouts(self):
        """Check all pool stocks for intraday breakout."""
        today = datetime.now().strftime("%Y%m%d")
        triggered = []

        for code, sig in list(self.pool.items()):
            qc = f"{code}.SH" if code.startswith(("6", "5")) else f"{code}.SZ"
            try:
                raw = xtdata.get_market_data(
                    ["close", "open", "high", "volume"],
                    [qc], "5m", today, today, fill_data=True
                )
                if "close" not in raw or qc not in raw["close"].index: continue

                closes = raw["close"].loc[qc].values
                opens = raw["open"].loc[qc].values
                highs = raw["high"].loc[qc].values
                vols = raw["volume"].loc[qc].values
                prev_close = self.prev_closes.get(code)
                if not prev_close or prev_close <= 0: continue

                for offset in [0, 1]:
                    idx = len(closes) - 1 - offset
                    if idx < 4: continue
                    bar_key = f"{code}_{idx}"
                    if bar_key in self.alerted: continue

                    gain = (closes[idx] - prev_close) / prev_close * 100
                    vol_avg = np.mean(vols[max(0, idx-4):idx+1])
                    vol_ratio = vols[idx] / vol_avg if vol_avg > 0 else 0

                    if gain >= 3.0 and vol_ratio >= 1.5 and closes[idx] > opens[idx]:
                        entry = closes[idx]
                        stop = max(entry * 0.94, entry - (highs[idx] - opens[idx]) * 2.5)
                        signal = {
                            "code": code,
                            "name": sig.get("name", ""),
                            "time": datetime.now().strftime("%H:%M:%S"),
                            "entry_price": round(entry, 2),
                            "stop_loss": round(stop, 2),
                            "stop_pct": round((1 - stop / entry) * 100, 1),
                            "t1_target": round(entry * 1.08, 2),
                            "t2_target": round(entry * 1.25, 2),
                            "gain_pct": round(gain, 2),
                            "vol_ratio": round(vol_ratio, 2),
                        }

                        self.log(f">>> BREAKOUT: {code} @ {entry:.2f} (+{gain:.1f}%)")
                        self.push_dm(signal)
                        self.push_webhook(signal)
                        self.alerted.add(bar_key)
                        triggered.append(code)
                        self.breakout_count += 1
                        # Auto paper trade
                        self.trader.open_position(code, sig.get('name',''), entry,
                            signal['stop_loss'], signal['t1_target'], signal['t2_target'], 'VCP')

            except Exception: pass

        # Remove triggered stocks from pool
        for code in triggered:
            self.pool.pop(code, None)

    # ── Daily cache update ──
    def update_daily_cache(self):
        """Update kline cache with latest QMT daily data."""
        try:
            import pickle
            cache_path = PROJECT / "quant" / "cache" / "kline_all_qmt.pkl"
            if not cache_path.exists(): return False

            with open(cache_path, 'rb') as f:
                all_data = pickle.load(f)

            today = datetime.now().strftime("%Y%m%d")
            codes = list(all_data.keys())
            qcodes = []
            for c in codes:
                qcodes.append(f"{c}.SH" if c.startswith(("6", "5")) else f"{c}.SZ")

            updated = 0
            for code, qc in zip(codes, qcodes):
                try:
                    xtdata.download_history_data(qc, "1d", today, today)
                    raw = xtdata.get_market_data(["close","high","low","open","volume"], [qc], "1d", today, today, fill_data=True)
                    if "close" not in raw or qc not in raw["close"].index: continue

                    df = all_data[code]
                    df['date'] = df['date'].astype(str)
                    new_dates = list(raw["close"].columns)
                    for di, d in enumerate(new_dates):
                        if d not in df['date'].values:
                            row = {"date": d, "code": code}
                            for f in ["open","high","low","close","volume"]:
                                if f in raw and qc in raw[f].index:
                                    row[f] = float(raw[f].loc[qc].iloc[di])
                            if "close" in row and not np.isnan(row["close"]):
                                df.loc[len(df)] = row
                                updated += 1
                except: pass

            with open(cache_path, 'wb') as f:
                pickle.dump(all_data, f)
            return True
        except Exception as e:
            self.log(f"Cache update error: {e}")
            return False

    # ── Main loop ──
    def run(self):
        xtdata.connect()
        self.log("Live Pipeline started")

        # Load kline data once for pool cleanup
        import pickle
        with open(PROJECT / 'quant' / 'cache' / 'kline_all_qmt.pkl', 'rb') as f:
            self.kline_data = pickle.load(f)

        # Update cache at start
        self.log("Updating daily cache...")
        self.update_daily_cache()
        self.log(f"Cache updated. Scan every 5min | Monitor every 30s")

        last_scan = 0
        cache_updated_today = True
        SCAN_INTERVAL = 300  # 5 minutes
        MONITOR_INTERVAL = 30  # 30 seconds

        while True:
            now = datetime.now()

            # Check market hours
            if now.weekday() >= 5:
                time.sleep(60)
                continue
            if now.hour < 9 or (now.hour == 9 and now.minute < 25):
                # Before market: update cache once
                if not cache_updated_today:
                    self.log("Pre-market cache update...")
                    self.update_daily_cache()
                    cache_updated_today = True
                time.sleep(60)
                continue
            if now.hour >= 15 and now.minute > 1:
                self.log("Market closed. Sending daily summary...")
                # Push daily summary
                s = self.trader.get_summary()
                text = f"收盘日报\n资金: {s['capital']:,.0f} | 收益: {s['total_return']:+.1f}%\n持仓: {s['positions']} | 已平: {s['closed_trades']} | 胜率: {s['win_rate']}%\n今日扫描: {self.scan_count}次 | 突破: {self.breakout_count}次"
                try:
                    token = self.get_token()
                    cf = PROJECT / "data" / "feishu_chat.json"
                    if cf.exists():
                        import json
                        cid = json.loads(open(cf, encoding='utf-8').read())['chat_id']
                        requests.post(f'https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id',
                            headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'},
                            json={'receive_id': cid, 'msg_type': 'text', 'content': json.dumps({"text": text})}, timeout=10)
                except: pass
                self.log("Pipeline stopped.")
                break

            # Clean pool: remove stocks where VCP pattern is no longer valid
            expired = []
            for code, sig in list(self.pool.items()):
                df = self.kline_data.get(code)
                if df is None:
                    expired.append(code); continue
                df = df.copy(); df['date'] = df['date'].astype(str)
                df = df.tail(50)
                if len(df) < 10:
                    expired.append(code); continue
                current_close = df['close'].values[-1]
                cup_low = sig.get('cup_low', sig['entry_price'] * 0.7)
                # Pattern invalid: price collapsed below support OR already broke out
                if current_close < cup_low * 0.95:
                    expired.append(code)
                    self.log(f"Stale (failed): {code} close={current_close:.2f} < cup_low*0.95={cup_low*0.95:.2f}")
                elif current_close > sig['entry_price'] * 1.08:
                    expired.append(code)
                    self.log(f"Stale (broke out): {code} close={current_close:.2f} > entry*1.08={sig['entry_price']*1.08:.2f}")
            for c in expired:
                self.pool.pop(c, None)

            # Periodic scan
            if time.time() - last_scan > SCAN_INTERVAL:
                vcp_sigs = self.scan_vcp()
                retreat_sigs = self.scan_retreat()

                # VCP -> add to intraday monitor pool
                if vcp_sigs:
                    self.log(f"VCP: {len(vcp_sigs)} new signals")
                    self.add_to_pool(vcp_sigs)

                # Retreat -> push immediately (already at entry point)
                if retreat_sigs:
                    self.log(f"Retreat: {len(retreat_sigs)} new signals")
                    self.push_retreat_signals(retreat_sigs)

                last_scan = time.time()
                self.scan_count += 1

            # Continuous monitoring
            if self.pool:
                self.check_breakouts()

            # Heartbeat
            if now.minute % 5 == 0 and now.second < 30:
                self.log(f"Heartbeat | Pool:{len(self.pool)} | Scans:{self.scan_count} | Breakouts:{self.breakout_count}")

            time.sleep(MONITOR_INTERVAL)


if __name__ == "__main__":
    pipeline = LivePipeline()
    pipeline.run()
