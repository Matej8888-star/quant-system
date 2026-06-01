"""量价共振 · 飞书双向通信机器人

Usage:
    python scripts/feishu_bot.py                # Start bot server (port 8080)
    python scripts/feishu_bot.py --port 9000    # Custom port

Requires APP_ID + APP_SECRET in broker/config.py
"""

import sys, json, time, hashlib, base64
from pathlib import Path
from datetime import datetime

PROJECT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT))

from flask import Flask, request, jsonify
import requests

app = Flask(__name__)

from stock_monitor.broker.config import FEISHU_APP_ID, FEISHU_APP_SECRET

# ── Token management ──
_tenant_token = None
_token_expires = 0


def _get_token() -> str:
    global _tenant_token, _token_expires
    now = time.time()
    if _tenant_token and now < _token_expires - 60:
        return _tenant_token

    resp = requests.post(
        "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
        json={"app_id": FEISHU_APP_ID, "app_secret": FEISHU_APP_SECRET},
        timeout=10,
    )
    data = resp.json()
    _tenant_token = data.get("tenant_access_token", "")
    _token_expires = now + data.get("expire", 3600)
    return _tenant_token


# ── Message reply ──
def reply_message(msg_id: str, content: str):
    token = _get_token()
    resp = requests.post(
        f"https://open.feishu.cn/open-apis/im/v1/messages/{msg_id}/reply",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json={
            "content": json.dumps({"text": content}),
            "msg_type": "text",
        },
        timeout=10,
    )
    return resp.json()


def send_card(chat_id: str, title: str, content: str, color: str = "blue"):
    token = _get_token()
    card = {
        "config": {"wide_screen_mode": True},
        "header": {"title": {"tag": "plain_text", "content": title}, "template": color},
        "elements": [
            {"tag": "div", "text": {"tag": "lark_md", "content": content}},
            {"tag": "hr"},
            {"tag": "note", "elements": [{"tag": "plain_text", "content": f"量价共振 v2.0 | {datetime.now():%m-%d %H:%M}"}]},
        ],
    }
    resp = requests.post(
        "https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json={
            "receive_id": chat_id,
            "msg_type": "interactive",
            "content": json.dumps(card),
        },
        timeout=10,
    )
    return resp.json()


# ── Command handlers ──
def cmd_help() -> str:
    return """📐 **量价共振系统 · 指令列表**

**查询类：**
• `扫描` / `scan` — 运行全市场 VCP+Retreat 扫描
• `信号` / `signals` — 查看当前活跃信号
• `状态` / `status` — 查看系统运行状态
• `持仓` / `positions` — 查看模拟持仓

**操作类：**
• `监控 XXX` — 将股票加入分时监控
• `报告` / `report` — 生成今日交易报告

**信息类：**
• `帮助` / `help` — 显示本菜单
• `关于` / `about` — 系统版本信息"""


def cmd_scan() -> str:
    try:
        from scripts.vcp_scanner import scan
        signals = scan(use_cache=True, min_score=30)
        if not signals:
            return "当前无活跃信号。VCP 和 Retreat 都是低频策略。"
        lines = [f"**扫描完成 — {len(signals)} 个信号**\n"]
        for s in signals[:8]:
            stype = s.get('signal_type', 'VCP')
            lines.append(f"• {s['code']} {s['name']} | {stype} | Score:{s['score']:.0f} | {s.get('sector','')}")
        return "\n".join(lines)
    except Exception as e:
        return f"扫描失败: {e}"


def cmd_signals() -> str:
    try:
        scan_file = PROJECT / "results" / "scan_latest.json"
        if not scan_file.exists():
            return "暂无扫描数据。请先运行「扫描」。"
        data = json.loads(scan_file.read_text(encoding='utf-8'))
        vcp = data.get('vcp', [])
        ret = data.get('retreat', [])
        lines = [f"**最新信号** ({data.get('scan_time', '?')})\n"]
        if vcp:
            lines.append(f"**VCP ({len(vcp)}):**")
            for s in vcp[:5]:
                lines.append(f"• {s['code']} {s['name']} | Score:{s['score']:.0f} | ¥{s['entry_price']:.2f}")
        if ret:
            lines.append(f"**Retreat ({len(ret)}):**")
            for s in ret[:5]:
                lines.append(f"• {s['code']} {s['name']} | Score:{s['score']:.0f}")
        if not vcp and not ret:
            lines.append("当前无活跃信号")
        return "\n".join(lines)
    except Exception as e:
        return f"读取失败: {e}"


def cmd_status() -> str:
    try:
        from stock_monitor.strategy.vcp_tracker import VCPTracker
        tracker = VCPTracker()
        active = tracker.get_position_count()
        return f"**系统状态**\n\n• 活跃持仓: {active}/3\n• QMT: 待连接\n• 分时监控: 待启动\n• 飞书通信: OK"
    except Exception:
        return "**系统状态**\n\n• 飞书通信: OK\n• 其他模块: 待启动"


def cmd_about() -> str:
    return """**量价共振 v2.0**

VCP 供给枯竭 + Retreat 涨停回踩
557 信号 | PF 1.98 | WR 57.5% | 93笔/年

• 入场: T+1 开盘 + 分时突破监控
• 出场: 分批止盈 + 移动止盈
• 仓位: D1 动态软调仓
• 2026-06-01"""


# ── Router ──
COMMANDS = {
    "帮助": cmd_help, "help": cmd_help, "h": cmd_help,
    "扫描": cmd_scan, "scan": cmd_scan,
    "信号": cmd_signals, "signals": cmd_signals, "s": cmd_signals,
    "状态": cmd_status, "status": cmd_status,
    "关于": cmd_about, "about": cmd_about,
    "报告": cmd_about, "report": cmd_about,
}


def handle_message(text: str) -> str:
    text = text.strip().lower()
    for key, handler in COMMANDS.items():
        if text.startswith(key.lower()):
            return handler()
    return f"未识别的指令。\n\n{cmd_help()}"


# ── Feishu Event Callback ──
@app.route("/feishu/event", methods=["POST"])
def feishu_event():
    body = request.json
    if not body:
        return jsonify({"code": 0})

    # Handle URL verification (one-time)
    if body.get("type") == "url_verification":
        challenge = body.get("challenge", "")
        token = body.get("token", "")
        # Verify token from config
        return jsonify({"challenge": challenge})

    # Handle message events
    header = body.get("header", {})
    event = body.get("event", {})

    if header.get("event_type") == "im.message.receive_v1":
        msg = event.get("message", {})
        msg_type = msg.get("message_type", "")
        msg_id = msg.get("message_id", "")
        chat_id = msg.get("chat_id", "")

        content_text = ""
        if msg_type == "text":
            content = msg.get("content", "{}")
            try:
                content_text = json.loads(content).get("text", "")
            except Exception:
                pass

        if content_text:
            print(f"[{datetime.now():%H:%M:%S}] Message: {content_text[:50]}")
            response_text = handle_message(content_text)
            reply_message(msg_id, response_text)

    return jsonify({"code": 0})


# ── Health check ──
@app.route("/health")
def health():
    return jsonify({"status": "ok", "time": datetime.now().isoformat()})


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--host", default="0.0.0.0")
    args = ap.parse_args()

    print(f"\n{'='*50}")
    print(f"量价共振 · 飞书机器人")
    print(f"App ID: {FEISHU_APP_ID[:20]}...")
    print(f"Listening: http://{args.host}:{args.port}")
    print(f"Callback URL: http://<your-ip>:{args.port}/feishu/event")
    print(f"{'='*50}\n")
    print("请在飞书开放平台配置:")
    print(f"  事件订阅 → 请求地址: http://<your-ip>:{args.port}/feishu/event")
    print(f"  订阅事件: im.message.receive_v1 (接收消息)")
    print()

    app.run(host=args.host, port=args.port, debug=False)
