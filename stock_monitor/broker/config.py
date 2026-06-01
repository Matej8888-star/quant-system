"""Broker configuration — loaded from environment variables."""
import os
from dotenv import load_dotenv

load_dotenv()

QMT_PATH = os.getenv("QMT_PATH", r"D:\国金证券QMT交易端\userdata_mini")
QMT_PORT = int(os.getenv("QMT_PORT", "10001"))
FEISHU_WEBHOOK = os.getenv("FEISHU_WEBHOOK", "https://open.feishu.cn/open-apis/bot/v2/hook/7b2d4aea-6412-4531-8ee5-26a5c4afe2c2")
