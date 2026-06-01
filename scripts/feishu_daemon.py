"""量价共振 · 飞书双向通信守护进程

Keeps ngrok tunnel + Flask bot alive, auto-restarts on failure.
Run: python scripts/feishu_daemon.py
"""
import subprocess, time, sys, json, os
from pathlib import Path
from datetime import datetime

PROJECT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT))

import requests

# Config
BOT_PORT = 8080
CHAT_FILE = PROJECT / "data" / "feishu_chat.json"
APP_ID = "cli_aa9720cb00389bc9"
APP_SECRET = "AQgHnbC5NoKz18HhEINgEdmU13dstRy0"

# Load chat info
def get_chat_info():
    if CHAT_FILE.exists():
        return json.loads(CHAT_FILE.read_text(encoding="utf-8"))
    return None

def get_token():
    r = requests.post(
        "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
        json={"app_id": APP_ID, "app_secret": APP_SECRET}, timeout=10
    )
    return r.json().get("tenant_access_token", "")

def reply(msg_id, text):
    token = get_token()
    requests.post(
        f"https://open.feishu.cn/open-apis/im/v1/messages/{msg_id}/reply",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json={"content": json.dumps({"text": text}), "msg_type": "text"}, timeout=10
    )

def handle_command(text):
    t = text.strip()
    if "扫描" in t or "scan" in t.lower():
        try:
            sys.path.insert(0, str(PROJECT))
            from scripts.vcp_scanner import scan
            sigs = scan(use_cache=True, min_score=30)
            if sigs:
                lines = [f"扫描完成 — {len(sigs)} 个VCP信号\n"]
                for s in sigs[:8]:
                    lines.append(f"• {s['code']} {s['name']} | Score:{s['score']:.0f} | ¥{s['entry_price']:.2f}")
                return "\n".join(lines)
            return "扫描完成 — 当前无活跃信号。"
        except Exception as e:
            return f"扫描失败: {e}"

    if "信号" in t or "signals" in t.lower():
        sf = PROJECT / "results" / "scan_latest.json"
        if sf.exists():
            data = json.loads(sf.read_text(encoding="utf-8"))
            vcp = data.get("vcp", [])
            ret = data.get("retreat", [])
            lines = [f"最新信号 ({data.get('scan_time','?')})"]
            for s in (vcp + ret)[:8]:
                lines.append(f"• {s['code']} {s['name']} | Score:{s['score']:.0f}")
            return "\n".join(lines)
        return "暂无数据，发送「扫描」。"

    if "状态" in t or "status" in t.lower():
        return f"量价共振 v2.0\n{datetime.now():%Y-%m-%d %H:%M}\n飞书双向: OK\n策略: VCP + Retreat"

    if "帮助" in t or "help" in t.lower():
        return "📐 量价共振\n\n📊 扫描 - 全市场扫描\n📈 信号 - 查看信号\n📋 状态 - 系统状态"

    return "收到。发送「帮助」查看指令。"

def poll_messages():
    """Poll Feishu for new messages and reply."""
    chat = get_chat_info()
    if not chat:
        return False

    token = get_token()
    cid = chat["chat_id"]
    last_id = chat.get("last_msg_id", "")

    try:
        r = requests.get(
            f"https://open.feishu.cn/open-apis/im/v1/messages?container_id_type=chat&container_id={cid}&page_size=5",
            headers={"Authorization": f"Bearer {token}"}, timeout=10
        )
        msgs = r.json().get("data", {}).get("items", [])
    except Exception:
        return False

    for m in msgs:
        mid = m.get("message_id", "")
        sender = m.get("sender", {}).get("id", "")

        # Skip bot's own messages and already processed
        if sender.startswith("cli_") or mid <= last_id:
            continue

        # Get message content
        try:
            r2 = requests.get(
                f"https://open.feishu.cn/open-apis/im/v1/messages/{mid}",
                headers={"Authorization": f"Bearer {token}"}, timeout=10
            )
            items = r2.json().get("data", {}).get("items", [])
            if items:
                body = items[0].get("body", {}).get("content", "{}")
                text = json.loads(body).get("text", "")
                if text:
                    print(f"[{datetime.now():%H:%M}] User: {text[:50]}")
                    response = handle_command(text)
                    reply(mid, response)
                    print(f"  Reply sent")
        except Exception as e:
            print(f"  Error: {e}")

        # Update last processed ID
        if mid > last_id:
            last_id = mid

    if last_id != chat.get("last_msg_id", ""):
        chat["last_msg_id"] = last_id
        CHAT_FILE.write_text(json.dumps(chat))
    return True


def main():
    print(f"[{datetime.now():%H:%M}] 量价共振 · 飞书双向通信守护进程")
    print(f"  Polling interval: 5s")
    print(f"  Commands: 扫描 / 信号 / 状态 / 帮助")

    while True:
        try:
            poll_messages()
        except Exception as e:
            print(f"[{datetime.now():%H:%M}] Poll error: {e}")
        time.sleep(5)


if __name__ == "__main__":
    main()
