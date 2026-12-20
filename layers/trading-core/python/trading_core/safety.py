"""
LIVE MODE ROUTES REAL ORDERS TO REAL BROKERS.
Not financial advice. Trading involves risk of loss.
Kill switch and duplicate-order filter always enforced.

layers/trading-core/python/trading_core/safety.py
-------------------------------------------------------
Single source of truth for safety-gate flags shared across Lambdas
that otherwise have no other reason to share a deployment package.

MOVED HERE (post-Layer-8 review fix): UNLIMITED_LIVE_ACKNOWLEDGED used
to be duplicated in BOTH lambdas/order-engine/config.py and
lambdas/live-mode/config.py, with no mechanism preventing the two
copies from drifting apart. Both Lambdas now import this value from
here instead - see tests/test_no_duplicate_config_constants.py, which
fails the build if either Lambda's own config.py re-defines this name.

This value must be set deliberately (redeployed), never via any
runtime/UI path - there is intentionally no code anywhere that writes
to this constant at runtime.
"""

UNLIMITED_LIVE_ACKNOWLEDGED = False
