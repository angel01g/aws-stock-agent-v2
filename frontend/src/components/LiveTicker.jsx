import React, { useState, useEffect } from "react";
import { SYMBOLS, SYMBOL_INFO, CURRENCY_META , SYMBOL_INFO, CURRENCY_META } from "../config";

export default function LiveTicker({ activeSymbol, onSelectSymbol }) {
  const [ticks, setTicks] = useState(() => {
    const init = {};
    for (const sym of SYMBOLS) {
      const base = SYMBOL_INFO[sym]?.base || 150;
      const pct = +((Math.sin(sym.charCodeAt(0) * 1.7) * 1.8)).toFixed(2);
      init[sym] = { price: +(base * (1 + pct / 100)).toFixed(2), pct };
    }
    return init;
  });

  useEffect(() => {
    const h = (e) => {
      const d = e.detail;
      if (!d?.symbol) return;
      setTicks((prev) => ({
        ...prev,
        [d.symbol]: {
          price: Number(d.close ?? d.price ?? prev[d.symbol]?.price ?? 100),
          pct: Number(d.percent_change ?? d.change_pct ?? prev[d.symbol]?.pct ?? 0)
        }
      }));
    };
    window.addEventListener("stockAgent:simTick", h);
    return () => window.removeEventListener("stockAgent:simTick", h);
  }, []);

  return (
    <div className="bg-surface/90 border-b border-border px-3 py-1.5 flex items-center gap-4 overflow-x-auto text-xs">
      {SYMBOLS.map((sym) => {
        const info = SYMBOL_INFO[sym] || {};
        const sign = CURRENCY_META[info.currency]?.symbol || "$";
        const row = ticks[sym] || { price: info.base || 100, pct: 0 };
        const isPos = row.pct >= 0;
        const isSel = activeSymbol === sym;
        return (
          <button
            key={sym}
            type="button"
            onClick={() => onSelectSymbol && onSelectSymbol(sym)}
            className={`shrink-0 flex items-center gap-1.5 px-2 py-0.5 rounded transition ${
              isSel ? "bg-accent/25 text-white font-bold" : "hover:bg-panel text-white/90"
            }`}
          >
            <span className="font-bold">{sym}</span>
            <span className="font-mono text-slate-300">{sign}{Number(row.price).toFixed(2)}</span>
            <span className={`font-semibold text-[11px] ${isPos ? "text-[#34d399]" : "text-[#f87171]"}`}>
              {isPos ? `+${row.pct.toFixed(2)}%` : `${row.pct.toFixed(2)}%`}
            </span>
          </button>
        );
      })}
    </div>
  );
}

