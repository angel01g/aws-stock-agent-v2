// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/components/CandlestickChart.jsx
// ---------------------------------------------------
// TradingView lightweight-charts v4. Fetches historical candles on
// mount/symbol-or-interval-change, then streams live updates from
// useWebSocket via series.update(). MA20/MA50/MA200 and Bollinger
// upper/lower are separate LineSeries, individually toggleable.
//
// Wrapped in an error boundary (constraint: this + useWebSocket are the
// most likely to fail on bad/malformed data) so a chart-library or data
// parsing crash doesn't take down the whole page.

import React, { useEffect, useRef, useState, useCallback } from "react";
import { createChart, CrosshairMode } from "lightweight-charts";
import { useWebSocket } from "../hooks/useWebSocket";
import { API_ENDPOINT, MAX_CANDLES_DISPLAY, MA_PERIODS , SYMBOL_INFO, CURRENCY_META, EXCHANGE_TZ } from "../config";

// ---------------------------------------------------------------------
// Error boundary (class component - required by React for boundaries)
// ---------------------------------------------------------------------
class ChartErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  componentDidCatch(error) {
    console.log("[CandlestickChart] render error caught by boundary:", error?.message);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex items-center justify-center h-80 bg-panel rounded-lg border border-border text-neutral text-sm">
          Chart failed to render. Try reselecting the symbol or reloading the page.
        </div>
      );
    }
    return this.props.children;
  }
}

function sma(values, period) {
  const out = [];
  for (let i = 0; i < values.length; i++) {
    if (i < period - 1) {
      out.push(null);
      continue;
    }
    const window = values.slice(i - period + 1, i + 1);
    out.push(window.reduce((a, b) => a + b, 0) / period);
  }
  return out;
}

function bollinger(values, period = 20, stdDevMultiplier = 2) {
  const upper = [];
  const lower = [];
  for (let i = 0; i < values.length; i++) {
    if (i < period - 1) {
      upper.push(null);
      lower.push(null);
      continue;
    }
    const window = values.slice(i - period + 1, i + 1);
    const mean = window.reduce((a, b) => a + b, 0) / period;
    const variance = window.reduce((a, b) => a + (b - mean) ** 2, 0) / period;
    const stdDev = Math.sqrt(variance);
    upper.push(mean + stdDevMultiplier * stdDev);
    lower.push(mean - stdDevMultiplier * stdDev);
  }
  return { upper, lower };
}

function CandlestickChartInner({ symbol, interval, signals = [] }) {
  const containerRef = useRef(null);
  const chartRef = useRef(null);
  useEffect(() => {
    if (!chartRef.current) return;
    const code = SYMBOL_INFO[symbol]?.currency || "USD";
    const signMap = { USD: "$", INR: "\u20B9", JPY: "\u00A5", GBP: "\u00A3", EUR: "\u20AC", AUD: "A$" };
    const s = signMap[code] || "$";
    chartRef.current.applyOptions({
      localization: { priceFormatter: (p) => `${s}${Number(p).toFixed(2)}` },
    });
  }, [symbol]);
  const candleSeriesRef = useRef(null);
  const maSeriesRefs = useRef({});
  const bollUpperRef = useRef(null);
  const bollLowerRef = useRef(null);

  const [candles, setCandles] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [overlays, setOverlays] = useState({ ma20: true, ma50: false, ma200: false, bollinger: false });

  const { latestQuote } = useWebSocket(symbol);

  // --- Initial chart setup ---
  useEffect(() => {
    if (!containerRef.current) return;

    const chart = createChart(containerRef.current, {
      localization: {
        priceFormatter: (p) => {
          const code = SYMBOL_INFO[symbol]?.currency || "USD";
          const s = CURRENCY_META[code]?.symbol || "$";
          const liveCode = SYMBOL_INFO[symbol]?.currency || "USD"; const liveSign = liveCode === "INR" ? "\u20B9" : (CURRENCY_META[liveCode]?.symbol || "$"); return `${liveSign}${Number(p).toFixed(2)}`;
        },
      },
      layout: { background: { color: "#0f1117" }, textColor: "#94a3b8" },
      grid: {
        vertLines: { color: "#2a2d3a" },
        horzLines: { color: "#2a2d3a" },
      },
      crosshair: { mode: CrosshairMode.Normal },
      timeScale: { timeVisible: true, secondsVisible: false },
      width: containerRef.current.clientWidth,
      height: 360,
    });
    chartRef.current = chart;

    candleSeriesRef.current = chart.addCandlestickSeries({
      upColor: "#22c55e",
      downColor: "#ef4444",
      borderVisible: false,
      wickUpColor: "#22c55e",
      wickDownColor: "#ef4444",
    });

    maSeriesRefs.current[20] = chart.addLineSeries({ color: "#3b82f6", lineWidth: 1, title: "MA20" });
    maSeriesRefs.current[50] = chart.addLineSeries({ color: "#f59e0b", lineWidth: 1, title: "MA50" });
    maSeriesRefs.current[200] = chart.addLineSeries({ color: "#a855f7", lineWidth: 1, title: "MA200" });
    bollUpperRef.current = chart.addLineSeries({ color: "#94a3b8", lineWidth: 1, lineStyle: 2, title: "Boll Upper" });
    bollLowerRef.current = chart.addLineSeries({ color: "#94a3b8", lineWidth: 1, lineStyle: 2, title: "Boll Lower" });

    const handleResize = () => {
      if (containerRef.current && chartRef.current) {
        chartRef.current.applyOptions({ width: containerRef.current.clientWidth });
      }
    };
    window.addEventListener("resize", handleResize);

    return () => {
      window.removeEventListener("resize", handleResize);
      chart.remove();
    };
  }, []);

  // --- Fetch historical candles on symbol/interval change ---
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);

    async function fetchHistory() {
      try {
        if (!API_ENDPOINT) throw new Error("API endpoint not configured (VITE_API_ENDPOINT).");
        const url = `${API_ENDPOINT}/api/quotes?symbol=${encodeURIComponent(symbol)}&interval=${encodeURIComponent(
          interval
        )}&limit=${MAX_CANDLES_DISPLAY}`;
        const resp = await fetch(url);
        if (!resp.ok) throw new Error(`History request failed (${resp.status})`);
        const data = await resp.json();
        const rows = Array.isArray(data.candles) ? data.candles : [];
        if (!cancelled) setCandles(rows);
      } catch (e) {
        if (!cancelled) setError(e.message);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    fetchHistory();
    return () => {
      cancelled = true;
    };
  }, [symbol, interval]);

  // --- Push candles + overlays to the chart whenever candles change ---
  useEffect(() => {
    if (!candleSeriesRef.current || candles.length === 0) return;

    const formatted = candles.map((c) => ({
      time: (Math.floor(Number(c.timestamp) / 1000) + (EXCHANGE_TZ[SYMBOL_INFO[symbol]?.market]?.offsetSec ?? 19800)),
      open: Number(c.open),
      high: Number(c.high),
      low: Number(c.low),
      close: Number(c.close),
    }));
    candleSeriesRef.current.setData(formatted);

    const closes = formatted.map((c) => c.close);
    const times = formatted.map((c) => c.time);

    for (const period of MA_PERIODS) {
      const values = sma(closes, period);
      const lineData = times
        .map((t, i) => (values[i] != null ? { time: t, value: values[i] } : null))
        .filter(Boolean);
      maSeriesRefs.current[period]?.setData(lineData);
    }

    const { upper, lower } = bollinger(closes);
    const upperData = times.map((t, i) => (upper[i] != null ? { time: t, value: upper[i] } : null)).filter(Boolean);
    const lowerData = times.map((t, i) => (lower[i] != null ? { time: t, value: lower[i] } : null)).filter(Boolean);
    bollUpperRef.current?.setData(upperData);
    bollLowerRef.current?.setData(lowerData);
  }, [candles]);

  // --- Stream live quote updates into the last candle ---
  useEffect(() => {
    if (!latestQuote || !candleSeriesRef.current || (latestQuote.symbol && latestQuote.symbol !== symbol)) return;
    try {
      candleSeriesRef.current.update({
        time: (Math.floor(Number(latestQuote.timestamp) / 1000) + (EXCHANGE_TZ[SYMBOL_INFO[symbol]?.market]?.offsetSec ?? 19800)),
        open: Number(latestQuote.open),
        high: Number(latestQuote.high),
        low: Number(latestQuote.low),
        close: Number(latestQuote.close ?? latestQuote.price),
      });
    } catch (e) {
      console.log("[CandlestickChart] live update failed - malformed quote ignored");
    }
  }, [latestQuote]);

  // --- Toggle overlay visibility ---
  useEffect(() => {
    maSeriesRefs.current[20]?.applyOptions({ visible: overlays.ma20 });
    maSeriesRefs.current[50]?.applyOptions({ visible: overlays.ma50 });
    maSeriesRefs.current[200]?.applyOptions({ visible: overlays.ma200 });
    bollUpperRef.current?.applyOptions({ visible: overlays.bollinger });
    bollLowerRef.current?.applyOptions({ visible: overlays.bollinger });
  }, [overlays]);

  // --- BUY/SELL signal markers ---
  useEffect(() => {
    if (!candleSeriesRef.current) return;
    const markers = (signals || [])
      .filter((s) => s.symbol === symbol && s.timestamp)
      .map((s) => ({
        time: Math.floor(Number(s.timestamp) / 1000),
        position: s.side === "BUY" ? "belowBar" : "aboveBar",
        color: s.side === "BUY" ? "#22c55e" : "#ef4444",
        shape: s.side === "BUY" ? "arrowUp" : "arrowDown",
        text: s.side,
      }));
    try {
      candleSeriesRef.current.setMarkers(markers);
    } catch (e) {
      console.log("[CandlestickChart] failed to set signal markers");
    }
  }, [signals, symbol]);

  const toggleOverlay = useCallback((key) => {
    setOverlays((prev) => ({ ...prev, [key]: !prev[key] }));
  }, []);

  return (
    <div className="bg-panel rounded-lg border border-border p-3">
      <div className="flex items-center justify-between mb-2">
        <h3 className="text-white font-semibold">
          {symbol} <span className="text-neutral text-xs font-normal">({interval})</span>
        </h3>
        <div className="flex gap-3 text-xs text-neutral">
          <label className="flex items-center gap-1">
            <input type="checkbox" checked={overlays.ma20} onChange={() => toggleOverlay("ma20")} /> MA20
          </label>
          <label className="flex items-center gap-1">
            <input type="checkbox" checked={overlays.ma50} onChange={() => toggleOverlay("ma50")} /> MA50
          </label>
          <label className="flex items-center gap-1">
            <input type="checkbox" checked={overlays.ma200} onChange={() => toggleOverlay("ma200")} /> MA200
          </label>
          <label className="flex items-center gap-1">
            <input type="checkbox" checked={overlays.bollinger} onChange={() => toggleOverlay("bollinger")} /> Bollinger
          </label>
        </div>
      </div>

      {loading && (
        <div className="h-[360px] flex items-center justify-center text-neutral text-sm animate-pulse">
          Loading candlesâ€¦
        </div>
      )}
      {error && !loading && (
        <div className="h-[360px] flex items-center justify-center text-bear text-sm">Couldn't load history: {error}</div>
      )}
            {(() => {
        const mkt = SYMBOL_INFO[symbol]?.market || "NYSE";
        const isOpen = typeof window !== "undefined" && window.__isExchangeOpen ? window.__isExchangeOpen(mkt) : false;
        return (
          <div style={{
            padding: "6px 12px",
            marginBottom: "8px",
            borderRadius: "6px",
            fontSize: "12px",
            fontWeight: 700,
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            background: isOpen ? "rgba(16, 185, 129, 0.15)" : "rgba(239, 68, 68, 0.18)",
            border: isOpen ? "1px solid rgba(16, 185, 129, 0.45)" : "1px solid rgba(239, 68, 68, 0.5)",
            color: isOpen ? "#34d399" : "#f87171"
          }}>
            <span>{isOpen ? `? ${mkt} MARKET OPEN — LIVE STREAMING` : `¦ ${mkt} MARKET CLOSED — FROZEN AT LAST OFFICIAL CLOSE (NO FAKE TICKS)`}</span>
            <span style={{ display: "inline-flex", alignItems: "center", gap: "8px", fontSize: "11px" }}>{!isOpen && (<button type="button" onClick={() => setReplayOn((v) => !v)} style={{ background: replayOn ? "#ef4444" : "#2563eb", color: "#fff", border: "none", borderRadius: "4px", padding: "3px 8px", fontWeight: 700, cursor: "pointer" }}>{replayOn ? "¦ Stop Replay" : "? Replay Last Session"}</button>)}<span>{isOpen ? "Real-Time Active" : "Click any candle to inspect pattern"}</span></span>
          </div>
        );
      })()}
      <div ref={containerRef} className="w-full" style={{ display: loading || error ? "none" : "block" }} />
      {clickedPattern && (
        <div style={{ marginTop: "8px", padding: "8px 12px", borderRadius: "6px", background: "rgba(30, 41, 59, 0.9)", border: "1px solid #38bdf8", display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "8px", fontSize: "12px" }}>
          <div>
            <strong style={{ color: "#38bdf8" }}>INSPECTED CANDLE PATTERN:</strong>{" "}
            <strong style={{ color: "#fff" }}>{clickedPattern.pattern}</strong>{" "}
            <span style={{ padding: "2px 6px", borderRadius: "4px", fontWeight: 700, fontSize: "11px", background: clickedPattern.isBull ? "rgba(16,185,129,0.2)" : "rgba(239,68,68,0.2)", color: clickedPattern.isBull ? "#34d399" : "#f87171" }}>{clickedPattern.action}</span>
          </div>
          <div style={{ fontFamily: "monospace", color: "#cbd5e1" }}>
            O: {clickedPattern.open} | H: {clickedPattern.high} | L: {clickedPattern.low} | C: {clickedPattern.close}
          </div>
        </div>
      )}
    </div>
  );
}

function getMarketSessionStatus(market) {
  const now = new Date();
  const utcDay = now.getUTCDay();
  const utcMins = now.getUTCHours() * 60 + now.getUTCMinutes();
  if (utcDay === 0 || utcDay === 6) return { open: false, text: "MARKET CLOSED (Weekend Replay)" };
  const windows = {
    NSE: [225, 600],
    BSE: [225, 600],
    TSE: [0, 360],
    ASX: [0, 360],
    LSE: [480, 990],
    EURONEXT: [480, 990],
    NYSE: [870, 1260],
    NASDAQ: [870, 1260],
    COMMODITY: [0, 1440]
  };
  const w = windows[market] || [870, 1260];
  const isOpen = utcMins >= w[0] && utcMins <= w[1];
  return isOpen
    ? { open: true, text: "MARKET OPEN • LIVE" }
    : { open: false, text: "MARKET CLOSED (After-Hours Replay)" };
}
export default function CandlestickChart(props) {
  const [replayOn, setReplayOn] = useState(false);
  useEffect(() => {
    if (typeof window !== "undefined") window.__replaySession = replayOn;
  }, [replayOn]);
  const [replayOn, setReplayOn] = useState(false);
  const [clickedPattern, setClickedPattern] = useState(null);
  useEffect(() => {
    if (typeof window !== "undefined") window.__replaySession = replayOn;
  }, [replayOn]);
  return (
    <ChartErrorBoundary>
      <CandlestickChartInner {...props} />
    </ChartErrorBoundary>
  );
}








