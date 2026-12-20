// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/components/SignalHistory.jsx
// ------------------------------------------------
// Plain Tailwind table (no Recharts). Polls GET /api/signals every 30s
// (SIGNAL_HISTORY_POLL_MS) - a WebSocket push for new signals arrives
// in Layer 5, so this is intentionally poll-based for now.

import React, { useEffect, useState } from "react";
import { API_ENDPOINT, SIGNAL_HISTORY_POLL_MS, SIGNAL_HISTORY_LIMIT } from "../config";

export default function SignalHistory({ symbol }) {
  const [signals, setSignals] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [expandedId, setExpandedId] = useState(null);

  useEffect(() => {
    let cancelled = false;

    async function fetchSignals() {
      try {
        if (!API_ENDPOINT) throw new Error("API endpoint not configured.");
        const params = new URLSearchParams({ limit: String(SIGNAL_HISTORY_LIMIT) });
        if (symbol) params.set("symbol", symbol);
        const resp = await fetch(`${API_ENDPOINT}/api/signals?${params.toString()}`);
        if (!resp.ok) throw new Error(`Request failed (${resp.status})`);
        const data = await resp.json();
        if (!cancelled) {
          setSignals(Array.isArray(data.signals) ? data.signals : []);
          setError(null);
        }
      } catch (e) {
        if (!cancelled) setError(e.message);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    fetchSignals();
    const interval = setInterval(fetchSignals, SIGNAL_HISTORY_POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, [symbol]);

  return (
    <div className="bg-panel rounded-lg border border-border p-3">
      <h4 className="text-neutral text-xs uppercase tracking-wide mb-2">Signal History</h4>

      {loading && <div className="text-neutral text-sm text-center py-6 animate-pulse">Loading signals…</div>}
      {error && !loading && <div className="text-bear text-sm text-center py-6">{error}</div>}

      {!loading && !error && signals.length === 0 && (
        <div className="text-neutral text-sm text-center py-6">No signals yet</div>
      )}

      {!loading && !error && signals.length > 0 && (
        <table className="w-full text-xs text-left">
          <thead>
            <tr className="text-neutral border-b border-border">
              <th className="py-1 pr-2">Time</th>
              <th className="py-1 pr-2">Symbol</th>
              <th className="py-1 pr-2">Side</th>
              <th className="py-1 pr-2">Rule</th>
              <th className="py-1 pr-2">Conf.</th>
              <th className="py-1">Reasoning</th>
            </tr>
          </thead>
          <tbody>
            {signals.map((s) => {
              const isBuy = s.side === "BUY";
              const isExpanded = expandedId === s.signal_id;
              const reasoning = s.ai_reasoning || "";
              const truncated = reasoning.length > 60 && !isExpanded ? `${reasoning.slice(0, 60)}…` : reasoning;
              return (
                <tr key={s.signal_id} className={`border-b border-border/50 ${isBuy ? "bg-bull/5" : "bg-bear/5"}`}>
                  <td className="py-1 pr-2 text-neutral whitespace-nowrap">
                    {s.timestamp ? new Date(Number(s.timestamp)).toLocaleTimeString() : "—"}
                  </td>
                  <td className="py-1 pr-2 text-white">{s.symbol}</td>
                  <td className={`py-1 pr-2 font-semibold ${isBuy ? "text-bull" : "text-bear"}`}>{s.side}</td>
                  <td className="py-1 pr-2 text-neutral">{s.rule_name}</td>
                  <td className="py-1 pr-2 text-neutral">{s.confidence != null ? `${Math.round(s.confidence * 100)}%` : "—"}</td>
                  <td
                    className="py-1 text-neutral cursor-pointer"
                    onClick={() => setExpandedId(isExpanded ? null : s.signal_id)}
                  >
                    {truncated || "—"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </div>
  );
}
