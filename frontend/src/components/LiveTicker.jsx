// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/components/LiveTicker.jsx
// -------------------------------------------
// Horizontal ticker strip below ModeBanner. Subscribes independently to
// each of the 6 symbols via useWebSocket (one connection per symbol -
// acceptable at this scale; revisit with a single multiplexed
// connection if the symbol list grows much larger).

import React from "react";
import { useWebSocket } from "../hooks/useWebSocket";
import { SYMBOLS } from "../config";

function TickerItem({ symbol }) {
  const { latestQuote, isConnected } = useWebSocket(symbol);

  if (!isConnected || !latestQuote) {
    return (
      <div className="flex items-center gap-2 px-4 py-2 border-r border-border animate-pulse">
        <span className="text-neutral font-medium">{symbol}</span>
        <span className="h-4 w-16 bg-panel rounded" />
      </div>
    );
  }

  const pct = Number(latestQuote.percent_change ?? 0);
  const isUp = pct >= 0;

  return (
    <div className="flex items-center gap-2 px-4 py-2 border-r border-border whitespace-nowrap">
      <span className="text-neutral font-medium">{symbol}</span>
      <span className="text-white font-semibold">{Number(latestQuote.close ?? latestQuote.price ?? 0).toFixed(2)}</span>
      <span className={isUp ? "text-bull" : "text-bear"}>
        {isUp ? "▲" : "▼"} {pct.toFixed(2)}%
      </span>
    </div>
  );
}

export default function LiveTicker() {
  return (
    <div
      className="fixed left-0 right-0 bg-panel border-b border-border overflow-x-auto flex"
      style={{ top: "32px", zIndex: 40 }}
    >
      {SYMBOLS.map((symbol) => (
        <TickerItem key={symbol} symbol={symbol} />
      ))}
    </div>
  );
}
