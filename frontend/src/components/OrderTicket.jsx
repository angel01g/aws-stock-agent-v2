// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/components/OrderTicket.jsx
// -------------------------------------------
// Reads from OrderTicketContext. Submit opens OrderConfirmDialog rather
// than submitting directly - this component never calls POST /orders
// itself, that happens in OrderConfirmDialog after explicit confirmation.
//
// Disabled (with a visible reason) when: user is not isTrader, kill
// switch is ON, or the symbol isn't in ALLOWED_SYMBOLS.
//
// ⚠️ KILL SWITCH READ GAP: same issue as ModeBanner - there is no GET
// route for kill-switch state yet (only POST /settings/kill-switch to
// set it). This component calls GET /api/settings per this layer's
// literal spec for KillSwitchButton, reused here too, but it will 404
// until that read path exists.

import React, { useState, useEffect } from "react";
import { useOrderTicket } from "../context/OrderTicketContext";
import { useAuth } from "../context/AuthContext";
import OrderConfirmDialog from "./OrderConfirmDialog";
import { SYMBOLS, API_ENDPOINT } from "../config";

// Layer 7: Breeze/SEBI does not permit MARKET orders for India symbols
// (confirmed against official ICICI Breeze docs - see
// lambdas/order-engine/adapters/icici.py's module docstring for
// sources). MARKET is disabled in the UI for these symbols and a
// limit price is required - this mirrors the same rule enforced
// server-side in risk_guard.check_input_sanity, which is the real
// enforcement point; this UI constraint only avoids submitting a
// request that the server will reject anyway.
const INDIA_SYMBOLS = ["RELIANCE"];

export default function OrderTicket() {
  const { ticketState, updateTicket, closeTicket } = useOrderTicket();
  const { isTrader } = useAuth();
  const [killSwitchOn, setKillSwitchOn] = useState(false);
  const [lastPrice, setLastPrice] = useState(null);
  const [showConfirm, setShowConfirm] = useState(false);

  useEffect(() => {
    let cancelled = false;
    async function fetchKillSwitch() {
      try {
        if (!API_ENDPOINT) return;
        const resp = await fetch(`${API_ENDPOINT}/api/settings`);
        if (!resp.ok) return;
        const data = await resp.json();
        if (!cancelled) setKillSwitchOn(!!data.killSwitch);
      } catch {
        // Fail safe: leave killSwitchOn as-is (default false) rather than
        // forcibly disabling the whole ticket on a transient fetch error -
        // the server-side risk_guard.check_kill_switch is the real
        // enforcement point regardless of what this UI shows.
      }
    }
    fetchKillSwitch();
    const interval = setInterval(fetchKillSwitch, 10000);
    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function fetchLastPrice() {
      if (!ticketState.symbol || !API_ENDPOINT) return;
      try {
        const resp = await fetch(`${API_ENDPOINT}/api/quotes?symbol=${ticketState.symbol}&limit=1`);
        if (!resp.ok) return;
        const data = await resp.json();
        const last = data.candles?.[data.candles.length - 1];
        if (!cancelled && last) setLastPrice(Number(last.close));
      } catch {
        // leave lastPrice as-is
      }
    }
    fetchLastPrice();
  }, [ticketState.symbol]);

  // Force LIMIT + clear any stale MARKET selection when the symbol is
  // an India symbol - runs whenever the symbol changes.
  useEffect(() => {
    if (ticketState.symbol && INDIA_SYMBOLS.includes(ticketState.symbol) && ticketState.orderType === "MARKET") {
      updateTicket({ orderType: "LIMIT" });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ticketState.symbol]);

  const isIndiaSymbol = INDIA_SYMBOLS.includes(ticketState.symbol);

  if (!ticketState.open) return null;

  const symbolAllowed = SYMBOLS.includes(ticketState.symbol);
  const disabledReason = !isTrader
    ? "You do not have trading permission."
    : killSwitchOn
    ? "Kill switch is ON - all orders are halted."
    : !symbolAllowed
    ? "This symbol is not tradable."
    : null;

  const isDisabled = !!disabledReason;
  const estimatedCost =
    lastPrice && ticketState.quantity ? (lastPrice * Number(ticketState.quantity)).toFixed(2) : null;

  function handleSubmit(e) {
    e.preventDefault();
    if (isDisabled) return;
    setShowConfirm(true);
  }

  return (
    <div className="bg-panel rounded-lg border border-border p-3">
      <div className="flex justify-between items-center mb-2">
        <h4 className="text-neutral text-xs uppercase tracking-wide">Order Ticket</h4>
        <button onClick={closeTicket} className="text-neutral hover:text-white text-xs">
          ✕
        </button>
      </div>

      {disabledReason && <div className="text-warning text-xs mb-2">{disabledReason}</div>}

      <form onSubmit={handleSubmit} className="flex flex-col gap-2">
        <div>
          <label className="text-neutral text-xs block mb-1">Symbol</label>
          {ticketState.prefillSource === "signal" ? (
            <div className="text-white font-semibold">{ticketState.symbol} (pre-filled from signal)</div>
          ) : (
            <select
              value={ticketState.symbol || SYMBOLS[0]}
              onChange={(e) => updateTicket({ symbol: e.target.value })}
              disabled={isDisabled}
              className="w-full bg-surface text-white text-sm rounded border border-border px-2 py-1"
            >
              {SYMBOLS.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          )}
        </div>

        <div className="flex gap-2">
          <button
            type="button"
            disabled={isDisabled}
            onClick={() => updateTicket({ side: "BUY" })}
            className={`flex-1 py-1 rounded text-sm font-semibold ${
              ticketState.side === "BUY" ? "bg-bull text-white" : "border border-border text-neutral"
            }`}
          >
            BUY
          </button>
          <button
            type="button"
            disabled={isDisabled}
            onClick={() => updateTicket({ side: "SELL" })}
            className={`flex-1 py-1 rounded text-sm font-semibold ${
              ticketState.side === "SELL" ? "bg-bear text-white" : "border border-border text-neutral"
            }`}
          >
            SELL
          </button>
        </div>

        <div>
          <label className="text-neutral text-xs block mb-1">Quantity</label>
          <input
            type="number"
            min="1"
            disabled={isDisabled}
            value={ticketState.quantity || ""}
            onChange={(e) => updateTicket({ quantity: e.target.value })}
            className="w-full bg-surface text-white text-sm rounded border border-border px-2 py-1"
          />
        </div>

        <div>
          <label className="text-neutral text-xs block mb-1">Order Type</label>
          <select
            value={ticketState.orderType}
            disabled={isDisabled}
            onChange={(e) => updateTicket({ orderType: e.target.value })}
            className="w-full bg-surface text-white text-sm rounded border border-border px-2 py-1"
          >
            <option value="MARKET" disabled={isIndiaSymbol}>
              MARKET{isIndiaSymbol ? " (not available for India symbols)" : ""}
            </option>
            <option value="LIMIT">LIMIT</option>
          </select>
          {isIndiaSymbol && (
            <div className="text-neutral text-xs mt-1">
              MARKET orders are not permitted for India symbols (broker/regulatory restriction) - a limit price is required.
            </div>
          )}
        </div>

        {ticketState.orderType === "LIMIT" && (
          <div>
            <label className="text-neutral text-xs block mb-1">Limit Price</label>
            <input
              type="number"
              step="0.01"
              disabled={isDisabled}
              value={ticketState.limitPrice || ""}
              onChange={(e) => updateTicket({ limitPrice: e.target.value })}
              className="w-full bg-surface text-white text-sm rounded border border-border px-2 py-1"
            />
          </div>
        )}

        <div className="text-xs text-neutral">
          Estimated cost: <span className="text-white">{estimatedCost ?? "—"}</span>
        </div>

        <button
          type="submit"
          disabled={isDisabled || !ticketState.side || !ticketState.quantity}
          className="bg-accent text-white rounded py-2 font-semibold disabled:opacity-40 disabled:cursor-not-allowed"
        >
          Review Order
        </button>
      </form>

      {showConfirm && (
        <OrderConfirmDialog
          order={{ ...ticketState, estimatedCost }}
          onCancel={() => setShowConfirm(false)}
          onConfirm={() => {
            setShowConfirm(false);
            closeTicket();
          }}
        />
      )}
    </div>
  );
}
