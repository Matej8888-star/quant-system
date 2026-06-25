"""Sector Rotation unit tests.

Run: python -m pytest tests/test_modules/test_sector_rotate.py -v
"""
import pytest
import pandas as pd
import numpy as np
from src.modules.sector_rotate import (
    sector_flow, sector_strength, relative_strength,
    enhance_score, get_top_bottom_sectors,
)


def test_sector_flow_dict():
    data = {'tech': [100, 120, 150, 200, 250],
            'finance': [80, 80, 75, 70, 65]}
    flow = sector_flow(data, window=4)
    assert flow[0][0] == 'tech'
    assert flow[1][0] == 'finance'


def test_sector_flow_empty():
    assert sector_flow({}) == []


def test_sector_strength():
    data = {'tech': 15, 'finance': 5, 'energy': 3}
    result = sector_strength(data)
    assert result[0][0] == 'tech'
    assert abs(result[0][1] - 65.2) < 1  # 15/23 = 65.2%


def test_relative_strength():
    s = pd.Series([100, 102, 105, 108, 110])
    b = pd.Series([100, 101, 102, 103, 104])
    rs = relative_strength(s, b)
    assert rs > 0  # sector outperformed


def test_enhance_top3():
    assert enhance_score(80, 'tech', ['tech', 'ai', 'chip'], []) == 96.0


def test_enhance_bottom3():
    assert enhance_score(80, 'coal', [], ['coal', 'steel', 'oil']) == 64.0


def test_enhance_neutral():
    assert enhance_score(80, 'auto', ['tech'], ['coal']) == 80.0


def test_get_top_bottom():
    flow = [('tech', 0.5), ('fin', 0.2), ('auto', 0.1),
            ('coal', -0.1), ('oil', -0.3)]
    top, bottom = get_top_bottom_sectors(flow, n=2)
    assert top == ['tech', 'fin']
    assert bottom == ['coal', 'oil']
