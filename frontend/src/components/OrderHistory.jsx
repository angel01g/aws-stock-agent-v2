// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/components/OrderHistory.jsx
// ------------------------------------------------
// Polls GET /orders/history every 30s. Same backend-handler gap noted
// in AuditPanel.jsx applies here too - the route exists in
// infra/05-api.yaml but lambdas/order-engine/handler.py (Part 2) only
// implements POST /orders, not this GET path.

import React, { useState, useEffect } from "react";
import { fetchAuthSession } from "aws-amplify/auth";
import { useAuth } from "../context/AuthContext";
import { API_ENDPOINT } from "../config";

const POLL_MS = 30000;

export default function OrderHistory() {
  const { isAuthenticated } = useAuth();
  const [orders, setOrders] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!isAuthenticated) return;
    let cancelled = false;

    async function fetchHistory() {
      try {
        const session = await fetchAuthSession();
        const token = session.tokens?.accessToken?.toString();
        const resp = await fetch(`${API_ENDPOINT}/api/orders/history`, {
          headers: { Authorization: token },
        });
        if (!resp.ok) throw new Error(`Request failed (${resp.status})`);
        const data = await resp.json();
        if (!cancelled) {
          setOrders(Array.isArray(data.orders) ? data.orders : []);
          setError(null);
        }
      } catch (e) {
        if (!cancelled) setError(e.message);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    fetchHistory();
    const interval = setInterval(fetchHistory, POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, [isAuthenticated]);

  if (!isAuthenticated) {
    return <div className="text-neutral text-sm text-center py-6">Sign in to view order history.</div>;
  }

  return (
    <div className="bg-panel rounded-lg border border-border p-3">
      <h4 className="text-neutral text-xs uppercase tracking-wide mb-2">Order History</h4>

      {loading && <div className="text-neutral text-sm text-center py-6 animate-pulse">Loading…</div>}
      {error && !loading && <div className="text-bear text-sm text-center py-4">{error}</div>}
      {!loading && !error && orders.length === 0 && (
        <div className="text-neutral text-sm text-center py-6">No orders yet.</div>
      )}

      {!loading && !error && orders.length > 0 && (
        <table className="w-full text-xs text-left">
          <thead>
            <tr className="text-neutral border-b border-border">
              <th className="py-1 pr-2">Time</th>
              <th className="py-1 pr-2">Symbol</th>
              <th className="py-1 pr-2">Side</th>
              <th className="py-1 pr-2">Qty</th>
              <th className="py-1 pr-2">Fill Price</th>
              <th className="py-1 pr-2">Status</th>
              <th className="py-1 pr-2">Mode</th>
              <th className="py-1">P&amp;L</th>
            </tr>
          </thead>
          <tbody>
            {orders.map((o) => (
              <tr key={o.orderId} className="border-b border-border/50">
                <td className="py-1 pr-2 text-neutral whitespace-nowrap">
                  {o.timestamp ? new Date(Number(o.timestamp)).toLocaleString() : "—"}
                </td>
                <td className="py-1 pr-2 text-white">{o.symbol}</td>
                <td className={`py-1 pr-2 font-semibold ${o.side === "BUY" ? "text-bull" : "text-bear"}`}>{o.side}</td>
                <td className="py-1 pr-2 text-neutral">{o.quantity}</td>
                <td className="py-1 pr-2 text-neutral">{o.fillPrice ?? "—"}</td>
                <td className="py-1 pr-2 text-neutral">{o.status}</td>
                <td className="py-1 pr-2">
                  <span className={o.mode === "LIVE" ? "" : ""}>{o.mode === "LIVE" ? "🔴 LIVE" : "📄 PAPER"}</span>
                </td>
                <td className={`py-1 ${o.pnl == null ? "text-neutral" : o.pnl >= 0 ? "text-bull" : "text-bear"}`}>
                  {o.pnl != null ? o.pnl : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
