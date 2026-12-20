// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/pages/BacktestPage.jsx
// ---------------------------------------
// Backtest form + results page. Submits to POST /api/backtest, which
// can take 5-15s (Athena query + simulation), so the loading state is
// deliberately prominent rather than a quick spinner.

import React, { useState } from "react";
import EquityCurveChart from "../components/EquityCurveChart";
import TradeListTable from "../components/TradeListTable";
import ThresholdTuner from "../components/ThresholdTuner";
import { API_ENDPOINT, SYMBOLS } from "../config";

const MAX_RANGE_DAYS = 730;

function daysBetween(a, b) {
  if (!a || !b) return 0;
  return Math.abs((new Date(b) - new Date(a)) / (1000 * 60 * 60 * 24));
}

export default function BacktestPage() {
  const [selectedSymbols, setSelectedSymbols] = useState([SYMBOLS[0]]);
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [overrides, setOverrides] = useState({});
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [results, setResults] = useState(null);

  const rangeDays = daysBetween(startDate, endDate);
  const rangeTooLong = rangeDays > MAX_RANGE_DAYS;
  const canSubmit = selectedSymbols.length > 0 && startDate && endDate && !rangeTooLong && !loading;

  function toggleSymbol(symbol) {
    setSelectedSymbols((prev) => (prev.includes(symbol) ? prev.filter((s) => s !== symbol) : [...prev, symbol]));
  }

  async function handleSubmit(e) {
    e.preventDefault();
    if (!canSubmit) return;
    setLoading(true);
    setError(null);
    setResults(null);

    try {
      if (!API_ENDPOINT) throw new Error("API endpoint not configured.");
      const resp = await fetch(`${API_ENDPOINT}/api/backtest`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ symbols: selectedSymbols, startDate, endDate, overrides }),
      });
      if (!resp.ok) {
        const body = await resp.json().catch(() => ({}));
        throw new Error(body.error || `Request failed (${resp.status})`);
      }
      const data = await resp.json();
      setResults(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="p-4 max-w-5xl mx-auto">
      {/* Always-visible, non-dismissable warning banner */}
      <div className="bg-warning/20 border border-warning text-warning text-sm rounded-lg p-3 mb-4">
        ⚠️ Backtests are hypothetical. Past performance does not predict future results. Slippage and commission
        estimates may not reflect real costs.
      </div>

      <h2 className="text-white text-xl font-semibold mb-4">Backtest</h2>

      <form onSubmit={handleSubmit} className="bg-panel border border-border rounded-lg p-4 mb-4">
        <div className="mb-3">
          <label className="text-neutral text-xs uppercase tracking-wide block mb-1">Symbols</label>
          <div className="flex flex-wrap gap-2">
            {SYMBOLS.map((symbol) => (
              <button
                type="button"
                key={symbol}
                onClick={() => toggleSymbol(symbol)}
                className={`px-3 py-1 rounded-full text-sm border ${
                  selectedSymbols.includes(symbol) ? "bg-accent border-accent text-white" : "border-border text-neutral"
                }`}
              >
                {symbol}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3 mb-3">
          <div>
            <label className="text-neutral text-xs uppercase tracking-wide block mb-1">Start Date</label>
            <input
              type="date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              className="w-full bg-surface text-white text-sm rounded border border-border px-2 py-1"
            />
          </div>
          <div>
            <label className="text-neutral text-xs uppercase tracking-wide block mb-1">End Date</label>
            <input
              type="date"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
              className="w-full bg-surface text-white text-sm rounded border border-border px-2 py-1"
            />
          </div>
        </div>

        {rangeTooLong && (
          <div className="text-bear text-xs mb-3">Date range cannot exceed {MAX_RANGE_DAYS} days (2 years).</div>
        )}

        <button
          type="button"
          onClick={() => setShowAdvanced((v) => !v)}
          className="text-accent text-xs hover:underline mb-3"
        >
          {showAdvanced ? "▾ Hide advanced thresholds" : "▸ Show advanced thresholds"}
        </button>
        {showAdvanced && <ThresholdTuner overrides={overrides} onChange={setOverrides} />}

        <button
          type="submit"
          disabled={!canSubmit}
          className="w-full mt-3 bg-accent text-white rounded py-2 font-semibold disabled:opacity-40 disabled:cursor-not-allowed"
        >
          {loading ? "Running backtest… (this can take 5-15s)" : "Run Backtest"}
        </button>
      </form>

      {loading && (
        <div className="text-neutral text-sm text-center py-8 animate-pulse">
          Querying historical data and simulating trades…
        </div>
      )}

      {error && !loading && <div className="text-bear text-sm text-center py-4">{error}</div>}

      {results && !loading && (
        <div className="flex flex-col gap-4">
          {results.results.map((r) =>
            r.error ? (
              <div key={r.symbol} className="bg-panel border border-border rounded-lg p-4 text-bear text-sm">
                {r.symbol}: {r.error}
              </div>
            ) : (
              <div key={r.symbol} className="bg-panel border border-border rounded-lg p-4">
                <h3 className="text-white font-semibold mb-2">{r.symbol}</h3>
                {r.warning && <div className="text-warning text-xs mb-2">{r.warning}</div>}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-sm mb-3">
                  <div>
                    <div className="text-neutral text-xs">Total Return</div>
                    <div className={r.totalReturnPct >= 0 ? "text-bull" : "text-bear"}>{r.totalReturnPct}%</div>
                  </div>
                  <div>
                    <div className="text-neutral text-xs">Win Rate</div>
                    <div className="text-white">{r.winRatePct}%</div>
                  </div>
                  <div>
                    <div className="text-neutral text-xs">Max Drawdown</div>
                    <div className="text-bear">{r.maxDrawdownPct}%</div>
                  </div>
                  <div>
                    <div className="text-neutral text-xs">Sharpe</div>
                    <div className="text-white">{r.sharpeRatio ?? "—"}</div>
                  </div>
                </div>
                <EquityCurveChart equityCurve={r.equityCurve} startingCapital={100000} />
                <TradeListTable trades={r.tradeList} />
              </div>
            )
          )}
        </div>
      )}
    </div>
  );
}
