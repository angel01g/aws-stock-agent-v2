import React, { useState, useEffect } from "react";
import { SYMBOLS, SYMBOL_INFO, CURRENCY_META } from "../config";

export default function HeatmapStrip({ activeSymbol, onSelectSymbol }) {
  const [ticks, setTicks] = useState(() => {
    const init = {};
    for (const sym of SYMBOLS) {
      const base = SYMBOL_INFO[sym]?.base || 150;
      const pct = +((Math.sin(sym.charCodeAt(0) * 1.7) * 2.4)).toFixed(2);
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
            className={`shrink-0 min-w-[132px] flex flex-col items-start px-3 py-2 rounded-lg border text-left transition ${
              isSelected
                ? "bg-[#1e293b] border-[#38bdf8] ring-1 ring-[#38bdf8]"
                : isPos
                ? "bg-[#064e3b]/40 border-[#10b981]/50 hover:border-[#10b981]"
                : "bg-[#7f1d1d]/40 border-[#ef4444]/50 hover:border-[#ef4444]"
            }`}
          >
            <div className="flex items-center justify-between w-full gap-1">
              <span className="text-xs font-bold text-white">{sym}</span>
              <span className="text-[9px] text-slate-400">{info.market}</span>
            </div>
            <div className="text-xs font-mono text-white mt-0.5">
              {sign}{Number(row.price).toFixed(2)}
            </div>
            <div className={`text-[11px] font-bold mt-0.5 ${isPos ? "text-[#34d399]" : "text-[#f87171]"}`}>
              {isPos ? `+${row.pct.toFixed(2)}%` : `${row.pct.toFixed(2)}%`}
            </div>
          </button>
        );
      })}
    </div>
  );
}
