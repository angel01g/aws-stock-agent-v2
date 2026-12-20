"""
PAPER TRADING ONLY. Not financial advice.
Trading involves risk of loss.

lambdas/order-engine/broker_adapter.py
--------------------------------------------
Broker abstraction. Layer 5 only ever returns PaperAdapter - Alpaca and
ICICI raise NotImplementedError until Layers 6/7 wire them in.
"""

import os
import time
import uuid
from abc import ABC, abstractmethod
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

dynamodb = boto3.resource("dynamodb")

ORDERS_TABLE = os.environ["ORDERS_TABLE"]
STOCK_QUOTES_TABLE = os.environ["STOCK_QUOTES_TABLE"]

orders_table = dynamodb.Table(ORDERS_TABLE)
quotes_table = dynamodb.Table(STOCK_QUOTES_TABLE)


class BrokerAdapter(ABC):
    @abstractmethod
    def execute_order(self, order: dict) -> dict:
        """Returns {orderId, status, fillPrice, fillQty, brokerOrderId, mode, timestamp}."""
        raise NotImplementedError


class PaperAdapter(BrokerAdapter):
    """Simulated fills only. No external API call. Always available,
    regardless of trading mode, until Layers 6/7 wire in real brokers."""

    def _get_last_price(self, symbol: str) -> float | None:
        resp = quotes_table.query(
            KeyConditionExpression=Key("symbol").eq(symbol),
            ScanIndexForward=False,
            Limit=1,
        )
        items = resp.get("Items", [])
        if not items:
            return None
        return float(items[0]["close"])

    def execute_order(self, order: dict) -> dict:
        symbol = order["symbol"]
        last_price = self._get_last_price(symbol)

        if last_price is None:
            # No known price to fill against - per spec this should not
            # silently succeed. A LIMIT order could arguably fill at its
            # own limit_price, but that's not what the live market price
            # is, so we still reject rather than fabricate a fill price.
            return {
                "orderId": str(uuid.uuid4()),
                "status": "REJECTED",
                "fillPrice": None,
                "fillQty": 0,
                "brokerOrderId": None,
                "mode": "PAPER",
                "timestamp": int(time.time() * 1000),
                "reason": f"no known price for {symbol} - cannot simulate a fill",
            }

        order_id = str(uuid.uuid4())
        now_ms = int(time.time() * 1000)
        qty = float(order["quantity"])

        orders_table.put_item(
            Item={
                "userId": order["userId"],
                "orderId": order_id,
                "symbol": symbol,
                "side": order["side"],
                "quantity": Decimal(str(qty)),
                "orderType": order["order_type"],
                "limitPrice": Decimal(str(order["limit_price"])) if order.get("limit_price") else None,
                "fillPrice": Decimal(str(last_price)),
                "status": "FILLED",
                "mode": "PAPER",
                "brokerOrderId": None,
                "clientOrderId": order["client_order_id"],
                "timestamp": now_ms,
            }
        )

        return {
            "orderId": order_id,
            "status": "FILLED",
            "fillPrice": last_price,
            "fillQty": qty,
            "brokerOrderId": None,
            "mode": "PAPER",
            "timestamp": now_ms,
        }


def get_adapter(mode: str, market: str, symbol: str) -> BrokerAdapter:
    """
    Layer 8 routing (LIVE now active):
      mode == LIVE:
        - US symbol    -> AlpacaAdapter("LIVE")
        - India symbol -> IciciAdapter() (Breeze has no separate
          live/paper client distinction the way Alpaca does - its
          session credentials in Secrets Manager determine which
          account/environment orders actually hit. There is no
          IciciAdapter(live=True) constructor - that shape from an
          earlier draft of this spec predates Layer 7's real
          implementation, which uses a single no-arg IciciAdapter().
          "LIVE" vs "PAPER" for ICICI in this codebase is therefore
          governed entirely by IciciOrdersEnabled + whatever real
          credentials are in the Breeze secret - NOT by a constructor
          argument. Flagging this explicitly since it differs from the
          Alpaca pattern.)
        - other symbol -> PaperAdapter()
      mode != LIVE (PAPER):
        - US symbol + BROKER_PAPER_ENABLED=true    -> AlpacaAdapter("PAPER")
        - India symbol + BROKER_PAPER_ENABLED=true -> IciciAdapter()
        - other                                    -> PaperAdapter()

    ⚠️ Reaching mode=="LIVE" here requires SettingsTable's TradingMode
    to have been switched via lambdas/live-mode/handler.py, which (as
    built in this layer) ALWAYS fails its paper_orders_verified safety
    check - meaning LIVE mode cannot currently be activated at all
    through the normal admin flow. This function's LIVE branch is
    real, tested code, but is not reachable end-to-end until that gap
    in live-mode/handler.py is closed.
    """
    import os
    from adapters.alpaca_adapter import AlpacaAdapter, US_SYMBOLS
    from adapters.icici_adapter import IciciAdapter, INDIA_SYMBOLS

    broker_paper_enabled = os.environ.get("BROKER_PAPER_ENABLED", "false").lower() == "true"

    if symbol in US_SYMBOLS:
        if mode == "LIVE":
            return AlpacaAdapter("LIVE")
        if broker_paper_enabled:
            return AlpacaAdapter("PAPER")

    if symbol in INDIA_SYMBOLS:
        if mode == "LIVE":
            return IciciAdapter()
        if broker_paper_enabled:
            return IciciAdapter()

    return PaperAdapter()
