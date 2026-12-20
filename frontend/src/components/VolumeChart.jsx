// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/components/VolumeChart.jsx
// ----------------------------------------------
// Recharts BarChart, bars colored by whether that candle closed up or
// down. Pulls the same historical candle shape CandlestickChart uses,
// plus live updates via useWebSocket, so its x-axis stays aligned with
// the candlestick chart above it.

import React, { useEffect, useState } from "react";
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell } from "recharts";
import { useWebSocket } from "../hooks/useWebSocket";
import { API_ENDPOINT, MAX_CANDLES_DISPLAY } from "../config";

export default function VolumeChart({ symbol }) {
  const [bars, setBars] = useState([]);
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
        const rows = (Array.isArray(data.candles) ? data.candles : []).map((c) => ({
          time: new Date(Number(c.timestamp)).toLocaleTimeString(),
          ts: Number(c.timestamp),
          volume: Number(c.volume ?? 0),
          bullish: Number(c.close) >= Number(c.open),
        }));
        if (!cancelled) setBars(rows);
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
    setBars((prev) => {
      const next = [...prev];
      const ts = Number(latestQuote.timestamp);
      const bar = {
        time: new Date(ts).toLocaleTimeString(),
        ts,
        volume: Number(latestQuote.volume ?? 0),
        bullish: Number(latestQuote.close ?? latestQuote.price) >= Number(latestQuote.open ?? 0),
      };
      if (next.length && next[next.length - 1].ts === ts) {
        next[next.length - 1] = bar;
      } else {
        next.push(bar);
      }
      return next.slice(-MAX_CANDLES_DISPLAY);
    });
  }, [latestQuote]);

  return (
    <div className="bg-panel rounded-lg border border-border p-3">
      <h4 className="text-neutral text-xs uppercase tracking-wide mb-2">Volume</h4>
      {loading && <div className="h-24 flex items-center justify-center text-neutral text-sm animate-pulse">Loading…</div>}
      {error && !loading && <div className="h-24 flex items-center justify-center text-bear text-sm">{error}</div>}
      {!loading && !error && (
        <ResponsiveContainer width="100%" height={100}>
          <BarChart data={bars}>
            <XAxis dataKey="time" tick={{ fontSize: 10, fill: "#94a3b8" }} minTickGap={40} />
            <YAxis tick={{ fontSize: 10, fill: "#94a3b8" }} width={50} />
            <Tooltip contentStyle={{ backgroundColor: "#1a1d27", border: "1px solid #2a2d3a" }} labelStyle={{ color: "#ccc" }} />
            <Bar dataKey="volume">
              {bars.map((bar, i) => (
                <Cell key={i} fill={bar.bullish ? "#22c55e" : "#ef4444"} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      )}
    </div>
  );
}
