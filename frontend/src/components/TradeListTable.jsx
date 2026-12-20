// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/components/TradeListTable.jsx
// -----------------------------------------------
// Sortable (by P&L or Entry Time), paginated (25 rows/page) trade list
// for a single backtest result.

import React, { useState, useMemo } from "react";

const PAGE_SIZE = 25;

export default function TradeListTable({ trades = [] }) {
  const [sortBy, setSortBy] = useState("entryTime");
  const [sortDir, setSortDir] = useState("asc");
  const [page, setPage] = useState(0);

  const sorted = useMemo(() => {
    const copy = [...trades];
    copy.sort((a, b) => {
      const av = a[sortBy];
      const bv = b[sortBy];
      return sortDir === "asc" ? av - bv : bv - av;
    });
    return copy;
  }, [trades, sortBy, sortDir]);

  const totalPages = Math.max(1, Math.ceil(sorted.length / PAGE_SIZE));
  const pageRows = sorted.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE);

  function handleSort(column) {
    if (sortBy === column) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortBy(column);
      setSortDir("desc");
    }
    setPage(0);
  }

  if (!trades.length) {
    return <div className="text-neutral text-sm text-center py-6">No trades generated for this run.</div>;
  }

  return (
    <div>
      <h4 className="text-neutral text-xs uppercase tracking-wide mb-2">Trade List</h4>
      <table className="w-full text-xs text-left">
        <thead>
          <tr className="text-neutral border-b border-border">
            <th className="py-1 pr-2 cursor-pointer" onClick={() => handleSort("entryTime")}>
              Entry Time {sortBy === "entryTime" ? (sortDir === "asc" ? "▲" : "▼") : ""}
            </th>
            <th className="py-1 pr-2">Exit Time</th>
            <th className="py-1 pr-2">Side</th>
            <th className="py-1 pr-2">Entry Price</th>
            <th className="py-1 pr-2">Exit Price</th>
            <th className="py-1 pr-2 cursor-pointer" onClick={() => handleSort("pnl")}>
              P&amp;L {sortBy === "pnl" ? (sortDir === "asc" ? "▲" : "▼") : ""}
            </th>
            <th className="py-1 pr-2">Exit Reason</th>
            <th className="py-1">Rule</th>
          </tr>
        </thead>
        <tbody>
          {pageRows.map((t, i) => {
            const isProfit = t.pnl >= 0;
            return (
              <tr key={i} className={`border-b border-border/50 ${isProfit ? "bg-bull/5" : "bg-bear/5"}`}>
                <td className="py-1 pr-2 text-neutral whitespace-nowrap">{new Date(Number(t.entryTime)).toLocaleString()}</td>
                <td className="py-1 pr-2 text-neutral whitespace-nowrap">{new Date(Number(t.exitTime)).toLocaleString()}</td>
                <td className={`py-1 pr-2 font-semibold ${t.side === "BUY" ? "text-bull" : "text-bear"}`}>{t.side}</td>
                <td className="py-1 pr-2 text-white">{t.entryPrice}</td>
                <td className="py-1 pr-2 text-white">{t.exitPrice}</td>
                <td className={`py-1 pr-2 font-semibold ${isProfit ? "text-bull" : "text-bear"}`}>
                  {isProfit ? "+" : ""}
                  {t.pnl}
                </td>
                <td className="py-1 pr-2 text-neutral">{t.exitReason}</td>
                <td className="py-1 text-neutral">{t.ruleTriggered}</td>
              </tr>
            );
          })}
        </tbody>
      </table>

      {totalPages > 1 && (
        <div className="flex justify-between items-center mt-2 text-xs text-neutral">
          <button disabled={page === 0} onClick={() => setPage((p) => p - 1)} className="disabled:opacity-30">
            ← Prev
          </button>
          <span>
            Page {page + 1} / {totalPages}
          </span>
          <button disabled={page >= totalPages - 1} onClick={() => setPage((p) => p + 1)} className="disabled:opacity-30">
            Next →
          </button>
        </div>
      )}
    </div>
  );
}
