"""CROWS 结构化日志模块 — structlog + JSON 输出"""
import logging
import logging.config
import sys
from datetime import datetime
from pathlib import Path

try:
    import structlog
    STRUCTLOG_AVAILABLE = True
except ImportError:
    STRUCTLOG_AVAILABLE = False

LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)


def setup_logging(log_level: str = "INFO", app_name: str = "crows"):
    """Initialize structured logging with JSON output.

    Args:
        log_level: DEBUG, INFO, WARNING, ERROR, or CRITICAL
        app_name: Application name prefix for log files
    """
    level = getattr(logging, log_level.upper(), logging.INFO)

    config = {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "json": {
                "()": "pythonjsonlogger.jsonlogger.JsonFormatter"
                if _has_jsonlogger()
                else "logging.Formatter",
                "format": "%(asctime)s %(name)s %(levelname)s %(message)s",
            },
            "console": {
                "format": "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
                "datefmt": "%H:%M:%S",
            },
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "level": level,
                "formatter": "console",
                "stream": sys.stdout,
            },
            "file_app": {
                "class": "logging.handlers.TimedRotatingFileHandler",
                "level": logging.DEBUG,
                "formatter": "json",
                "filename": str(LOG_DIR / f"{app_name}.log"),
                "when": "midnight",
                "interval": 1,
                "backupCount": 30,
                "encoding": "utf-8",
            },
            "file_trade": {
                "class": "logging.handlers.TimedRotatingFileHandler",
                "level": logging.INFO,
                "formatter": "json",
                "filename": str(LOG_DIR / f"{app_name}_trade.log"),
                "when": "midnight",
                "interval": 1,
                "backupCount": 365,
                "encoding": "utf-8",
            },
            "file_risk": {
                "class": "logging.handlers.TimedRotatingFileHandler",
                "level": logging.INFO,
                "formatter": "json",
                "filename": str(LOG_DIR / f"{app_name}_risk.log"),
                "when": "midnight",
                "interval": 1,
                "backupCount": 365,
                "encoding": "utf-8",
            },
        },
        "loggers": {
            "crows": {
                "handlers": ["console", "file_app"],
                "level": level,
                "propagate": False,
            },
            "crows.trade": {
                "handlers": ["console", "file_trade"],
                "level": logging.INFO,
                "propagate": False,
            },
            "crows.risk": {
                "handlers": ["console", "file_risk"],
                "level": logging.INFO,
                "propagate": False,
            },
        },
        "root": {
            "handlers": ["console"],
            "level": logging.WARNING,
        },
    }

    logging.config.dictConfig(config)

    if STRUCTLOG_AVAILABLE:
        structlog.configure(
            processors=[
                structlog.stdlib.filter_by_level,
                structlog.stdlib.add_logger_name,
                structlog.stdlib.add_log_level,
                structlog.stdlib.PositionalArgumentsFormatter(),
                structlog.processors.TimeStamper(fmt="%Y-%m-%d %H:%M:%S"),
                structlog.processors.StackInfoRenderer(),
                structlog.processors.format_exc_info,
                structlog.processors.UnicodeDecoder(),
                structlog.processors.JSONRenderer(),
            ],
            context_class=dict,
            logger_factory=structlog.stdlib.LoggerFactory(),
            wrapper_class=structlog.stdlib.BoundLogger,
            cache_logger_on_first_use=True,
        )


def _has_jsonlogger() -> bool:
    try:
        import pythonjsonlogger  # noqa: F401
        return True
    except ImportError:
        return False


def get_logger(name: str = "crows"):
    """Get a structured logger instance."""
    if STRUCTLOG_AVAILABLE:
        return structlog.get_logger(name)
    return logging.getLogger(name)


# Convenience loggers
app_logger = get_logger("crows")
trade_logger = get_logger("crows.trade")
risk_logger = get_logger("crows.risk")


if __name__ == "__main__":
    setup_logging("DEBUG")
    log = get_logger("crows")
    log.info(f"CROWS logging initialized at {datetime.now().isoformat()}")

    risk_logger.warning(
        "Risk check: RC-PRE-01 triggered | stock=600519 | result=REJECTED"
    )
    trade_logger.info(
        "Trade executed | order=T001 | stock=000001 | BUY 1000@15.32 | FILLED"
    )
    print("Logging test complete — check logs/ directory")
