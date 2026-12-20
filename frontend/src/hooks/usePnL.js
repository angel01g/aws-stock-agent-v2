// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/hooks/usePnL.js
// --------------------------------
// Pure client-side P&L calculator for a single paper position. No
// backend call in Layer 3 - day high/low are tracked locally from
// whatever quotes have streamed in via useWebSocket since this hook
// mounted (not a true daily high/low until a backend endpoint for that
// exists - flagged below).

import { useState, useEffect, useRef } from "react";

export function usePnL({ symbol, entryPrice, quantity, currentPrice }) {
  const [dayHigh, setDayHigh] = useState(null);
  const [dayLow, setDayLow] = useState(null);
  const lastSymbolRef = useRef(symbol);

  useEffect(() => {
    // Reset tracked high/low when the symbol changes - these are
    // session-local extremes, not real backend-sourced day high/low.
    if (lastSymbolRef.current !== symbol) {
      setDayHigh(null);
      setDayLow(null);
      lastSymbolRef.current = symbol;
    }
  }, [symbol]);

  useEffect(() => {
    if (currentPrice == null || Number.isNaN(currentPrice)) return;
    setDayHigh((prev) => (prev == null ? currentPrice : Math.max(prev, currentPrice)));
    setDayLow((prev) => (prev == null ? currentPrice : Math.min(prev, currentPrice)));
  }, [currentPrice]);

  const hasValidInputs =
    entryPrice != null && !Number.isNaN(entryPrice) && quantity != null && !Number.isNaN(quantity) && currentPrice != null && !Number.isNaN(currentPrice);

  const unrealizedPnL = hasValidInputs ? (currentPrice - entryPrice) * quantity : null;
  const unrealizedPct = hasValidInputs && entryPrice !== 0 ? ((currentPrice - entryPrice) / entryPrice) * 100 : null;
  const isProfit = unrealizedPnL != null ? unrealizedPnL >= 0 : null;

  return { unrealizedPnL, unrealizedPct, dayHigh, dayLow, isProfit };
}

// NOTE: dayHigh/dayLow here are "high/low observed since this component
// mounted this session" - NOT a true backend-sourced trading-day
// high/low (that would need a dedicated endpoint, e.g. GET
// /api/quotes/{symbol}/daystats, which doesn't exist yet in Layer 3).
// Revisit if accurate day-range figures matter before Layer 4/5.
