"""
PAPER TRADING ONLY until LIVE is explicitly enabled.
Not financial advice. Trading involves risk of loss.

lambdas/order-engine/adapters/alpaca_adapter.py
-----------------------------------------------------
⚠️ IMPORT PATH FIX: the original spec for this file used
`from ..broker_adapter import BrokerAdapter` (a relative parent-package
import). That only works if lambdas/order-engine/ itself is a proper
Python package (i.e. has its own __init__.py) AND the Lambda deployment
zip preserves that package structure with order-engine/ as a
subdirectory of something importable - which is not how this project's
other Lambdas are packaged (see lambdas/fetcher, lambdas/processor,
etc. - each ships as a flat directory with handler.py at the zip root,
no __init__.py, no parent package). Using ".." here would raise
"ImportError: attempted relative import beyond top-level package" at
runtime in the actual deployed Lambda, not just a lint warning - a
real break, not a style nit. Fixed below to a flat `from broker_adapter
import BrokerAdapter` import, which works the same way
lambdas/order-engine/handler.py already imports `from broker_adapter
import get_adapter` (flat, no relative dots) - consistent with how
this Lambda's deployment package is actually structured.
"""

from broker_adapter import BrokerAdapter
from adapters.alpaca import submit_order, get_order_by_client_id

US_SYMBOLS = ["AAPL"]  # extend as verified


class AlpacaAdapter(BrokerAdapter):
    def __init__(self, mode: str):
        self.mode = mode

    def execute_order(self, order: dict) -> dict:
        # Reconcile first: if client_order_id already exists at Alpaca,
        # return that result instead of submitting again. This is the
        # idempotency safeguard against duplicate submission on retry.
        existing = get_order_by_client_id(order["client_order_id"], self.mode)
        if existing:
            return existing
        return submit_order(order, self.mode)
