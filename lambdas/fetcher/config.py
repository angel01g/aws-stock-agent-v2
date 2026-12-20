"""
PAPER TRADING ONLY until LIVE mode is explicitly enabled.
Not financial advice. Trading involves risk of loss.
Kill switch and duplicate order filter are always enforced.

lambdas/fetcher/config.py
---------------------------
Configuration constants for the Fetcher Lambda. No secrets here -
API keys live only in Secrets Manager (see handler.py).
"""

# Symbols to fetch each cycle.
#
# SYMBOL FORMAT VERIFICATION STATUS (as of this writing):
# Twelve Data's documented batch-request example confirms the format is
# "SYMBOL:EXCHANGE" where EXCHANGE is the exchange's *display name* (not
# necessarily its MIC code) - e.g. their own docs show "SBIN:NSE" for an
# Indian NSE stock. That confirms "RELIANCE:NSE" below is almost certainly
# correct (same exchange, same naming convention).
#
# However, the exact display names Twelve Data uses for LSE, the Tokyo
# Stock Exchange, ASX, and Euronext are NOT published in their static
# docs - only discoverable by querying the live /exchanges or
# /stocks?symbol=<ticker> endpoint with a real API key, since the same
# physical exchange is sometimes listed under its MIC code (e.g. XLON,
# XTKS, XASX, XAMS) and sometimes a display name, depending on the
# dataset. DO NOT trust the four flagged entries below until verified
# live - run, e.g.:
#   https://api.twelvedata.com/stocks?symbol=VOD&country=United Kingdom
#   https://api.twelvedata.com/stocks?symbol=7203&country=Japan
#   https://api.twelvedata.com/stocks?symbol=BHP&country=Australia
#   https://api.twelvedata.com/stocks?symbol=ASML&country=Netherlands
# and read back the "exchange" field Twelve Data actually returns, then
# update the tuples below to match exactly.
#
# Each entry: (twelve_data_symbol, display_symbol, market_code, region)
SYMBOLS = [
    ("AAPL", "AAPL", "NYSE", "North America"),
    ("RELIANCE:NSE", "RELIANCE", "NSE", "Asia"),  # confirmed pattern per Twelve Data docs
    ("VOD:LSE", "VOD", "LSE", "Europe"),  # UNVERIFIED - confirm exchange name live
    ("7203:TSE", "7203", "TSE", "Asia"),  # UNVERIFIED - confirm exchange name live
    ("BHP:ASX", "BHP", "ASX", "Oceania"),  # UNVERIFIED - confirm exchange name live
    ("ASML:EURONEXT", "ASML", "EURONEXT", "Europe"),  # UNVERIFIED - confirm exchange name live
]

TWELVE_DATA_BASE_URL = "https://api.twelvedata.com/quote"

# HTTP timeout per symbol fetch, in seconds.
REQUEST_TIMEOUT_SECONDS = 10

# How long DynamoDB TTL keeps a StockQuotes row before expiry (processor
# Lambda sets `expiry` using this - kept here too so fetcher/processor
# agree on retention policy if either needs to reference it).
QUOTE_RETENTION_DAYS = 7
