// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/components/EquityCurveChart.jsx
// ---------------------------------------------------
// Recharts AreaChart of simulated portfolio equity over a backtest run.

import React from "react";
import { AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer, ReferenceLine } from "recharts";

export default function EquityCurveChart({ equityCurve, startingCapital }) {
  if (!equityCurve || equityCurve.length === 0) {
    return <div className="text-neutral text-sm text-center py-6">No equity data for this run.</div>;
  }

  const points = equityCurve.map((p) => ({
    time: new Date(Number(p.timestamp)).toLocaleDateString(),
    equity: p.equity,
    pctFromStart: startingCapital ? ((p.equity - startingCapital) / startingCapital) * 100 : null,
  }));

  const finalEquity = points[points.length - 1].equity;
  const isProfit = finalEquity >= startingCapital;
  const color = isProfit ? "#22c55e" : "#ef4444";

  return (
    <div className="mb-3">
      <h4 className="text-neutral text-xs uppercase tracking-wide mb-2">Equity Curve</h4>
      <ResponsiveContainer width="100%" height={200}>
        <AreaChart data={points}>
          <defs>
            <linearGradient id="equityGradient" x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor={color} stopOpacity={0.4} />
              <stop offset="95%" stopColor={color} stopOpacity={0} />
            </linearGradient>
          </defs>
          <XAxis dataKey="time" tick={{ fontSize: 10, fill: "#94a3b8" }} minTickGap={40} />
          <YAxis domain={["auto", "auto"]} tick={{ fontSize: 10, fill: "#94a3b8" }} width={70} />
          <Tooltip
            contentStyle={{ backgroundColor: "#1a1d27", border: "1px solid #2a2d3a" }}
            labelStyle={{ color: "#ccc" }}
            formatter={(value, name, props) => {
              const pct = props.payload.pctFromStart;
              return [`${value.toFixed(2)} (${pct >= 0 ? "+" : ""}${pct?.toFixed(2)}%)`, "Equity"];
            }}
          />
          {startingCapital && <ReferenceLine y={startingCapital} stroke="#94a3b8" strokeDasharray="3 3" />}
          <Area type="monotone" dataKey="equity" stroke={color} fill="url(#equityGradient)" strokeWidth={2} isAnimationActive={false} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
