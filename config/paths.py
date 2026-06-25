# -*- coding: utf-8 -*-
"""Centralised path configuration — single source of truth.

Import from this module instead of hardcoding paths.
"""

import os

# ── QMT ──
QMT_ROOT = r"D:\国金证券QMT交易端"
QMT_BIN = os.path.join(QMT_ROOT, "bin.x64")
QMT_PYTHON = os.path.join(QMT_BIN, "python.exe")
QMT_SITE_PACKAGES = os.path.join(QMT_BIN, "Lib", "site-packages")

# ── Project (D-disk) ──
PROJECT_ROOT = "D:/stock-monitor"
DATA_ROOT = os.path.join(PROJECT_ROOT, "data")
RAW_AKSHARE = os.path.join(DATA_ROOT, "raw_akshare")
STOCK_INFO_DIR = os.path.join(RAW_AKSHARE, "stock_info")
FINANCIAL_DIR = os.path.join(RAW_AKSHARE, "financial")
SECTOR_DIR = os.path.join(RAW_AKSHARE, "sector")
NEWS_DIR = os.path.join(RAW_AKSHARE, "news")
REPORTS_DIR = os.path.join(PROJECT_ROOT, "reports")
LOGS_DIR = os.path.join(PROJECT_ROOT, "logs")
SCRIPTS_DIR = os.path.join(PROJECT_ROOT, "scripts")

# ── Raw data (E-disk) ──
RAW_DATA_ROOT = "E:/quant_data"
RAW_1M_DIR = os.path.join(RAW_DATA_ROOT, "raw", "1m")
RAW_5M_DIR = os.path.join(RAW_DATA_ROOT, "raw", "5m")
QMT_BACKUP_ROOT = os.path.join(RAW_DATA_ROOT, "qmt_backup")
QMT_BACKUP_1M = os.path.join(QMT_BACKUP_ROOT, "1m")
QMT_BACKUP_5M = os.path.join(QMT_BACKUP_ROOT, "5m")
QMT_BACKUP_TICK = os.path.join(QMT_BACKUP_ROOT, "tick")
QMT_BACKUP_FINANCIAL = os.path.join(QMT_BACKUP_ROOT, "financial")
ARCHIVE_ROOT = os.path.join(RAW_DATA_ROOT, "archive")

# ── Feishu ──
FEISHU_WEBHOOK = "https://open.feishu.cn/open-apis/bot/v2/hook/a1a0f54b-e873-40f6-9dcd-1ab915912096"

# ── Worker ──
QMT_COLLECT_WORKER = os.path.join(SCRIPTS_DIR, "qmt_collect_worker.py")
