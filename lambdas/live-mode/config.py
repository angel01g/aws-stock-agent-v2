"""
LIVE MODE ROUTES REAL ORDERS TO REAL BROKERS.
Not financial advice. Trading involves risk of loss.
Kill switch and duplicate-order filter always enforced.

lambdas/live-mode/config.py
--------------------------------
FIX APPLIED (post-Layer-8 review, part 1): UNLIMITED_LIVE_ACKNOWLEDGED
used to be duplicated here AND in lambdas/order-engine/config.py, with
no mechanism preventing drift between the two copies. It now lives in
a single place - trading_core.safety (the shared Lambda layer already
used by pattern-scanner/backtest) - and lambdas/live-mode/handler.py
imports it from there instead of from this file.

FIX APPLIED (post-Layer-8 review, part 2): paper_orders_verified now
has real, named thresholds here instead of being an unimplemented
check that always fails with no definition at all. See handler.py's
_check_paper_orders_verified for the actual query logic against
OrdersTable/AuditLogTable.

⚠️ STILL BLOCKED BY DESIGN: even with real logic now written against
these thresholds, LIVE mode activation remains gated by an additional
hardcoded block in handler.py (_run_safety_checks always returns
"paper_orders_verified" as failed, regardless of what the real check
below would compute) until this logic has been exercised against a
live AWS account's actual Orders/AuditLog data and confirmed correct -
code review and a syntax check in a sandbox is not the same as having
verified this against real order history. Removing that hardcoded
block is a deliberate, separate decision for the user to make after
real testing, not something this fix silently flips on.
"""

from trading_core import safety  # noqa: F401 - re-exported for convenience; handler.py also imports it directly

# ── paper_orders_verified thresholds ──────────────────
# All three conditions must hold across the lookback window for the
# check to PASS:
MIN_FILLED_PAPER_ORDERS = 30  # at least this many FILLED paper orders
MIN_PAPER_TRADING_DAYS = 7  # spanning at least this many distinct calendar days
# ...and ZERO orders in the lookback window with status ERROR or
# UNKNOWN_PENDING_REVIEW - either of those statuses means something
# went wrong in a way that was never cleanly resolved, which should
# block LIVE activation outright regardless of how many orders filled
# cleanly otherwise.
DISQUALIFYING_STATUSES = ["ERROR", "UNKNOWN_PENDING_REVIEW"]

# How far back (days) to look when evaluating the above - a very old
# clean paper-trading run from months ago shouldn't count as "current"
# verification.
PAPER_VERIFICATION_LOOKBACK_DAYS = 30
