"""
PAPER TRADING ONLY until LIVE mode is explicitly enabled.
Not financial advice. Trading involves risk of loss.
Kill switch and duplicate order filter are always enforced.

lambdas/processor/config.py
------------------------------
Configuration constants for the Processor Lambda.
"""

# Safety net TTL for stale WebSocket connection rows, in case a
# $disconnect event is ever missed by API Gateway.
CONNECTION_TTL_SECONDS = 2 * 3600
