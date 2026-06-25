# -*- coding: utf-8 -*-
"""Production Simulation Runner — 5-Strategy Paper Trading.

Start (system Python for full module support):
    python run_simulation_production.py

For QMT real-time data, use the standalone version with QMT Python:
    "D:/国金证券QMT交易端/bin.x64/python.exe" run_simulation_standalone.py
"""
import sys
import os

project_root = os.path.dirname(os.path.abspath(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from src.simulation.runner import SimulationRunner

FEISHU_WEBHOOK = "https://open.feishu.cn/open-apis/bot/v2/hook/a1a0f54b-e873-40f6-9dcd-1ab915912096"

WATCHLIST = [
    '000001', '000651', '600519', '300750', '300985', '002971',
    '001337', '300346', '300497', '300552', '600897', '688117',
    '002046', '001400', '002194', '002941', '603280', '600803',
    '002864', '601900',
]

runner = SimulationRunner(watchlist=WATCHLIST)
runner.alert.pusher.wechat_webhook = FEISHU_WEBHOOK

print("=" * 60)
print("五大战法模拟盘启动 [生产环境]")
print("=" * 60)

runner.run(interval=60)
