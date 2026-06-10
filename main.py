"""量价共振 v5.0 — 统一入口"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "core"))

# Delegate to core app
from app import *
