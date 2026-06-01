"""Broker configuration — loaded from environment variables."""
import os
from dotenv import load_dotenv

load_dotenv()

QMT_PATH = os.getenv("QMT_PATH", r"D:\国金证券QMT交易端\userdata_mini")
QMT_PORT = int(os.getenv("QMT_PORT", "10001"))
FEISHU_WEBHOOK = os.getenv("FEISHU_WEBHOOK", "https://open.feishu.cn/open-apis/bot/v2/hook/a1a0f54b-e873-40f6-9dcd-1ab915912096")

# 飞书应用凭证（双向通信）
FEISHU_APP_ID = os.getenv("FEISHU_APP_ID", "cli_aa9720cb00389bc9")
FEISHU_APP_SECRET = os.getenv("FEISHU_APP_SECRET", "AQgHnbC5NoKz18HhEINgEdmU13dstRy0")
