import React, { useState, useEffect } from "react";
import { SYMBOLS, SYMBOL_INFO, CURRENCY_META } from "../config";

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
    <div style={{ background: "#0f172a", borderBottom: "1px solid #1e293b", padding: "6px 12px", display: "flex", gap: "16px", overflowX: "auto", alignItems: "center", minHeight: "34px" }}>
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
            style={{
              flexShrink: 0,
              display: "inline-flex",
              alignItems: "center",
              gap: "6px",
              padding: "2px 8px",
              borderRadius: "4px",
              background: isSel ? "#1e3a8a" : "transparent",
              color: "#ffffff",
              fontSize: "12px",
              cursor: "pointer",
              border: "none"
            }}
          >
            <strong style={{ color: "#ffffff" }}>{sym}</strong>
            <span style={{ color: "#cbd5e1", fontFamily: "monospace" }}>{sign}{Number(row.price).toFixed(2)}</span>
            <span style={{ color: isPos ? "#34d399" : "#f87171", fontWeight: 700, fontSize: "11px" }}>
              {isPos ? `+${row.pct.toFixed(2)}%` : `${row.pct.toFixed(2)}%`}
            </span>
          </button>
        );
      })}
    </div>
  );
}
