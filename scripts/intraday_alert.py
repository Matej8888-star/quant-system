"""量价共振 · 分时突破预警 — 盘中监控VCP信号池，触发瞬间飞书推送"""
import sys, json, time
from pathlib import Path
from datetime import datetime

PROJECT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, r"D:\国金证券QMT交易端\bin.x64")

import numpy as np
import requests
from xtquant import xtdata


def get_monitor_codes():
    """Get VCP signal codes from latest scan."""
    sf = PROJECT / "results" / "scan_latest.json"
    if sf.exists():
        data = json.loads(sf.read_text(encoding="utf-8"))
        codes = [s["code"] for s in data.get("vcp", [])]
        codes += [s["code"] for s in data.get("retreat", [])]
        return list(set(codes))
    return []


def send_alert_webhook(signal):
    """Push to Feishu group via webhook."""
    try:
        from stock_monitor.broker.config import FEISHU_WEBHOOK
        if not FEISHU_WEBHOOK: return
        card = {
            "msg_type": "interactive",
            "card": {
                "header": {"title": {"tag": "plain_text", "content": "🚀 分时突破信号！"}, "template": "red"},
                "elements": [{
                    "tag": "div", "text": {"tag": "lark_md", "content": (
                        f"**{signal['code']}** 盘中放量突破！\n\n"
                        f"⏰ {signal['time']}\n"
                        f"💰 入场: **{signal['entry_price']:.2f}**\n"
                        f"📈 涨幅: **{signal['gain_pct']:+.2f}%**\n"
                        f"📊 量比: **{signal['vol_ratio']:.2f}x**\n\n"
                        f"🛑 止损: {signal['stop_loss']:.2f} (-{signal['stop_pct']:.1f}%)\n"
                        f"🎯 T1 +8%: {signal['t1_target']:.2f}\n"
                        f"🎯 T2 +25%: {signal['t2_target']:.2f}"
                    )},
                }, {"tag": "hr"}, {"tag": "note", "elements": [{"tag": "plain_text", "content": "量价共振 v2.0 | 分时突破监控"}]}],
            },
        }
        requests.post(FEISHU_WEBHOOK, json=card, timeout=10)
    except Exception:
        pass


def send_alert_dm(signal):
    """Push to Feishu DM via bot API."""
    try:
        cf = PROJECT / "data" / "feishu_chat.json"
        if not cf.exists(): return
        chat = json.loads(cf.read_text(encoding="utf-8"))
        APP_ID = "cli_aa9720cb00389bc9"
        APP_SECRET = "AQgHnbC5NoKz18HhEINgEdmU13dstRy0"

        r = requests.post("https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
            json={"app_id": APP_ID, "app_secret": APP_SECRET}, timeout=10)
        token = r.json()["tenant_access_token"]

        card = json.dumps({
            "config": {"wide_screen_mode": True},
            "header": {"title": {"tag": "plain_text", "content": "🚀 分时突破信号！"}, "template": "red"},
            "elements": [{
                "tag": "div", "text": {"tag": "lark_md", "content": (
                    f"**{signal['code']}** 盘中放量突破！\n\n"
                    f"⏰ {signal['time']}\n"
                    f"💰 入场: **{signal['entry_price']:.2f}**\n"
                    f"📈 涨幅: **{signal['gain_pct']:+.2f}%** | 量比: **{signal['vol_ratio']:.2f}x**\n\n"
                    f"🛑 止损: {signal['stop_loss']:.2f} | T1: {signal['t1_target']:.2f} | T2: {signal['t2_target']:.2f}"
                )},
            }],
        })

        requests.post(
            "https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={"receive_id": chat["chat_id"], "msg_type": "interactive", "content": card},
            timeout=10,
        )
    except Exception:
        pass


def run():
    codes = get_monitor_codes()
    if not codes:
        print(f"[{datetime.now():%H:%M}] No VCP signals to monitor. Run scan first.")
        return

    qcodes = []
    for c in codes:
        c = c.split(".")[0] if "." in c else c
        qcodes.append(f"{c}.SH" if c.startswith(("6", "5")) else f"{c}.SZ")

    xtdata.connect()
    today = datetime.now().strftime("%Y%m%d")

    # Download today's 5-min data
    for qc in qcodes:
        try: xtdata.download_history_data(qc, "5m", today, today)
        except: pass

    # Get prev closes
    prev_closes = {}
    for code, qc in zip(codes, qcodes):
        try:
            daily = xtdata.get_market_data(["close"], [qc], "1d", "", today, count=2, fill_data=True)
            if "close" in daily and qc in daily["close"].index:
                cvals = daily["close"].loc[qc].values
                if len(cvals) >= 2:
                    prev_closes[code] = float(cvals[-2])
        except: pass

    alerted = set()
    print(f"[{datetime.now():%H:%M}] Monitoring {len(codes)} VCP stocks...")

    while True:
        now = datetime.now()
        if now.hour >= 15 and now.minute > 1:
            print(f"[{now:%H:%M}] Market closed.")
            break
        if now.weekday() >= 5:
            print(f"[{now:%H:%M}] Weekend.")
            break

        for code, qc in zip(codes, qcodes):
            try:
                raw = xtdata.get_market_data(["close", "open", "high", "volume"], [qc], "5m", today, today, fill_data=True)
                if "close" not in raw or qc not in raw["close"].index: continue

                closes = raw["close"].loc[qc].values
                opens = raw["open"].loc[qc].values
                highs = raw["high"].loc[qc].values
                vols = raw["volume"].loc[qc].values

                prev_close = prev_closes.get(code)
                if not prev_close or prev_close <= 0: continue

                # Check last 2 bars
                for offset in [0, 1]:
                    idx = len(closes) - 1 - offset
                    if idx < 4: continue
                    bar_key = f"{code}_{idx}"
                    if bar_key in alerted: continue

                    gain = (closes[idx] - prev_close) / prev_close * 100
                    vol_avg = np.mean(vols[max(0, idx-4):idx+1])
                    vol_ratio = vols[idx] / vol_avg if vol_avg > 0 else 0

                    # Breakout conditions
                    if gain >= 3.0 and vol_ratio >= 1.5 and closes[idx] > opens[idx]:
                        entry = closes[idx]
                        stop = max(entry * 0.94, entry - (highs[idx] - opens[idx]) * 2)
                        signal = {
                            "code": code,
                            "time": now.strftime("%H:%M:%S"),
                            "entry_price": round(entry, 2),
                            "stop_loss": round(stop, 2),
                            "stop_pct": round((1 - stop / entry) * 100, 1),
                            "t1_target": round(entry * 1.08, 2),
                            "t2_target": round(entry * 1.25, 2),
                            "gain_pct": round(gain, 2),
                            "vol_ratio": round(vol_ratio, 2),
                        }
                        print(f"\n>>> BREAKOUT: {code} @ {entry:.2f} (+{gain:.1f}%)")
                        send_alert_webhook(signal)
                        send_alert_dm(signal)
                        alerted.add(bar_key)

            except Exception: pass

        time.sleep(30)  # Check every 30 seconds


if __name__ == "__main__":
    run()
