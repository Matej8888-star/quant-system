"""Simulation Runner — paper-trading main entry point.

Start with QMT Python:
    "D:/国金证券QMT交易端/bin.x64/python.exe" run_simulation.py
"""
import sys, os

project_root = os.path.dirname(os.path.abspath(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from src.simulation.runner import SimulationRunner

WATCHLIST = [
    '000001', '000651', '600519', '300750', '300985', '002971',
    '001337', '300346', '300497', '300552', '600897', '688117',
    '002046', '001400', '002194', '002941', '603280', '600803',
    '002864', '601900',
]

runner = SimulationRunner(watchlist=WATCHLIST)
runner.run(interval=60)
