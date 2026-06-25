"""DataQualityEngine unit tests.

Run: python -m pytest tests/test_data_ops/test_data_quality_engine.py -v
"""
import pytest
from src.data_ops.data_quality_engine import DataQualityEngine


@pytest.fixture
def engine():
    return DataQualityEngine()


def test_thresholds_present(engine):
    """All required thresholds defined."""
    assert engine.THRESHOLDS["daily_min_stocks"] == 5000
    assert engine.THRESHOLDS["minute_min_stocks"] == 5000
    assert engine.THRESHOLDS["financial_min_stocks"] == 4500
    assert engine.THRESHOLDS["news_min_items"] == 50
    assert engine.THRESHOLDS["max_financial_lag_days"] == 5
    assert engine.THRESHOLDS["alignment_sample_size"] == 100


def test_run_checks_returns_dict(engine):
    """run_checks returns a valid status dict."""
    result = engine.run_checks("20260616")
    assert "status" in result
    assert "checks" in result
    assert result["status"] in ("PASS", "WARNING", "CRITICAL")


def test_summarize_critical(engine):
    """Summary reflects critical issues."""
    summary = engine._summarize("CRITICAL",
                                [{"name": "bad_data"}],
                                [{"name": "stale"}])
    assert "bad_data" in summary
    assert "CRITICAL" in summary


def test_summarize_pass(engine):
    """Summary for clean run."""
    summary = engine._summarize("PASS", [], [])
    assert "passed" in summary.lower() or "pass" in summary.lower()


def test_sample_codes_bounded(engine):
    """Sample codes returns a set, bounded by n."""
    import tempfile, os
    with tempfile.TemporaryDirectory() as tmp:
        import pandas as pd
        import numpy as np
        df = pd.DataFrame({
            "code": ["{:06d}".format(np.random.randint(1, 999999)) for _ in range(200)],
            "value": np.random.randn(200),
        })
        df.to_parquet(os.path.join(tmp, "test.parquet"))
        from pathlib import Path
        codes = engine._sample_codes(Path(tmp), 100)
        assert len(codes) <= 100
        assert isinstance(codes, set)
