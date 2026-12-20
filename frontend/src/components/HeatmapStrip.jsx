// AI AGENT SIMULATION ONLY — Not SEBI/SEC/FCA registered investment advice. Sandbox demo only; zero real orders."react";
import { useWebSocket } from "../hooks/useWebSocket";
import { SYMBOLS, SYMBOL_INFO, HEATMAP_STRONG_POSITIVE_PCT, HEATMAP_STRONG_NEGATIVE_PCT } from "../config";

function tileColorClass(pct) {
  if (pct == null || Number.isNaN(pct)) return "bg-panel";
  if (pct > HEATMAP_STRONG_POSITIVE_PCT) return "bg-green-800";
  if (pct > 0) return "bg-bull/30";
  if (pct < HEATMAP_STRONG_NEGATIVE_PCT) return "bg-red-900";
  if (pct < 0) return "bg-bear/30";
  return "bg-panel";
}

function HeatmapTile({ symbol, isActive, onSelect }) {
  const { latestQuote, isConnected } = useWebSocket(symbol);
  const pct = latestQuote ? Number(latestQuote.percent_change ?? 0) : null;
  const price = latestQuote ? Number(latestQuote.close ?? latestQuote.price ?? 0) : null;
  const info = SYMBOL_INFO[symbol] || {};

  return (
    <button
      onClick={() => onSelect(symbol)}
      className={`shrink-0 min-w-[125px] flex flex-col items-start px-3 py-2 rounded-lg border transition-colors text-left ${tileColorClass(
        pct
      )} ${isActive ? "border-accent" : "border-border"}`}
    >
      {!isConnected || latestQuote == null ? (
        <div className="animate-pulse w-full">
          <div className="h-4 w-14 bg-surface/40 rounded mb-2" />
          <div className="h-3 w-10 bg-surface/40 rounded" />
        </div>
      ) : (
        <>
          <span className="font-semibold text-white">{symbol}</span>
          <span className="text-xs text-neutral">{info.market}</span>
          <span className="text-sm text-white mt-1">{price?.toFixed(2)}</span>
          <span className={pct >= 0 ? "text-bull text-sm" : "text-bear text-sm"}>
            {pct >= 0 ? "+" : ""}
            {pct?.toFixed(2)}%
          </span>
        </>
      )}
    </button>
  );
}

export default function HeatmapStrip({ activeSymbol, onSelectSymbol }) {
  return (
    <div className="flex gap-2 overflow-x-auto pb-1.5 p-3">
      {SYMBOLS.map((symbol) => (
        <HeatmapTile key={symbol} symbol={symbol} isActive={symbol === activeSymbol} onSelect={onSelectSymbol} />
      ))}
    </div>
  );
}

