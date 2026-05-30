"""Broker configuration — loaded from environment variables."""
import os
from dotenv import load_dotenv

load_dotenv()

QMT_PATH = os.getenv("QMT_PATH", r"D:\国金证券QMT交易端\userdata_mini")
QMT_PORT = int(os.getenv("QMT_PORT", "10001"))
FEISHU_WEBHOOK = os.getenv("FEISHU_WEBHOOK", "")
