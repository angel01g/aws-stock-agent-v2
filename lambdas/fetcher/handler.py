"""
PAPER TRADING ONLY until LIVE mode is explicitly enabled.
Not financial advice. Trading involves risk of loss.
Kill switch and duplicate order filter are always enforced.

lambdas/fetcher/handler.py
----------------------------
Trigger: EventBridge, every 1 minute.

- Reads the Twelve Data API key from Secrets Manager (never from an env
  var, never logged).
- Fetches OHLCV quote data for every symbol in config.SYMBOLS.
- Publishes each successfully-fetched quote as a JSON record onto the
  StockPriceStream Kinesis stream for the Processor Lambda to consume.
- A failure fetching one symbol is logged and the loop continues - one
  bad symbol/API error never blocks the rest of the batch.

SECURITY NOTE: the API key is fetched into a local variable and used only
to build the request URL. It is never printed, never included in any log
statement, and never set as an environment variable. If you add logging
here, scrub the key from any exception text before printing it.
"""

import json
import os
import time
import urllib.error
import urllib.request

import boto3

import config

kinesis = boto3.client("kinesis")
secrets = boto3.client("secretsmanager")

KINESIS_STREAM_NAME = os.environ["KINESIS_STREAM_NAME"]
TWELVE_DATA_SECRET_ARN = os.environ["TWELVE_DATA_SECRET_ARN"]

_api_key_cache = None


def _get_api_key() -> str:
    """Fetch the Twelve Data API key from Secrets Manager. Cached for the
    lifetime of the Lambda execution environment only (not persisted,
    not logged)."""
    global _api_key_cache
    if _api_key_cache:
        return _api_key_cache

    resp = secrets.get_secret_value(SecretId=TWELVE_DATA_SECRET_ARN)
    secret = resp["SecretString"]
    try:
        parsed = json.loads(secret)
        _api_key_cache = parsed.get("api_key", secret)
    except json.JSONDecodeError:
        _api_key_cache = secret
    return _api_key_cache


def _redact(message: str, api_key: str) -> str:
    """Scrub the API key out of any string before it is logged."""
    if api_key and api_key in message:
        return message.replace(api_key, "***REDACTED***")
    return message


def _fetch_quote(td_symbol: str, api_key: str) -> dict:
    url = f"{config.TWELVE_DATA_BASE_URL}?symbol={td_symbol}&apikey={api_key}"
    req = urllib.request.Request(url, headers={"User-Agent": "stock-agent-fetcher/2.0"})
    try:
        with urllib.request.urlopen(req, timeout=config.REQUEST_TIMEOUT_SECONDS) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body)
    except urllib.error.HTTPError as e:
        return {"error": f"HTTP {e.code}"}
    except urllib.error.URLError as e:
        # URLError can embed the request URL (with the API key) in its
        # string representation - redact before returning/logging.
        return {"error": _redact(str(e.reason), api_key)}
    except Exception as e:  # noqa: BLE001 - never let one symbol crash the batch
        return {"error": _redact(str(e), api_key)}


def handler(event, context):
    api_key = _get_api_key()
    now_ms = int(time.time() * 1000)
    now_s = int(time.time())
    expiry = now_s + (config.QUOTE_RETENTION_DAYS * 24 * 3600)

    records = []
    errors = []

    for td_symbol, display_symbol, market, region in config.SYMBOLS:
        quote = _fetch_quote(td_symbol, api_key)

        if "error" in quote or quote.get("status") == "error":
            detail = quote.get("message", quote.get("error", "unknown error"))
            errors.append({"symbol": display_symbol, "detail": _redact(str(detail), api_key)})
            continue

        try:
            payload = {
                "symbol": display_symbol,
                "market": market,
                "region": region,
                "open": float(quote.get("open", 0)),
                "high": float(quote.get("high", 0)),
                "low": float(quote.get("low", 0)),
                "close": float(quote.get("close", quote.get("price", 0))),
                "volume": int(float(quote.get("volume", 0) or 0)),
                "previous_close": float(quote.get("previous_close", 0)),
                "change": float(quote.get("change", 0)),
                "percent_change": float(quote.get("percent_change", 0)),
                "currency": quote.get("currency", ""),
                "exchange": quote.get("exchange", market),
                "timestamp": now_ms,
                "expiry": expiry,
            }
        except (TypeError, ValueError) as e:
            errors.append({"symbol": display_symbol, "detail": f"parse error: {e}"})
            continue

        records.append(
            {
                "Data": json.dumps(payload).encode("utf-8"),
                "PartitionKey": display_symbol,
            }
        )

    sent = 0
    failed = 0
    if records:
        put_resp = kinesis.put_records(StreamName=KINESIS_STREAM_NAME, Records=records)
        failed = put_resp.get("FailedRecordCount", 0)
        sent = len(records) - failed

    result = {"sent": sent, "failed": failed, "errors": errors}
    print(json.dumps(result))  # safe to log - already redacted above
    return result
