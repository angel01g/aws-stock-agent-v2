// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/components/PnLPanel.jsx
// --------------------------------------------
// Paper positions only, stored in localStorage - no backend call in
// Layer 3 (per spec). "Add Position" is a local form; nothing here
// writes to any backend table (Orders table is Layer 5+ only, and
// this component never touches it).

import React, { useState, useEffect } from "react";
import { usePnL } from "../hooks/usePnL";
import { useWebSocket } from "../hooks/useWebSocket";
import { SYMBOLS, STORAGE_KEY_PAPER_POSITIONS } from "../config";

function loadPositions() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY_PAPER_POSITIONS);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

function savePositions(positions) {
  localStorage.setItem(STORAGE_KEY_PAPER_POSITIONS, JSON.stringify(positions));
}

function PositionRow({ position, onRemove }) {
  const { latestQuote } = useWebSocket(position.symbol);
  const currentPrice = latestQuote ? Number(latestQuote.close ?? latestQuote.price) : null;
  const { unrealizedPnL, unrealizedPct, dayHigh, dayLow, isProfit } = usePnL({
    symbol: position.symbol,
    entryPrice: position.entryPrice,
    quantity: position.quantity,
    currentPrice,
  });

  return (
    <div className="border border-border rounded-lg p-3 mb-2">
      <div className="flex justify-between items-start">
        <div>
          <span className="text-white font-semibold">{position.symbol}</span>
          <span className="text-neutral text-xs ml-2">
            {position.quantity} @ {position.entryPrice}
          </span>
        </div>
        <button onClick={() => onRemove(position.id)} className="text-neutral hover:text-bear text-xs">
          ✕
        </button>
      </div>

      {currentPrice == null ? (
        <div className="animate-pulse h-6 w-24 bg-surface/40 rounded mt-2" />
      ) : (
        <div className="mt-2">
          <div className={`text-xl font-bold ${isProfit ? "text-bull" : "text-bear"}`}>
            {isProfit ? "+" : ""}
            {unrealizedPnL?.toFixed(2)}{" "}
            <span className="text-sm font-normal">
              ({isProfit ? "+" : ""}
              {unrealizedPct?.toFixed(2)}%)
            </span>
          </div>
          <div className="flex gap-4 text-xs text-neutral mt-1">
            <span>Day High: {dayHigh?.toFixed(2) ?? "—"}</span>
            <span>Day Low: {dayLow?.toFixed(2) ?? "—"}</span>
          </div>
        </div>
      )}
    </div>
  );
}

export default function PnLPanel() {
  const [positions, setPositions] = useState([]);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState({ symbol: SYMBOLS[0], quantity: "", entryPrice: "" });

  useEffect(() => {
    setPositions(loadPositions());
  }, []);

  function handleAdd(e) {
    e.preventDefault();
    const quantity = parseFloat(form.quantity);
    const entryPrice = parseFloat(form.entryPrice);
    if (!form.symbol || Number.isNaN(quantity) || Number.isNaN(entryPrice)) return;

    const newPosition = { id: crypto.randomUUID(), symbol: form.symbol, quantity, entryPrice };
    const next = [...positions, newPosition];
    setPositions(next);
    savePositions(next);
    setForm({ symbol: SYMBOLS[0], quantity: "", entryPrice: "" });
    setShowForm(false);
  }

  function handleRemove(id) {
    const next = positions.filter((p) => p.id !== id);
    setPositions(next);
    savePositions(next);
  }

  return (
    <div className="bg-panel rounded-lg border border-border p-3">
      <div className="flex justify-between items-center mb-2">
        <h4 className="text-neutral text-xs uppercase tracking-wide">P&amp;L (Paper Positions)</h4>
        <button onClick={() => setShowForm((v) => !v)} className="text-accent text-xs hover:underline">
          {showForm ? "Cancel" : "+ Add Position"}
        </button>
      </div>

      {showForm && (
        <form onSubmit={handleAdd} className="flex flex-col gap-2 mb-3 p-2 border border-border rounded-lg">
          <select
            value={form.symbol}
            onChange={(e) => setForm({ ...form, symbol: e.target.value })}
            className="bg-surface text-white text-sm rounded border border-border px-2 py-1"
          >
            {SYMBOLS.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
          <input
            type="number"
            placeholder="Quantity"
            value={form.quantity}
            onChange={(e) => setForm({ ...form, quantity: e.target.value })}
            className="bg-surface text-white text-sm rounded border border-border px-2 py-1"
          />
          <input
            type="number"
            placeholder="Entry price"
            step="0.01"
            value={form.entryPrice}
            onChange={(e) => setForm({ ...form, entryPrice: e.target.value })}
            className="bg-surface text-white text-sm rounded border border-border px-2 py-1"
          />
          <button type="submit" className="bg-accent text-white text-sm rounded py-1 hover:opacity-90">
            Add
          </button>
        </form>
      )}

      {positions.length === 0 ? (
        <div className="text-neutral text-sm text-center py-6">No paper positions yet.</div>
      ) : (
        positions.map((p) => <PositionRow key={p.id} position={p} onRemove={handleRemove} />)
      )}
    </div>
  );
}
