"""
PAPER TRADING ONLY. Not financial advice.
Trading involves risk of loss.

lambdas/order-engine/config.py
----------------------------------
All order-limit constants. None = no cap (per spec). Two protections are
non-negotiable regardless of these settings: the kill switch
(risk_guard.check_kill_switch, always runs) and the duplicate-order
filter (risk_guard.check_duplicate_order, always runs, window
controlled by DUPLICATE_FILTER_MINS which itself is never None).

UNLIMITED_LIVE_ACKNOWLEDGED moved to trading_core.safety (shared Lambda
layer) - see that module for why. Import it from there, not from here.
"""

# ── Order limits (None = no cap) ──────────────────────
MAX_ORDER_VALUE_USD = None
MAX_ORDER_VALUE_INR = None
MAX_DAILY_ORDERS = None
DAILY_LOSS_LIMIT_USD = None
DAILY_LOSS_LIMIT_INR = None

# ── Always enforced, never None ───────────────────────
DUPLICATE_FILTER_MINS = 1
KILL_SWITCH_ALWAYS_ON = True
MAX_QUANTITY_SANITY = 1_000_000

# ── Defaults ──────────────────────────────────────────
AUTO_EXECUTION_DEFAULT = False
PAPER_MODE_DEFAULT = True

# ── Allowed symbols ───────────────────────────────────
ALLOWED_SYMBOLS = ["AAPL", "RELIANCE", "VOD", "7203", "BHP", "ASML"]

# ── India symbols (Layer 7) ────────────────────────────
# Used by risk_guard.check_input_sanity to reject MARKET orders for
# these symbols outright (Breeze/SEBI does not permit market orders).
# ⚠️ DUPLICATION FLAG: adapters/icici_adapter.py ALSO defines its own
# INDIA_SYMBOLS = ["RELIANCE"] list, independently of this one, to
# avoid risk_guard.py importing from the adapters package (which would
# add an unwanted coupling - risk_guard shouldn't need to know about
# adapter internals). Keep these two lists in sync manually if India
# symbol coverage ever expands - there is no single source of truth
# enforcing that today.
INDIA_SYMBOLS = ["RELIANCE"]

# ── Market hours (UTC) ─────────────────────────────────
# NOTE: these are simplified single daily windows, not real exchange
# calendars - no half-days, no exchange holidays, no DST transition
# handling for exchanges that observe it (e.g. NYSE/LSE shift relative
# to UTC across DST changes; the values below are illustrative and
# must be verified/maintained against each exchange's actual current
# trading calendar before this is relied on for real order gating).
MARKET_HOURS = {
    "AAPL": {"open": "14:30", "close": "21:00", "exchange": "NYSE"},
    "RELIANCE": {"open": "03:45", "close": "10:00", "exchange": "NSE"},
    "VOD": {"open": "08:00", "close": "16:30", "exchange": "LSE"},
    "7203": {"open": "00:00", "close": "06:00", "exchange": "TSE"},
    "BHP": {"open": "00:00", "close": "06:00", "exchange": "ASX"},
    "ASML": {"open": "08:00", "close": "16:30", "exchange": "Euronext"},
}

# ── Currency mapping, used by check_max_order_value ───
SYMBOL_CURRENCY = {
    "AAPL": "USD",
    "RELIANCE": "INR",
    "VOD": "GBP",
    "7203": "JPY",
    "BHP": "AUD",
    "ASML": "EUR",
}
