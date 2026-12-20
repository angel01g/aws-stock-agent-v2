// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/components/OrderConfirmDialog.jsx
// -----------------------------------------------------
// LIVE mode requires the user to TYPE the symbol to confirm - not just
// click a checkbox - per spec. Submits to POST /orders using the
// Cognito-authenticated session's access token (Amplify manages token
// attachment; this uses fetchAuthSession to get the token explicitly
// since this project doesn't use Amplify's generated API client).

import React, { useState } from "react";
import { fetchAuthSession } from "aws-amplify/auth";
import { API_ENDPOINT } from "../config";

export default function OrderConfirmDialog({ order, onConfirm, onCancel }) {
  const [typedSymbol, setTypedSymbol] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);

  // NOTE: trading mode (PAPER/LIVE) is not threaded through to this
  // component as a prop in this layer - OrderTicket doesn't currently
  // fetch/pass it. Defaulting to PAPER display here since Layer 5's
  // order engine always executes as PAPER regardless (get_adapter()
  // always returns PaperAdapter per Part 2) - the LIVE-mode confirmation
  // UI below is built per spec but has no live path to actually trigger
  // until Layer 8 wires real LIVE routing.
  const mode = order.mode || "PAPER";
  const isLive = mode === "LIVE";
  const canConfirm = !isLive || typedSymbol.trim().toUpperCase() === order.symbol?.toUpperCase();

  async function handleConfirm() {
    if (!canConfirm || submitting) return;
    setSubmitting(true);
    setError(null);

    try {
      const session = await fetchAuthSession();
      const token = session.tokens?.accessToken?.toString();
      if (!token) throw new Error("Not authenticated");

      const clientOrderId =
        typeof crypto !== "undefined" && crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`;

      const resp = await fetch(`${API_ENDPOINT}/api/orders`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: token,
        },
        body: JSON.stringify({
          symbol: order.symbol,
          side: order.side,
          quantity: Number(order.quantity),
          order_type: order.orderType,
          limit_price: order.orderType === "LIMIT" ? Number(order.limitPrice) : undefined,
          client_order_id: clientOrderId,
        }),
      });

      const data = await resp.json();
      if (!resp.ok) {
        throw new Error(data.error || `Order failed (${resp.status})`);
      }
      setResult(data);
    } catch (e) {
      setError(e.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
      <div className="bg-panel border border-border rounded-lg p-4 w-80">
        {!result && !error && (
          <>
            <h4 className="text-white font-semibold mb-3">{isLive ? "Confirm LIVE Order" : "Confirm Paper Order"}</h4>
            <div className="text-sm text-neutral mb-3 space-y-1">
              <div>
                Symbol: <span className="text-white">{order.symbol}</span>
              </div>
              <div>
                Side: <span className={order.side === "BUY" ? "text-bull" : "text-bear"}>{order.side}</span>
              </div>
              <div>
                Quantity: <span className="text-white">{order.quantity}</span>
              </div>
              <div>
                Est. Price: <span className="text-white">{order.estimatedCost ?? "—"}</span>
              </div>
              <div>
                Mode: <span className="text-white">{mode}</span>
              </div>
            </div>

            {isLive && (
              <div className="mb-3">
                <div className="text-warning text-xs mb-2">
                  ⚠️ CONFIRM REAL ORDER — This uses real money. ⚠️ This order will be sent to your broker.
                </div>
                <label className="text-neutral text-xs block mb-1">Type "{order.symbol}" to confirm</label>
                <input
                  type="text"
                  value={typedSymbol}
                  onChange={(e) => setTypedSymbol(e.target.value)}
                  className="w-full bg-surface text-white text-sm rounded border border-border px-2 py-1"
                />
              </div>
            )}

            <div className="text-neutral text-xs mb-3">Not financial advice. You are responsible for this order.</div>

            <div className="flex gap-2">
              <button onClick={onCancel} className="flex-1 border border-border text-neutral rounded py-2 text-sm">
                Cancel
              </button>
              <button
                onClick={handleConfirm}
                disabled={!canConfirm || submitting}
                className={`flex-1 rounded py-2 text-sm font-semibold text-white disabled:opacity-40 ${
                  isLive ? "bg-bear" : "bg-bull"
                }`}
              >
                {submitting ? "Submitting…" : isLive ? "CONFIRM REAL ORDER" : "Submit Paper Order"}
              </button>
            </div>
          </>
        )}

        {result && (
          <div>
            <div className="text-bull font-semibold mb-2">Order {result.status}</div>
            <div className="text-neutral text-xs mb-3">Order ID: {result.orderId}</div>
            <button onClick={onConfirm} className="w-full bg-accent text-white rounded py-2 text-sm">
              Close
            </button>
          </div>
        )}

        {error && (
          <div>
            <div className="text-bear font-semibold mb-2">Order failed</div>
            <div className="text-neutral text-xs mb-3">{error}</div>
            <button onClick={onCancel} className="w-full border border-border text-neutral rounded py-2 text-sm">
              Close
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
