"""DataOpsReport unit tests.

Run: python -m pytest tests/test_data_ops/test_data_ops_report.py -v
"""
import pytest
from src.data_ops.data_ops_report import DataOpsReport


@pytest.fixture
def reporter():
    return DataOpsReport()


def test_generate_basic(reporter):
    """Minimal task results produce valid report."""
    task_results = [
        {"task": "akshare_daily", "success": True, "target": "D:/data/daily",
         "elapsed_sec": 2.5},
        {"task": "qmt_1m_backup", "success": False, "target": "E:/backup/1m",
         "elapsed_sec": 120.0},
        {"task": "qmt_tick_backup", "success": None, "target": "E:/backup/tick",
         "elapsed_sec": 0.1},
    ]
    report = reporter.generate("20260616", task_results)

    assert report["date"] == "20260616"
    assert "generated_at" in report
    assert "d_disk" in report
    assert "e_disk" in report
    assert "quality" in report
    assert "backtest" in report
    assert "overall_status" in report


def test_d_disk_summary(reporter):
    """Only akshare_ tasks appear in d_disk summary."""
    task_results = [
        {"task": "akshare_daily", "success": True, "target": "D:/daily",
         "elapsed_sec": 1.0},
        {"task": "akshare_financial", "success": False, "target": "D:/fin",
         "elapsed_sec": 5.0},
        {"task": "qmt_1m_backup", "success": True, "target": "E:/1m",
         "elapsed_sec": 30.0},
    ]
    d_disk = reporter._summarize_d_disk(task_results)
    assert "daily" in d_disk
    assert "financial" in d_disk
    assert "1m_backup" not in d_disk


def test_e_disk_summary(reporter):
    """Only qmt_ tasks appear in e_disk summary."""
    task_results = [
        {"task": "qmt_1m_backup", "success": True, "target": "E:/1m",
         "elapsed_sec": 30.0},
        {"task": "akshare_daily", "success": True, "target": "D:/daily",
         "elapsed_sec": 1.0},
    ]
    e_disk = reporter._summarize_e_disk(task_results)
    assert "1m_backup" in e_disk
    assert "daily" not in e_disk


def test_overall_status(reporter):
    """Overall counts ok/fail/skipped correctly."""
    task_results = [
        {"task": "t1", "success": True, "target": "", "elapsed_sec": 1},
        {"task": "t2", "success": True, "target": "", "elapsed_sec": 2},
        {"task": "t3", "success": False, "target": "", "elapsed_sec": 3},
        {"task": "t4", "success": None, "target": "", "elapsed_sec": 4},
    ]
    overall = reporter._compute_overall(task_results)
    assert overall["total"] == 4
    assert overall["ok"] == 2
    assert overall["failed"] == 1
    assert overall["skipped"] == 1
    assert overall["all_pass"] is False


def test_icon(reporter):
    """_icon maps success states correctly."""
    assert "[OK]" in reporter._icon(True)
    assert "[FAIL]" in reporter._icon(False)
    assert "[SKIP]" in reporter._icon(None)


def test_feishu_prefix(reporter):
    """Report uses correct Feishu prefix."""
    assert "DataOps" in reporter.FEISHU_PREFIX
    assert reporter.FEISHU_PREFIX.startswith("【")
