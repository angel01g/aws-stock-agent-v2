// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/components/AuditPanel.jsx
// --------------------------------------------
// Admin-only. Read-only - no delete, no edit, ever (matches the
// backend's AuditLogTable IAM: no role anywhere is granted
// DeleteItem/UpdateItem on it, and this UI reflects that by not even
// offering the affordance).

import React, { useState, useEffect, useMemo } from "react";
import { fetchAuthSession } from "aws-amplify/auth";
import { useAuth } from "../context/AuthContext";
import { API_ENDPOINT, SYMBOLS } from "../config";

const OUTCOME_COLORS = {
  FILLED: "text-bull",
  BLOCKED: "text-warning",
  ERROR: "text-bear",
  RECEIVED: "text-neutral",
  RISK_CHECKED: "text-neutral",
};

export default function AuditPanel() {
  const { isAdmin } = useAuth();
  const [entries, setEntries] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [expandedId, setExpandedId] = useState(null);
  const [symbolFilter, setSymbolFilter] = useState("ALL");
  const [outcomeFilter, setOutcomeFilter] = useState("ALL");

  useEffect(() => {
    if (!isAdmin) return;
    let cancelled = false;

    async function fetchAudit() {
      setLoading(true);
      setError(null);
      try {
        const session = await fetchAuthSession();
        const token = session.tokens?.accessToken?.toString();
        const resp = await fetch(`${API_ENDPOINT}/api/orders/audit`, {
          headers: { Authorization: token },
        });
        if (!resp.ok) throw new Error(`Request failed (${resp.status})`);
        const data = await resp.json();
        if (!cancelled) setEntries(Array.isArray(data.entries) ? data.entries : []);
      } catch (e) {
        if (!cancelled) setError(e.message);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    fetchAudit();
    return () => {
      cancelled = true;
    };
  }, [isAdmin]);

  const filtered = useMemo(() => {
    return entries.filter((e) => {
      if (symbolFilter !== "ALL" && e.symbol !== symbolFilter) return false;
      if (outcomeFilter !== "ALL" && e.status !== outcomeFilter) return false;
      return true;
    });
  }, [entries, symbolFilter, outcomeFilter]);

  if (!isAdmin) {
    return <div className="text-neutral text-sm text-center py-6">Admin access required.</div>;
  }

  return (
    <div className="bg-panel rounded-lg border border-border p-3">
      <h4 className="text-neutral text-xs uppercase tracking-wide mb-2">Audit Log (read-only)</h4>

      <div className="flex gap-2 mb-2">
        <select
          value={symbolFilter}
          onChange={(e) => setSymbolFilter(e.target.value)}
          className="bg-surface text-white text-xs rounded border border-border px-2 py-1"
        >
          <option value="ALL">All symbols</option>
          {SYMBOLS.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
        <select
          value={outcomeFilter}
          onChange={(e) => setOutcomeFilter(e.target.value)}
          className="bg-surface text-white text-xs rounded border border-border px-2 py-1"
        >
          <option value="ALL">All outcomes</option>
          <option value="FILLED">FILLED</option>
          <option value="BLOCKED">BLOCKED</option>
          <option value="ERROR">ERROR</option>
        </select>
      </div>

      {loading && <div className="text-neutral text-sm text-center py-6 animate-pulse">Loading audit log…</div>}
      {error && !loading && <div className="text-bear text-sm text-center py-4">{error}</div>}

      {!loading && !error && filtered.length === 0 && (
        <div className="text-neutral text-sm text-center py-6">No audit entries match these filters.</div>
      )}

      {!loading && !error && filtered.length > 0 && (
        <table className="w-full text-xs text-left">
          <thead>
            <tr className="text-neutral border-b border-border">
              <th className="py-1 pr-2">Time</th>
              <th className="py-1 pr-2">Symbol</th>
              <th className="py-1 pr-2">Side</th>
              <th className="py-1 pr-2">Qty</th>
              <th className="py-1 pr-2">Mode</th>
              <th className="py-1 pr-2">Outcome</th>
              <th className="py-1">UserId</th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((entry) => {
              const isExpanded = expandedId === `${entry.orderId}-${entry.timestamp}`;
              return (
                <React.Fragment key={`${entry.orderId}-${entry.timestamp}`}>
                  <tr
                    className="border-b border-border/50 cursor-pointer"
                    onClick={() => setExpandedId(isExpanded ? null : `${entry.orderId}-${entry.timestamp}`)}
                  >
                    <td className="py-1 pr-2 text-neutral whitespace-nowrap">
                      {entry.timestamp ? new Date(Number(entry.timestamp)).toLocaleString() : "—"}
                    </td>
                    <td className="py-1 pr-2 text-white">{entry.symbol || "—"}</td>
                    <td className={`py-1 pr-2 font-semibold ${entry.side === "BUY" ? "text-bull" : "text-bear"}`}>
                      {entry.side || "—"}
                    </td>
                    <td className="py-1 pr-2 text-neutral">{entry.quantity ?? "—"}</td>
                    <td className="py-1 pr-2 text-neutral">{entry.mode || "—"}</td>
                    <td className={`py-1 pr-2 font-semibold ${OUTCOME_COLORS[entry.status] || "text-neutral"}`}>
                      {entry.status}
                    </td>
                    {/* UserId shown only as the short prefix stored by the
                        backend (handler.py truncates to first 8 chars in
                        logs; the stored userId field itself is full-length
                        in AuditLogTable per spec - displaying it in full
                        here since this view is admin-only, unlike logs). */}
                    <td className="py-1 text-neutral">{entry.userId || "—"}</td>
                  </tr>
                  {isExpanded && (
                    <tr className="bg-surface/40">
                      <td colSpan={7} className="p-2 text-neutral text-xs">
                        <div className="font-semibold text-white mb-1">Risk check results:</div>
                        {Array.isArray(entry.results) && entry.results.length > 0 ? (
                          <ul className="list-disc list-inside">
                            {entry.results.map((r, i) => (
                              <li key={i} className={r.passed ? "text-bull" : "text-bear"}>
                                {r.check}: {r.passed ? "passed" : `blocked - ${r.reason}`}
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <div>No risk check details recorded for this entry.</div>
                        )}
                      </td>
                    </tr>
                  )}
                </React.Fragment>
              );
            })}
          </tbody>
        </table>
      )}
    </div>
  );
}
