"""QMTDataBackup unit tests.

Run: python -m pytest tests/test_data_ops/test_qmt_data_backup.py -v
"""
import pytest
from src.data_layer.qmt_data_backup import QMTDataBackup


@pytest.fixture
def backup():
    return QMTDataBackup()


def test_init_no_codes(backup):
    """Fresh instance has no cached codes."""
    assert backup._codes is None
    assert backup._xtdata is None


def test_lazy_xtdata_fails_gracefully():
    """When xtdata not available, backup methods return False/None."""
    backup = QMTDataBackup()
    # tick backup returns None (skipped) if L2 not available,
    # or False if xtquant is importable but L2 download fails
    result = backup.backup_tick("20260616", "/tmp")
    assert result in (None, False), \
        "Expected None (no xtquant) or False (L2 unavailable), got {}".format(result)


def test_backup_1m_no_qmt(backup):
    """1m backup returns False when QMT unavailable."""
    result = backup.backup_1m("20260616", "/tmp")
    # Either False (failed) or ImportError during xtdata access
    assert result is False


def test_backup_5m_no_qmt(backup):
    """5m backup returns False when QMT unavailable."""
    result = backup.backup_5m("20260616", "/tmp")
    assert result is False


def test_backup_financial_no_qmt(backup):
    """Financial backup returns False when QMT unavailable."""
    result = backup.backup_financial("20260616", "/tmp")
    assert result is False


def test_safe_float(backup):
    """_safe_float handles various input types."""
    assert backup._safe_float({"qc": 1.5}, "qc") == 1.5
    assert backup._safe_float({"qc": [1.0, 2.0]}, "qc") == 2.0
    assert backup._safe_float({}, "qc") == 0.0
    assert backup._safe_float({"qc": None}, "qc") == 0.0
    assert backup._safe_float(None, "qc") == 0.0
