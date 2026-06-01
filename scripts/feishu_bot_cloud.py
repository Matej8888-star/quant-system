"""量价共振 · 飞书机器人（云部署版）

Deploy: Push to Render/Railway, set env vars, Feishu callback URL -> https://<app>.onrender.com/feishu/event
"""
import sys, os, json, time
from pathlib import Path
from datetime import datetime

PROJECT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT))

from flask import Flask, request, jsonify
import requests

app = Flask(__name__)

APP_ID = os.getenv("FEISHU_APP_ID", "cli_aa9720cb00389bc9")
APP_SECRET = os.getenv("FEISHU_APP_SECRET", "AQgHnbC5NoKz18HhEINgEdmU13dstRy0")

TOKEN = None
TOKEN_EXPIRES = 0


def get_token():
    global TOKEN, TOKEN_EXPIRES
    now = time.time()
    if TOKEN and now < TOKEN_EXPIRES - 60:
        return TOKEN
    resp = requests.post(
        "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
        json={"app_id": APP_ID, "app_secret": APP_SECRET}, timeout=10
    )
    data = resp.json()
    TOKEN = data.get("tenant_access_token", "")
    TOKEN_EXPIRES = now + data.get("expire", 3600)
    return TOKEN


def reply(msg_id, text):
    requests.post(
        f"https://open.feishu.cn/open-apis/im/v1/messages/{msg_id}/reply",
        headers={"Authorization": f"Bearer {get_token()}", "Content-Type": "application/json"},
        json={"content": json.dumps({"text": text}), "msg_type": "text"}, timeout=10
    )


def handle(text):
    t = text.strip()
    if "扫描" in t or "scan" in t.lower():
        try:
            from scripts.vcp_scanner import scan
            sigs = scan(use_cache=True, min_score=30)
            if sigs:
                lines = [f"扫描完成 — {len(sigs)} 个VCP信号\n"]
                for s in sigs[:8]:
                    lines.append(f"• {s['code']} {s['name']} | Score:{s['score']:.0f} | ¥{s['entry_price']:.2f}")
                return "\n".join(lines)
            return "扫描完成 — 当前无活跃VCP信号。"
        except Exception as e:
            return f"扫描失败: {e}"

    if "信号" in t or "signals" in t.lower():
        sf = PROJECT / "results" / "scan_latest.json"
        if sf.exists():
            data = json.loads(sf.read_text(encoding="utf-8"))
            v = data.get("vcp", [])
            r = data.get("retreat", [])
            lines = [f"最新信号 ({data.get('scan_time','?')})\nVCP: {len(v)} | Retreat: {len(r)}\n"]
            for s in (v + r)[:8]:
                lines.append(f"• {s['code']} {s['name']} | {s.get('signal_type','?')} | Score:{s['score']:.0f}")
            return "\n".join(lines)
        return "暂无扫描数据，请先发送「扫描」。"

    if "状态" in t or "status" in t.lower():
        return f"系统在线 ✅\n时间: {datetime.now():%Y-%m-%d %H:%M}\n策略: VCP + Retreat\n信号: 发送「扫描」查看"

    if "帮助" in t or "help" in t.lower():
        return "📐 量价共振系统\n\n📊 扫描 - 全市场扫描\n📈 信号 - 查看信号\n📋 状态 - 系统状态\n📤 帮助 - 本菜单"

    if "你好" in t or "nihao" in t.lower():
        return "你好！发送「扫描」查看信号，发送「帮助」查看指令。"

    return f"收到。「帮助」查看指令。"


@app.route("/feishu/event", methods=["POST"])
def event():
    body = request.json
    if not body:
        return jsonify({"code": 0})

    # URL verification
    if body.get("type") == "url_verification":
        return jsonify({"challenge": body.get("challenge", "")})

    # Message event
    header = body.get("header", {})
    evt = body.get("event", {})

    if header.get("event_type") == "im.message.receive_v1":
        msg = evt.get("message", {})
        if msg.get("message_type") == "text":
            content = msg.get("content", "{}")
            try:
                text = json.loads(content).get("text", "")
            except Exception:
                text = ""
            if text:
                print(f"[{datetime.now():%H:%M}] {text[:50]}")
                reply(msg["message_id"], handle(text))

    return jsonify({"code": 0})


@app.route("/health")
def health():
    return jsonify({"status": "ok", "time": datetime.now().isoformat()})


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8080"))
    print(f"Feishu Bot starting on port {port}")
    app.run(host="0.0.0.0", port=port)
