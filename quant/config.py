"""Qlib configuration: exchange mapping, paths, and lazy init."""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
QLIB_DATA_DIR = Path(os.getenv("QLIB_DATA_DIR", ROOT / "qlib_data"))
MODEL_DIR = Path(os.getenv("MODEL_DIR", ROOT / "models"))
RESULTS_DIR = Path(os.getenv("RESULTS_DIR", ROOT / "results"))
CACHE_DIR = Path(os.getenv("CACHE_DIR", ROOT / "quant" / "cache"))

_EXCHANGE_MAP = {
    "600": ".SH", "601": ".SH", "603": ".SH", "605": ".SH", "688": ".SH",
    "000": ".SZ", "001": ".SZ", "002": ".SZ", "003": ".SZ", "300": ".SZ",
}
ALL_FIELDS = ["open", "high", "low", "close", "volume", "amount"]
_QLIB_INITED = False


def akshare_to_qlib_code(code: str) -> str:
    prefix = code[:3]
    suffix = _EXCHANGE_MAP.get(prefix)
    return f"{code}{suffix}" if suffix else code


def qlib_to_akshare_code(code: str) -> str:
    return code.split(".")[0]


def init_qlib():
    global _QLIB_INITED
    if _QLIB_INITED:
        return
    import qlib
    from qlib.constant import REG_CN
    qlib.init(provider_uri=str(QLIB_DATA_DIR.resolve()), region=REG_CN)
    _QLIB_INITED = True


# QMT data directories
QMT_GUI_DATA = r"D:\国金证券QMT交易端\datadir"          # GUI下载的数据
QMT_API_DATA = r"D:\国金证券QMT交易端\userdata_mini\datadir"  # API缓存的数据
