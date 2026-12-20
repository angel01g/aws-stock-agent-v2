import { SYMBOL_INFO } from "./config";

const store = {};
function getSeries(sym, baseOverride, interval = "1m") {
  const key = `${sym}_${interval}`;
  if (store[key]) return store[key];
  const base = Number(baseOverride) || SYMBOL_INFO[sym]?.base || 150;
  const stepMap = { "1m": 60000, "5m": 300000, "15m": 900000, "1H": 3600000, "1D": 86400000, "1W": 604800000, "1M": 2592000000, "6M": 259200000, "1Y": 432000000 };
  const step = stepMap[interval] || 60000;
  let p = base * 0.97;
  const arr = [];
  for (let i = 100; i >= 0; i--) {
    const ts = Date.now() - i * step;
    const d = (Math.sin(i / 5) * 0.004 + (Math.random() - 0.48) * 0.005) * p;
    const open = +p.toFixed(2);
    const close = +(p + d).toFixed(2);
    arr.push({ symbol: sym, timestamp: ts, open, high: +(Math.max(open, close) * 1.002).toFixed(2), low: +(Math.min(open, close) * 0.998).toFixed(2), close, volume: Math.floor(15000 + Math.random() * 50000) });
    p = close;
  }
  store[key] = arr;
  return arr;
}

if (typeof window !== "undefined") {
  const origFetch = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = typeof input === "string" ? input : input?.url || "";
    try {
      const res = await origFetch(input, init);
      if (res.ok) return res;
    } catch {}
    if (url.includes("/api/quotes")) {
      const u = new URL(url, window.location.origin);
      const sym = u.searchParams.get("symbol") || "AAPL";
      const list = getSeries(sym, u.searchParams.get("base"), u.searchParams.get("interval") || "1m");
      return new Response(JSON.stringify({ candles: list, quotes: list }), { headers: { "Content-Type": "application/json" } });
    }
    if (url.includes("/api/backtest")) {
      const eq = []; let v = 100000;
      for (let i = 30; i >= 0; i--) { v += (Math.sin(i / 3) * 0.4 + 0.25) * 420; eq.push({ timestamp: Date.now() - i * 86400000, equity: +v.toFixed(2) }); }
      return new Response(JSON.stringify({ results: [{ symbol: "AAPL", totalReturnPct: 4.13, winRatePct: 62.5, maxDrawdownPct: -3.8, sharpeRatio: 1.82, equityCurve: eq, tradeList: [{ entryTime: Date.now() - 864000000, exitTime: Date.now() - 432000000, symbol: "AAPL", side: "BUY", qty: 25, entryPrice: 218.4, exitPrice: 226.9, pnl: 212.5, returnPct: 3.89 }] }] }), { headers: { "Content-Type": "application/json" } });
    }
    if (url.includes("/api/news")) {
      return new Response(JSON.stringify({ news: [] }), { headers: { "Content-Type": "application/json" } });
    }
        if (url.includes("/api/signals")) {
      const sigs = [
        { signal_id: "s1", timestamp: Date.now() - 12000, symbol: "NVDA", direction: "BUY", confidence: 0.89, price: 136.2, strategy: "MA20/50 + AI GPU News" },
        { signal_id: "s2", timestamp: Date.now() - 35000, symbol: "RELIANCE", direction: "BUY", confidence: 0.84, price: 1312.5, strategy: "RSI 44 Rebound + FII Flow" },
        { signal_id: "s3", timestamp: Date.now() - 58000, symbol: "GOLD", direction: "BUY", confidence: 0.86, price: 2648.5, strategy: "Bollinger Breakout + Reserve Inflow" },
        { signal_id: "s4", timestamp: Date.now() - 82000, symbol: "TSLA", direction: "SELL", confidence: 0.82, price: 348.5, strategy: "Upper Band Rejection + Margin News" },
        { signal_id: "s5", timestamp: Date.now() - 110000, symbol: "ASML", direction: "BUY", confidence: 0.81, price: 742.6, strategy: "Bullish Harami + EUV Backlog" },
        { signal_id: "s6", timestamp: Date.now() - 140000, symbol: "7203", direction: "BUY", confidence: 0.80, price: 2845.0, strategy: "MA20 Golden Cross + Hybrid Sales" }
      ];
      return new Response(JSON.stringify({ signals: sigs }), { headers: { "Content-Type": "application/json" } });
    }
    return new Response(JSON.stringify({ ok: true, orders: [], items: [], signals: [] }), { headers: { "Content-Type": "application/json" } });
  };
}

if (typeof window !== "undefined") {
  setInterval(() => {
    const syms = Object.keys(SYMBOL_INFO);
    const pick = syms[Math.floor(Math.random() * syms.length)];
    const base = SYMBOL_INFO[pick]?.base || 150;
    const close = +(base * (1 + (Math.random() - 0.48) * 0.025)).toFixed(2);
    const pct = +(((close - base) / base) * 100).toFixed(2);
    window.dispatchEvent(new CustomEvent("stockAgent:simTick", {
      detail: { symbol: pick, timestamp: Date.now(), open: base, high: +(close * 1.002).toFixed(2), low: +(close * 0.998).toFixed(2), close, price: close, percent_change: pct, change_pct: pct }
    }));
  }, 800);
}

if (typeof window !== "undefined") {
  const emitAll = () => {
    for (const [sym, info] of Object.entries(SYMBOL_INFO)) {
      const base = info.base || 150;
      const close = +(base * (1 + (Math.random() - 0.48) * 0.028)).toFixed(2);
      const pct = +(((close - base) / base) * 100).toFixed(2);
      window.dispatchEvent(new CustomEvent("stockAgent:simTick", {
        detail: { symbol: sym, timestamp: Date.now(), open: base, high: +(close * 1.002).toFixed(2), low: +(close * 0.998).toFixed(2), close, price: close, percent_change: pct, change_pct: pct }
      }));
    }
  };
  setTimeout(emitAll, 400);
  setTimeout(emitAll, 1500);
}


if (typeof window !== "undefined") {
  let activeChartSym = "AAPL";
  window.addEventListener("stockAgent:selectSymbol", (e) => { if (e.detail) activeChartSym = e.detail; });
  const livePrices = {};
  setInterval(() => {
    const syms = Object.keys(SYMBOL_INFO);
    const batch = new Set([activeChartSym, "7203", "AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "META", "TSLA", "RELIANCE", "GOLD"]);
    for (let i = 0; i < 6; i++) batch.add(syms[Math.floor(Math.random() * syms.length)]);
    for (const sym of batch) {
      const base = SYMBOL_INFO[sym]?.base || 150;
      const prev = livePrices[sym] || base;
      const close = +(prev * (1 + (Math.random() - 0.49) * 0.0025)).toFixed(2);
      livePrices[sym] = close;
      const pct = +(((close - base) / base) * 100).toFixed(2);
      window.dispatchEvent(new CustomEvent("stockAgent:simTick", {
        detail: { symbol: sym, timestamp: Date.now(), open: prev, high: +(Math.max(prev, close) * 1.0008).toFixed(2), low: +(Math.min(prev, close) * 0.9992).toFixed(2), close, price: close, percent_change: pct, change_pct: pct }
      }));
    }
  }, 1200);
}
