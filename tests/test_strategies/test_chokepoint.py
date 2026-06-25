"""Chokepoint scoring unit tests.

Run: python -m pytest tests/test_strategies/test_chokepoint.py -v
"""
import pytest
from src.strategies.chokepoint import ChokepointStrategy


@pytest.fixture
def strategy():
    return ChokepointStrategy()


def test_grade_s(strategy):
    assert strategy.grade_map(85) == 'S'
    assert strategy.grade_map(100) == 'S'


def test_grade_a(strategy):
    assert strategy.grade_map(70) == 'A'
    assert strategy.grade_map(84.9) == 'A'


def test_grade_b(strategy):
    assert strategy.grade_map(55) == 'B'
    assert strategy.grade_map(69.9) == 'B'


def test_grade_c(strategy):
    assert strategy.grade_map(40) == 'C'
    assert strategy.grade_map(54.9) == 'C'


def test_grade_d(strategy):
    assert strategy.grade_map(0) == 'D'
    assert strategy.grade_map(39.9) == 'D'


def test_high_score(strategy):
    fin = {'gross_margin': 0.45, 'roe': 0.22, 'revenue_growth': 0.35}
    assert strategy.chokepoint_score(fin, 0.95) == 100.0


def test_low_score(strategy):
    fin = {'gross_margin': 0.05, 'roe': 0.02, 'revenue_growth': -0.10}
    assert strategy.chokepoint_score(fin, 0.10) == 5.0


def test_mid_score(strategy):
    fin = {'gross_margin': 0.25, 'roe': 0.12, 'revenue_growth': 0.15}
    # GM 25%->20, ROE 12%->15, RG 15%->10, Rank 0.6->15 = 60
    assert strategy.chokepoint_score(fin, 0.6) == 60.0
