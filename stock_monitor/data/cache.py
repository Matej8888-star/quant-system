"""Shared cache utilities for data layer: pickle save/load."""
import pickle
from pathlib import Path
from stock_monitor.core.config import CACHE_DIR


def save(name: str, obj):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    with open(CACHE_DIR / name, "wb") as f:
        pickle.dump(obj, f)


def load(name: str):
    p = CACHE_DIR / name
    if p.exists():
        with open(p, "rb") as f:
            return pickle.load(f)
    return None
