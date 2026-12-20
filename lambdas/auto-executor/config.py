"""
LIVE MODE ROUTES REAL ORDERS TO REAL BROKERS.
Not financial advice. Trading involves risk of loss.
Kill switch and duplicate-order filter always enforced.

lambdas/auto-executor/config.py
--------------------------------------
New file (auto-executor previously had no config.py - all values were
hardcoded inline). Added as part of the post-Layer-8 review fixes.
"""

# Signals older than this are considered stale and skipped (not
# forwarded to order-engine) - a DLQ redrive or delayed stream
# processing should never fire a market order against a signal that's
# no longer timely.
MAX_SIGNAL_AGE_SECONDS = 120

# ⚠️ DUPLICATION FLAG (same pattern as lambdas/order-engine/config.py):
# this list must stay in sync with lambdas/order-engine/config.py's
# INDIA_SYMBOLS and adapters/icici_adapter.py's INDIA_SYMBOLS. There is
# no single source of truth across these three copies today - all three
# must be updated together if India symbol coverage ever changes.
INDIA_SYMBOLS = ["RELIANCE"]
