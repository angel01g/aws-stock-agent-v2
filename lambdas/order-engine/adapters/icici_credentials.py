"""
PAPER TRADING ONLY until LIVE is explicitly enabled.
Not financial advice. Trading involves risk of loss.
Kill switch and duplicate-order filter always enforced.

lambdas/order-engine/adapters/icici_credentials.py
----------------------------------------------------------
Short-TTL credential cache for the ICICI Breeze secret. Unlike the
Alpaca adapter's lru_cache-forever (Layer 6), this cache expires after
CACHE_TTL_SECONDS so a session_token updated in Secrets Manager (via
the manual out-of-band refresh process - see README.md) is picked up
within a bounded window rather than requiring every warm Lambda
container to recycle before it notices a refreshed token.

Credentials are NEVER logged, NEVER returned in any exception message,
and NEVER written anywhere other than this in-memory cache (which lives
only as long as the Lambda execution environment).
"""

import json
import os
import time

import boto3

CACHE_TTL_SECONDS = 300  # 5 minutes, per project constraint

_cache = {"creds": None, "fetched_at": 0.0}


def get_credentials(force_refresh: bool = False) -> dict:
    """Returns {api_key, api_secret, session_token}. Re-fetches from
    Secrets Manager if the cache is empty, expired, or force_refresh is
    True (used after a SessionExpiredError, to pick up a session_token
    that may have just been refreshed out-of-band)."""
    now = time.time()
    if not force_refresh and _cache["creds"] is not None and (now - _cache["fetched_at"]) < CACHE_TTL_SECONDS:
        return _cache["creds"]

    secret_arn = os.environ["ICICI_BREEZE_SECRET_ARN"]
    client = boto3.client("secretsmanager")
    resp = client.get_secret_value(SecretId=secret_arn)
    creds = json.loads(resp["SecretString"])

    _cache["creds"] = creds
    _cache["fetched_at"] = now
    return creds


def clear_cache():
    """Used by tests, and after a confirmed session-expiry error, to
    force the next get_credentials() call to re-fetch rather than wait
    out the TTL."""
    _cache["creds"] = None
    _cache["fetched_at"] = 0.0
