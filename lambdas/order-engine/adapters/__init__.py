# PAPER TRADING ONLY until LIVE is explicitly enabled.
# Not financial advice. Trading involves risk of loss.
#
# lambdas/order-engine/adapters/__init__.py
# Deliberately empty - makes adapters/ a package so
# "from adapters.alpaca_adapter import AlpacaAdapter" works (see the
# import-path note in alpaca_adapter.py for why this is a FLAT import,
# not the relative ".."-style import originally specified).
