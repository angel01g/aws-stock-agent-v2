import React, { useState, useEffect } from "react";
import { SYMBOLS, SYMBOL_INFO, CURRENCY_META } from "../config";

export default function HeatmapStrip({ activeSymbol, onSelectSymbol }) {
  const [ticks, setTicks] = useState(() => {
    const init = {};
    for (const sym of SYMBOLS) {
      const base = SYMBOL_INFO[sym]?.base || 150;
      const pct = +((Math.sin(sym.charCodeAt(0) * 1.7) * 2.4)).toFixed(2);
      init[sym] = {
        price: +(base * (1 + pct / 100)).toFixed(2),
        pct
      };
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
    <div className="flex gap-2 overflow-x-auto pb-1.5">
      {SYMBOLS.map((sym) => {
        const info = SYMBOL_INFO[sym] || {};
        const sign = CURRENCY_META[info.currency]?.symbol || "$";
        const row = ticks[sym] || { price: info.base || 100, pct: 0 };
        const isPos = row.pct >= 0;
        const isSelected = activeSymbol === sym;
        return (
          <button
            key={sym}
            type="button"
            onClick={() => onSelectSymbol && onSelectSymbol(sym)}
            className={`shrink-0 min-w-[130px] flex flex-col items-start px-3 py-2 rounded-lg border text-left transition ${
              isSelected
                ? "bg-accent/20 border-accent ring-1 ring-accent"
                : isPos
                ? "bg-bull/10 border-bull/30 hover:border-bull"
                : "bg-bear/10 border-bear/30 hover:border-bear"
            }`}
          >
            <div className="flex items-center justify-between w-full gap-1">
              <span className="text-xs font-bold text-white">{sym}</span>
              <span className="text-[9px] text-neutral">{info.market}</span>
            </div>
            <div className="text-xs font-mono text-white/90 mt-0.5">
              {sign}{Number(row.price).toFixed(2)}
            </div>
            <div className={`text-[11px] font-bold mt-0.5 ${isPos ? "text-bull" : "text-bear"}`}>
              {isPos ? "? +" : "? "}{row.pct.toFixed(2)}%
            </div>
          </button>
        );
      })}
    </div>
  );
}
