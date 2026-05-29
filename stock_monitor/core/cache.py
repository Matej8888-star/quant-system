"""TTL-based cache manager."""
import time
import threading
from collections import OrderedDict

TTL_MAP = {
    "quote": 300, "account": 30, "breadth": 30,
    "snapshot": 10, "kline": 3600, "sector": 300,
}
MAX_ITEMS = 500


class CacheManager:
    def __init__(self):
        self._stores: dict[str, OrderedDict] = {}
        self._last_cleanup = time.time()
        self._lock = threading.Lock()

    def _cleanup(self, category: str):
        now = time.time()
        ttl = TTL_MAP.get(category, 60)
        store = self._stores.get(category, OrderedDict())
        expired = [k for k, (v, ts) in store.items() if now - ts > ttl]
        for k in expired:
            del store[k]

    def get(self, category: str, key: str):
        with self._lock:
            now = time.time()
            if now - self._last_cleanup > 60:
                self._cleanup(category)
                self._last_cleanup = now
            store = self._stores.get(category, OrderedDict())
            if key not in store:
                return None
            val, ts = store[key]
            if now - ts > TTL_MAP.get(category, 60):
                del store[key]
                return None
            return val

    def set(self, category: str, key: str, value):
        with self._lock:
            if category not in self._stores:
                self._stores[category] = OrderedDict()
            store = self._stores[category]
            store[key] = (value, time.time())
            if len(store) > MAX_ITEMS:
                store.popitem(last=False)
            store.move_to_end(key)

    def invalidate(self, category: str, key: str = None):
        with self._lock:
            if category in self._stores:
                if key is None:
                    self._stores[category].clear()
                elif key in self._stores[category]:
                    del self._stores[category][key]

    def clear_all(self):
        with self._lock:
            self._stores.clear()

    def stats(self) -> dict:
        return {cat: len(store) for cat, store in self._stores.items()}

    def cached(self, category: str):
        def decorator(fn):
            def wrapper(*args, **kwargs):
                key = f"{fn.__name__}_{str(args)}_{str(kwargs)}"
                result = self.get(category, key)
                if result is not None:
                    return result
                result = fn(*args, **kwargs)
                self.set(category, key, result)
                return result
            return wrapper
        return decorator


cache = CacheManager()
