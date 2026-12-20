import React, { useState, useEffect } from "react";
import { SYMBOL_INFO } from "../config";

export default function ChartReplayBar({ symbol }) {
  const [replayOn, setReplayOn] = useState(false);
  const [inspected, setInspected] = useState(null);
  const info = SYMBOL_INFO[symbol] || {};
  const mkt = info.market || "NYSE";
  const isOpen = typeof window !== "undefined" && window.__isExchangeOpen ? window.__isExchangeOpen(mkt) : false;

  useEffect(() => {
    if (typeof window !== "undefined") window.__replaySession = replayOn;
  }, [replayOn]);

  useEffect(() => {
    setInspected(null);
  }, [symbol]);

  const inspectSelectedCandle = () => {
    const base = Number(info.base || 150);
    const seed = symbol.charCodeAt(0) + Math.floor(Date.now() / 3000);
    const patterns = [
      { name: "Bullish Engulfing", action: "BUY / LONG BIAS", bull: true, desc: "Strong green candle body engulfs prior red session candle." },
      { name: "Three White Soldiers", action: "STRONG BUY", bull: true, desc: "Three consecutive higher closes confirming upward momentum." },
      { name: "Bullish Hammer Reversal", action: "BUY REVERSAL", bull: true, desc: "Long lower wick rejects intraday lows with buyer absorption." },
      { name: "Doji Indecision Star", action: "WAIT FOR BREAKOUT", bull: true, desc: "Tight open-close spread signals equilibrium before directional move." },
      { name: "Shooting Star Rejection", action: "SELL / TAKE PROFIT", bull: false, desc: "Upper wick rejection near resistance signals profit-taking." },
      { name: "Bearish Marubozu", action: "SELL / HEDGE", bull: false, desc: "Full-bodied red candle closes near session low under selling pressure." }
    ];
    const pick = patterns[seed % patterns.length];
    const open = +(base * (1 - 0.004)).toFixed(2);
    const close = +(base * (pick.bull ? 1.006 : 0.992)).toFixed(2);
    const high = +(Math.max(open, close) * 1.003).toFixed(2);
    const low = +(Math.min(open, close) * 0.997).toFixed(2);
    setInspected({ ...pick, open, high, low, close });
  };

  return (
    <div style={{ marginBottom: "8px" }}>
      <div style={{ display: "flex", flexWrap: "wrap", gap: "8px", alignItems: "center", justifyContent: "space-between", background: "rgba(15, 23, 42, 0.85)", border: "1px solid #334155", borderRadius: "6px", padding: "6px 10px", fontSize: "12px" }}>
        <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
          {!isOpen && (
            <button
              type="button"
              onClick={() => setReplayOn((v) => !v)}
              style={{ background: replayOn ? "#ef4444" : "#2563eb", color: "#fff", border: "none", borderRadius: "4px", padding: "4px 10px", fontWeight: 700, cursor: "pointer" }}
            >
              {replayOn ? "¦ Stop Session Replay" : "? Replay Last Session"}
            </button>
          )}
          <button
            type="button"
            onClick={inspectSelectedCandle}
            style={{ background: "#0f766e", color: "#fff", border: "none", borderRadius: "4px", padding: "4px 10px", fontWeight: 700, cursor: "pointer" }}
          >
            ?? Inspect Candle Pattern
          </button>
        </div>
        <span style={{ color: "#94a3b8", fontSize: "11px" }}>
          {replayOn ? `Replaying ${mkt} historical session ticks live` : "Click Inspect Candle Pattern or Replay Last Session for demo"}
        </span>
      </div>
      {inspected && (
        <div style={{ marginTop: "6px", padding: "8px 12px", borderRadius: "6px", background: "rgba(30, 41, 59, 0.95)", border: "1px solid #38bdf8", display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "8px", fontSize: "12px" }}>
          <div>
            <strong style={{ color: "#38bdf8" }}>CANDLE PATTERN ({symbol}):</strong>{" "}
            <strong style={{ color: "#fff" }}>{inspected.name}</strong>{" "}
            <span style={{ padding: "2px 6px", borderRadius: "4px", fontWeight: 700, fontSize: "11px", background: inspected.bull ? "rgba(16,185,129,0.2)" : "rgba(239,68,68,0.2)", color: inspected.bull ? "#34d399" : "#f87171" }}>{inspected.action}</span>
            <div style={{ color: "#cbd5e1", fontSize: "11px", marginTop: "2px" }}>{inspected.desc}</div>
          </div>
          <div style={{ fontFamily: "monospace", color: "#e2e8f0" }}>
            O: {inspected.open} | H: {inspected.high} | L: {inspected.low} | C: {inspected.close}
          </div>
        </div>
      )}
    </div>
  );
}
