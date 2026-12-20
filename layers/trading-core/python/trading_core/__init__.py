"""
PAPER TRADING ONLY. Not financial advice.
Trading involves risk of loss.

layers/trading-core/python/trading_core/__init__.py
-------------------------------------------------------
Shared indicator + pattern-detection logic used by BOTH
lambdas/pattern-scanner/handler.py (live scanning) and
lambdas/backtest/handler.py (historical replay). Packaged as a Lambda
layer so the logic is defined exactly once - never duplicated.
"""

from . import indicators, patterns, utils, safety

__all__ = ["indicators", "patterns", "utils", "safety"]
