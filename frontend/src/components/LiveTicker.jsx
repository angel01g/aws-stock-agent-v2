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

  const items = [...SYMBOLS, ...SYMBOLS];

  return (
    <div
      style={{
        position: "fixed",
        top: "32px",
        left: 0,
        right: 0,
        height: "40px",
        zIndex: 40,
        background: "#0b1220",
        borderBottom: "1px solid #1e293b",
        overflow: "hidden",
        display: "flex",
        alignItems: "center"
      }}
    >
      <style>{`
        @keyframes saTickerMarquee {
          0% { transform: translateX(0%); }
          100% { transform: translateX(-50%); }
        }
        .sa-ticker-track {
          display: flex;
          align-items: center;
          gap: 24px;
          width: max-content;
          animation: saTickerMarquee 120s linear infinite;
        }
        .sa-ticker-track:hover {
          animation-play-state: paused;
        }
      `}</style>
      <div className="sa-ticker-track" style={{ paddingLeft: "16px" }}>
        {items.map((sym, idx) => {
          const info = SYMBOL_INFO[sym] || {};
          const sign = CURRENCY_META[info.currency]?.symbol || "$";
          const row = ticks[sym] || { price: info.base || 100, pct: 0 };
          const isPos = row.pct >= 0;
          return (
            <button
              key={`${sym}-${idx}`}
              type="button"
              onClick={() => {
                if (onSelectSymbol) onSelectSymbol(sym);
                window.dispatchEvent(new CustomEvent("stockAgent:selectSymbol", { detail: sym }));
              }}
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: "6px",
                background: "transparent",
                border: "none",
                cursor: "pointer",
                fontSize: "12px",
                whiteSpace: "nowrap"
              }}
            >
              <strong style={{ color: "#ffffff" }}>{sym}</strong>
              <span style={{ color: "#cbd5e1", fontFamily: "monospace" }}>
                {sign}{Number(row.price).toFixed(2)}
              </span>
              <span style={{ color: isPos ? "#34d399" : "#f87171", fontWeight: 700, fontSize: "11px" }}>
                {isPos ? `+${row.pct.toFixed(2)}%` : `${row.pct.toFixed(2)}%`}
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
