// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/components/MACDChart.jsx
// -------------------------------------------
// Recharts ComposedChart: MACD line + signal line (LineChart) plus
// histogram (BarChart), computed client-side from closes (12/26/9,
// matching config.js and the backend pattern-scanner's periods).

import React, { useEffect, useState } from "react";
import { ComposedChart, Line, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, ReferenceLine, Cell } from "recharts";
import { useWebSocket } from "../hooks/useWebSocket";
import { API_ENDPOINT, MAX_CANDLES_DISPLAY, MACD_FAST_PERIOD, MACD_SLOW_PERIOD, MACD_SIGNAL_PERIOD } from "../config";

function emaSeries(values, period) {
  if (!values.length) return [];
  const k = 2 / (period + 1);
  const out = [values[0]];
  for (let i = 1; i < values.length; i++) {
    out.push(values[i] * k + out[i - 1] * (1 - k));
  }
  return out;
}

function computeMacdSeries(closes) {
  if (closes.length < MACD_SLOW_PERIOD + MACD_SIGNAL_PERIOD) {
    return { macdLine: [], signalLine: [], histogram: [] };
  }
  const emaFast = emaSeries(closes, MACD_FAST_PERIOD);
  const emaSlow = emaSeries(closes, MACD_SLOW_PERIOD);
  const macdLine = emaFast.map((v, i) => v - emaSlow[i]);
  const signalLine = emaSeries(macdLine, MACD_SIGNAL_PERIOD);
  const histogram = macdLine.map((v, i) => v - signalLine[i]);
  return { macdLine, signalLine, histogram };
}

export default function MACDChart({ symbol }) {
  const [closes, setCloses] = useState([]);
  const [times, setTimes] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const { latestQuote } = useWebSocket(symbol);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);

    async function fetchHistory() {
      try {
        if (!API_ENDPOINT) throw new Error("API endpoint not configured.");
        const url = `${API_ENDPOINT}/api/quotes?symbol=${encodeURIComponent(symbol)}&limit=${MAX_CANDLES_DISPLAY}`;
        const resp = await fetch(url);
        if (!resp.ok) throw new Error(`Request failed (${resp.status})`);
        const data = await resp.json();
        const rows = Array.isArray(data.candles) ? data.candles : [];
        if (!cancelled) {
          setCloses(rows.map((c) => Number(c.close)));
          setTimes(rows.map((c) => new Date(Number(c.timestamp)).toLocaleTimeString()));
        }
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
  }, [symbol]);

  useEffect(() => {
    if (!latestQuote) return;
    const price = Number(latestQuote.close ?? latestQuote.price);
    setCloses((prev) => [...prev, price].slice(-MAX_CANDLES_DISPLAY));
    setTimes((prev) => [...prev, new Date(Number(latestQuote.timestamp)).toLocaleTimeString()].slice(-MAX_CANDLES_DISPLAY));
  }, [latestQuote]);

  const { macdLine, signalLine, histogram } = computeMacdSeries(closes);
  const points = times
    .map((t, i) => ({
      time: t,
      macd: macdLine[i] ?? null,
      signal: signalLine[i] ?? null,
      histogram: histogram[i] ?? null,
    }))
    .filter((p) => p.macd != null);

  return (
    <div className="bg-panel rounded-lg border border-border p-3">
      <h4 className="text-neutral text-xs uppercase tracking-wide mb-2">
        MACD ({MACD_FAST_PERIOD}, {MACD_SLOW_PERIOD}, {MACD_SIGNAL_PERIOD})
      </h4>
      {loading && <div className="h-28 flex items-center justify-center text-neutral text-sm animate-pulse">Loading…</div>}
      {error && !loading && <div className="h-28 flex items-center justify-center text-bear text-sm">{error}</div>}
      {!loading && !error && (
        <ResponsiveContainer width="100%" height={130}>
          <ComposedChart data={points}>
            <XAxis dataKey="time" tick={{ fontSize: 10, fill: "#94a3b8" }} minTickGap={40} />
            <YAxis tick={{ fontSize: 10, fill: "#94a3b8" }} width={50} />
            <Tooltip contentStyle={{ backgroundColor: "#1a1d27", border: "1px solid #2a2d3a" }} labelStyle={{ color: "#ccc" }} />
            <ReferenceLine y={0} stroke="#2a2d3a" />
            <Bar dataKey="histogram">
              {points.map((p, i) => (
                <Cell key={i} fill={p.histogram >= 0 ? "#22c55e" : "#ef4444"} />
              ))}
            </Bar>
            <Line type="monotone" dataKey="macd" stroke="#3b82f6" dot={false} isAnimationActive={false} strokeWidth={2} />
            <Line type="monotone" dataKey="signal" stroke="#f59e0b" dot={false} isAnimationActive={false} strokeWidth={2} />
          </ComposedChart>
        </ResponsiveContainer>
      )}
    </div>
  );
}
