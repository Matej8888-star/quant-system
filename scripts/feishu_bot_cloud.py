"""量价共振 · 飞书机器人（云部署版）- Minimal dependencies"""
import os, json, time
from datetime import datetime
from flask import Flask, request, jsonify
import requests

app = Flask(__name__)
APP_ID = os.getenv("FEISHU_APP_ID", "cli_aa9720cb00389bc9")
APP_SECRET = os.getenv("FEISHU_APP_SECRET", "AQgHnbC5NoKz18HhEINgEdmU13dstRy0")

_token = None
_token_exp = 0

def get_token():
    global _token, _token_exp
    now = time.time()
    if _token and now < _token_exp - 60:
        return _token
    r = requests.post("https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
        json={"app_id": APP_ID, "app_secret": APP_SECRET}, timeout=10)
    d = r.json()
    _token = d.get("tenant_access_token", "")
    _token_exp = now + d.get("expire", 3600)
    return _token

def reply(msg_id, text):
    requests.post(f"https://open.feishu.cn/open-apis/im/v1/messages/{msg_id}/reply",
        headers={"Authorization": f"Bearer {get_token()}", "Content-Type": "application/json"},
        json={"content": json.dumps({"text": text}), "msg_type": "text"}, timeout=10)

def handle(text):
    t = text.strip()
    if "扫描" in t or "scan" in t.lower():
        return "扫描功能需本地执行。云端版本提供以下指令:\n\n📈 信号 - 查看信号\n📋 状态 - 系统状态\n📤 帮助 - 查看指令\n\n本地运行 python scripts/vcp_scanner.py --save"
    if "信号" in t:
        return "最新信号请本地运行扫描后查看 results/scan_latest.json"
    if "状态" in t:
        return f"量价共振 Cloud ✅\n{datetime.now():%Y-%m-%d %H:%M}\n24x7 在线"
    if "帮助" in t or "help" in t.lower():
        return "量价共振 · 飞书机器人\n\n📊 扫描 - 扫描信号(需本地)\n📈 信号 - 查看信号\n📋 状态 - 系统状态\n📤 帮助 - 本菜单"
    if "你好" in t or "hi" in t.lower():
        return "你好！发送「帮助」查看可用指令。"
    return "收到。发送「帮助」查看指令。"

@app.route("/feishu/event", methods=["POST"])
def event():
    body = request.json or {}
    if body.get("type") == "url_verification":
        return jsonify({"challenge": body.get("challenge", "")})
    h = body.get("header", {})
    evt = body.get("event", {})
    if h.get("event_type") == "im.message.receive_v1":
        msg = evt.get("message", {})
        if msg.get("message_type") == "text":
            try:
                text = json.loads(msg.get("content", "{}")).get("text", "")
                if text:
                    reply(msg["message_id"], handle(text))
            except: pass
    return jsonify({"code": 0})

@app.route("/health")
def health():
    return jsonify({"status": "ok", "time": datetime.now().isoformat()})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8080")))
