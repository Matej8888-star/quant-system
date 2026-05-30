"""Layered logging system — INFO/WARN/ERROR/TRADE levels with console + file output."""
import logging
import os
from datetime import datetime
from pathlib import Path

LOG_DIR = Path(__file__).parent.parent / "logs"
LOG_DIR.mkdir(exist_ok=True)

# ── Formatters ───────────────────────────────────
_file_fmt = logging.Formatter(
    "%(asctime)s | %(levelname)-5s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
_console_fmt = logging.Formatter(
    "%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)

# ── Loggers ──────────────────────────────────────

def _make_logger(name: str, filename: str, level=logging.INFO) -> logging.Logger:
    logger = logging.getLogger(name)
    logger.setLevel(level)
    logger.propagate = False

    # File handler
    fh = logging.FileHandler(LOG_DIR / filename, encoding="utf-8")
    fh.setLevel(level)
    fh.setFormatter(_file_fmt)
    logger.addHandler(fh)

    # Console handler
    ch = logging.StreamHandler()
    ch.setLevel(logging.WARNING)  # Console only shows warnings+
    ch.setFormatter(_console_fmt)
    logger.addHandler(ch)

    return logger


# System log
syslog = _make_logger("system", "system.log")
# Trade log (orders, fills, positions)
tradelog = _make_logger("trade", "trade.log")
# Strategy log (signals, scan results)
strategylog = _make_logger("strategy", "strategy.log")
# Error log
errlog = _make_logger("error", "error.log", logging.ERROR)


def log_trade(direction: str, code: str, price: float, volume: int, order_id=None):
    """Log a trade event."""
    tradelog.info(f"{direction.upper()} {code} {volume}sh @{price:.2f} id={order_id}")


def log_signal(strategy: str, code: str, signal_type: str, score: float):
    """Log a strategy signal."""
    strategylog.info(f"[{strategy}] {code} signal={signal_type} score={score:.0f}")


def log_error(module: str, error: str):
    """Log an error."""
    errlog.error(f"[{module}] {error}")


def get_recent_logs(log_name: str = "system", n: int = 50) -> list[str]:
    """Get last n lines from a log file."""
    fp = LOG_DIR / f"{log_name}.log"
    if not fp.exists():
        return []
    with open(fp, encoding="utf-8") as f:
        lines = f.readlines()
    return [l.strip() for l in lines[-n:]]
