// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/components/SignalBadge.jsx
// ----------------------------------------------
// LAYER 5 UPDATE: onClick now calls OrderTicketContext.openTicket(signal)
// instead of the Layer 3 no-op. Everything else unchanged.

import React, { useState } from "react";
import { useOrderTicket } from "../context/OrderTicketContext";

export default function SignalBadge({ signal }) {
  const [showTooltip, setShowTooltip] = useState(false);
  const { openTicket } = useOrderTicket();
  if (!signal) return null;

  const { side, rule_name: ruleName, ai_reasoning: aiReasoning, confidence, timestamp } = signal;
  const isBuy = side === "BUY";

  function handleClick() {
    openTicket(signal);
  }

  return (
    <div className="relative inline-block" onMouseEnter={() => setShowTooltip(true)} onMouseLeave={() => setShowTooltip(false)}>
      <button
        onClick={handleClick}
        className={`flex items-center gap-1 px-2 py-1 rounded-full text-xs font-semibold text-white ${
          isBuy ? "bg-bull" : "bg-bear"
        }`}
      >
        {isBuy ? "🟢" : "🔴"} {side} {confidence != null ? `${Math.round(confidence * 100)}%` : ""}
      </button>

      {showTooltip && aiReasoning && (
        <div className="absolute z-50 top-full mt-1 w-64 p-2 text-xs bg-panel border border-border rounded shadow-lg text-neutral">
          <div className="text-white font-medium mb-1">{ruleName}</div>
          <div>{aiReasoning}</div>
          {timestamp && <div className="text-neutral/70 mt-1">{new Date(Number(timestamp)).toLocaleString()}</div>}
        </div>
      )}
    </div>
  );
}
