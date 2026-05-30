"""Singleton QMT connection manager."""
from xtquant import xtdata, xttrader
from stock_monitor.broker.config import QMT_PATH, QMT_PORT

_xtdata_connected = False
_ACC = None
_ACCOUNT = None


def connect_xtdata():
    global _xtdata_connected
    if not _xtdata_connected:
        xtdata.connect()
        _xtdata_connected = True
    return True


def connect_xttrader():
    global _ACC, _ACCOUNT
    if _ACC is not None:
        return _ACC, _ACCOUNT
    try:
        _ACC = xttrader.XtQuantTrader(QMT_PATH, QMT_PORT)
        _ACC.start()
        result = _ACC.connect()
        if result != 0:
            print(f"xttrader connect failed: {result}")
            return None, None
        accts = _ACC.query_account_infos()
        if accts and len(accts) > 0:
            _ACCOUNT = accts[0]
        return _ACC, _ACCOUNT
    except Exception as e:
        print(f"xttrader init error: {e}")
        return None, None


def get_account():
    return _ACC, _ACCOUNT
