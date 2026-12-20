// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/components/RSIChart.jsx
// --------------------------------------------
// Recharts LineChart showing RSI(14) computed client-side from recent
// closes (same formula as the backend pattern-scanner, kept in sync -
// see RSI_PERIOD/RSI_OVERSOLD/RSI_OVERBOUGHT in config.js).

import React, { useEffect, useState } from "react";
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, ReferenceLine } from "recharts";
import { useWebSocket } from "../hooks/useWebSocket";
import { API_ENDPOINT, MAX_CANDLES_DISPLAY, RSI_PERIOD, RSI_OVERSOLD, RSI_OVERBOUGHT } from "../config";

function computeRsiSeries(closes, period) {
  const out = new Array(closes.length).fill(null);
  if (closes.length < period + 1) return out;

  for (let end = period; end < closes.length; end++) {
    let gainSum = 0;
    let lossSum = 0;
    for (let i = end - period + 1; i <= end; i++) {
      const delta = closes[i] - closes[i - 1];
      if (delta > 0) gainSum += delta;
      else lossSum += -delta;
    }
    const avgGain = gainSum / period;
    const avgLoss = lossSum / period;
    if (avgLoss === 0) {
      out[end] = 100;
    } else {
      const rs = avgGain / avgLoss;
      out[end] = 100 - 100 / (1 + rs);
    }
  }
  return out;
}

export default function RSIChart({ symbol }) {
  const [points, setPoints] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const { latestQuote } = useWebSocket(symbol);
  const [closes, setCloses] = useState([]);
  const [times, setTimes] = useState([]);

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

  useEffect(() => {
    const rsiValues = computeRsiSeries(closes, RSI_PERIOD);
    setPoints(times.map((t, i) => ({ time: t, rsi: rsiValues[i] })).filter((p) => p.rsi != null));
  }, [closes, times]);

  const latestRsi = points.length ? points[points.length - 1].rsi : null;
  const lineColor = latestRsi == null ? "#94a3b8" : latestRsi < RSI_OVERSOLD ? "#22c55e" : latestRsi > RSI_OVERBOUGHT ? "#ef4444" : "#94a3b8";

  return (
    <div className="bg-panel rounded-lg border border-border p-3">
      <h4 className="text-neutral text-xs uppercase tracking-wide mb-2">RSI ({RSI_PERIOD})</h4>
      {loading && <div className="h-28 flex items-center justify-center text-neutral text-sm animate-pulse">Loading…</div>}
      {error && !loading && <div className="h-28 flex items-center justify-center text-bear text-sm">{error}</div>}
      {!loading && !error && (
        <ResponsiveContainer width="100%" height={120}>
          <LineChart data={points}>
            <XAxis dataKey="time" tick={{ fontSize: 10, fill: "#94a3b8" }} minTickGap={40} />
            <YAxis domain={[0, 100]} tick={{ fontSize: 10, fill: "#94a3b8" }} width={30} />
            <Tooltip contentStyle={{ backgroundColor: "#1a1d27", border: "1px solid #2a2d3a" }} labelStyle={{ color: "#ccc" }} />
            <ReferenceLine y={RSI_OVERSOLD} stroke="#22c55e" strokeDasharray="3 3" />
            <ReferenceLine y={RSI_OVERBOUGHT} stroke="#ef4444" strokeDasharray="3 3" />
            <Line type="monotone" dataKey="rsi" stroke={lineColor} dot={false} isAnimationActive={false} strokeWidth={2} />
          </LineChart>
        </ResponsiveContainer>
      )}
    </div>
  );
}
