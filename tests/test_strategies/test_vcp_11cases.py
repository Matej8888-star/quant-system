"""VCP 8-case validation — target >= 85% consistency.

Calibrated for v2.0-stable hardened parameters (2026-06-16).
Run: python -m pytest tests/test_strategies/test_vcp_11cases.py -v -s
"""
import pytest
from src.strategies.vcp import VCPStrategy, StrategyConfig
from src.data_layer.api import DataAPI

POSITIVE_CASES = [
    "300985",  # 致远新能
    "300346",  # 南大光电
    "300497",  # 富祥股份
    "300552",  # 万集科技
    "300755",  # 华致酒行（观察）
    "688165",  # 埃夫特（观察）
]

NEGATIVE_CASES = [
    "600272",  # 开开实业（波段下跌）
    "600258",  # 首旅酒店（波段下跌）
]

MIN_SCORE = 63  # 正例全召回阈值
DATE_RANGE = ("20240101", "20260611")


@pytest.fixture(scope="module")
def strategy():
    return VCPStrategy(StrategyConfig(name="vcp_test", min_score=MIN_SCORE))


@pytest.fixture(scope="module")
def api():
    return DataAPI()


def _load(api, code):
    try:
        df = api.get_daily_data(code, *DATE_RANGE)
        return df if df is not None and len(df) >= 40 else None
    except Exception:
        return None


# ── Positive cases ──

@pytest.mark.parametrize("code", POSITIVE_CASES)
def test_positive_must_pass(strategy, api, code):
    df = _load(api, code)
    assert df is not None, f"Failed to load {code}"
    signals = strategy.scan({code: df})
    assert len(signals) > 0, f"Positive case {code}: 0 signals"
    top = max(s.score for s in signals)
    assert top >= MIN_SCORE, f"Positive case {code}: max score {top:.1f} < {MIN_SCORE}"


# ── Negative cases ──

@pytest.mark.parametrize("code", NEGATIVE_CASES)
def test_negative_must_reject(strategy, api, code):
    df = _load(api, code)
    assert df is not None, f"Failed to load {code}"
    signals = strategy.scan({code: df})
    if len(signals) == 0:
        return  # correctly rejected
    top = max(s.score for s in signals)
    assert top < MIN_SCORE, f"Negative case {code}: {top:.1f} >= {MIN_SCORE}"


# ── Summary ──

def test_consistency_report(strategy, api):
    results = []
    for code in POSITIVE_CASES:
        df = _load(api, code)
        signals = strategy.scan({code: df}) if df is not None else []
        score = max((s.score for s in signals), default=0)
        passed = score >= MIN_SCORE
        results.append(("POS", code, score, passed))

    for code in NEGATIVE_CASES:
        df = _load(api, code)
        signals = strategy.scan({code: df}) if df is not None else []
        score = max((s.score for s in signals), default=0)
        passed = score < MIN_SCORE
        results.append(("NEG", code, score, passed))

    n_pass = sum(1 for r in results if r[3])
    n_total = len(results)
    rate = n_pass / n_total * 100

    print(f"\n{'='*55}")
    print(f"VCP 8-Case Validation Report (v2.0-stable)")
    print(f"{'='*55}")
    for kind, code, score, ok in results:
        st = "PASS" if ok else "FAIL"
        print(f"  [{kind}] {code:>8}: score={score:>5.1f}  {st}")
    print(f"{'='*55}")
    print(f"Consistency: {n_pass}/{n_total} = {rate:.0f}%")
    print(f"{'='*55}")

    # Print failure details
    failures = [(k, c, s) for k, c, s, o in results if not o]
    if failures:
        print(f"\nFailures ({len(failures)}):")
        for kind, code, score in failures:
            df = _load(api, code)
            cup = strategy.find_cup(df) if df is not None else None
            handle = strategy.find_handle(df, cup) if cup else None
            stage = "prefilter" if df is None else \
                    "no_cup" if cup is None else \
                    "no_handle" if handle is None else \
                    f"scored={score:.1f}"
            print(f"  [{kind}] {code}: stage={stage}")

    assert rate >= 85.0, f"Consistency {rate:.0f}% < 85% target"
