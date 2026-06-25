"""Multi-channel alert pusher: WeChat webhook → email → local log."""

import json
from typing import List
import logging
from pathlib import Path
from datetime import datetime

import requests

from .filter import AlertSignal


class AlertPusher:
    """Push alerts through available channels (degrading gracefully).

    Priority: WeChat webhook > email > local log.
    """

    def __init__(self, wechat_webhook: str = None, smtp_config: dict = None):
        self.wechat_webhook = wechat_webhook
        self.smtp_config = smtp_config

        self.logger = logging.getLogger("alert")
        self.logger.setLevel(logging.INFO)

        log_dir = Path("logs/alerts")
        log_dir.mkdir(parents=True, exist_ok=True)
        today = datetime.now().strftime("%Y%m%d")
        handler = logging.FileHandler(log_dir / f"alerts_{today}.log", encoding='utf-8')
        handler.setFormatter(logging.Formatter('%(asctime)s | %(message)s'))
        self.logger.addHandler(handler)

    # ── Push ──

    def push(self, signal: AlertSignal):
        self.push_text(self._format(signal))

    def push_text(self, msg: str):
        """Push plain text. Auto-detects Feishu vs WeChat webhook format."""
        if self.wechat_webhook:
            try:
                self._send_webhook(msg)
                return
            except Exception as e:
                print(f"[Alert] Webhook push failed: {e}")

        if self.smtp_config:
            try:
                self._send_email(msg)
                return
            except Exception as e:
                print(f"[Alert] Email push failed: {e}")

        self._log_local(msg)

    def batch_push(self, signals: List[AlertSignal]):
        for s in signals:
            self.push(s)

    # ── Format ──

    def _format(self, s: AlertSignal) -> str:
        emoji = "[SELL]" if s.action == "SELL" else "[BUY] "
        urgent = "[URGENT] " if s.priority == 2 else ""
        ts = datetime.fromtimestamp(s.timestamp).strftime("%H:%M:%S")
        return (
            f"{urgent}{emoji} {s.code} {s.name} @ {s.price:.2f}\n"
            f"  Strategy: {s.strategy}\n"
            f"  Reason: {s.reason}\n"
            f"  Time: {ts}"
        )

    # ── Channels ──

    @staticmethod
    def _is_feishu(url: str) -> bool:
        return 'feishu' in url or 'open.feishu.cn' in url

    def _send_webhook(self, msg: str):
        if self._is_feishu(self.wechat_webhook):
            data = {"msg_type": "text", "content": {"text": msg}}
        else:
            data = {"msgtype": "text", "text": {"content": msg}}

        resp = requests.post(
            self.wechat_webhook,
            data=json.dumps(data, ensure_ascii=False).encode('utf-8'),
            headers={'Content-Type': 'application/json'},
            timeout=5,
        )
        resp.raise_for_status()

    def _send_email(self, msg: str):
        pass  # Placeholder

    def _log_local(self, msg: str):
        self.logger.info(msg.replace('\n', ' | '))
        print(f"[Alert] logged: {msg[:60]}...")
