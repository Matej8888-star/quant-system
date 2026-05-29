"""Layered logging system."""
import logging
from pathlib import Path

LOG_DIR = Path(__file__).parent.parent.parent / "logs"
LOG_DIR.mkdir(exist_ok=True)

_file_fmt = logging.Formatter(
    "%(asctime)s | %(levelname)-5s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
_console_fmt = logging.Formatter(
    "%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)


def _make_logger(name: str, filename: str, level=logging.INFO) -> logging.Logger:
    logger = logging.getLogger(name)
    logger.setLevel(level)
    logger.propagate = False
    fh = logging.FileHandler(LOG_DIR / filename, encoding="utf-8")
    fh.setLevel(level)
    fh.setFormatter(_file_fmt)
    logger.addHandler(fh)
    ch = logging.StreamHandler()
    ch.setLevel(logging.WARNING)
    ch.setFormatter(_console_fmt)
    logger.addHandler(ch)
    return logger


syslog = _make_logger("system", "system.log")
tradelog = _make_logger("trade", "trade.log")
strategylog = _make_logger("strategy", "strategy.log")
errlog = _make_logger("error", "error.log", logging.ERROR)


def log_trade(direction: str, code: str, price: float, volume: int, order_id=None):
    tradelog.info(f"{direction.upper()} {code} {volume}sh @{price:.2f} id={order_id}")


def log_signal(strategy: str, code: str, signal_type: str, score: float):
    strategylog.info(f"[{strategy}] {code} signal={signal_type} score={score:.0f}")


def log_error(module: str, error: str):
    errlog.error(f"[{module}] {error}")


def get_recent_logs(log_name: str = "system", n: int = 50) -> list[str]:
    fp = LOG_DIR / f"{log_name}.log"
    if not fp.exists():
        return []
    with open(fp, encoding="utf-8") as f:
        return [l.strip() for l in f.readlines()[-n:]]
