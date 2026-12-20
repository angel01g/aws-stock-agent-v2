import { SYMBOL_INFO } from "./config";

export function isExchangeOpen(market) {
  const now = new Date();
  const utcDay = now.getUTCDay();
  const utcMins = now.getUTCHours() * 60 + now.getUTCMinutes();
  if (utcDay === 0 || utcDay === 6) return false;
  const windows = {
    NSE: [225, 600],       // 09:15 - 15:30 IST
    BSE: [225, 600],
    TSE: [0, 360],         // 09:00 - 15:00 JST
    ASX: [0, 360],         // 10:00 - 16:00 AEST
    LSE: [480, 990],       // 08:00 - 16:30 GMT
    EURONEXT: [480, 990],  // 09:00 - 17:30 CET
    NYSE: [870, 1260],     // 09:30 - 16:00 EST
    NASDAQ: [870, 1260],   // 09:30 - 16:00 EST
    COMMODITY: [0, 1440]   // 24/5 Mon-Fri
  };
  const w = windows[market] || [870, 1260];
  return utcMins >= w[0] && utcMins <= w[1];
}

function getLastSessionCloseMs(market) {
  const now = new Date();
  const closeUtc = {
    NSE: [10, 0],       // 15:30 IST
    BSE: [10, 0],       // 15:30 IST
    TSE: [6, 0],        // 15:00 JST
    ASX: [6, 0],        // 16:00 AEST
    LSE: [16, 30],      // 16:30 GMT
    EURONEXT: [16, 30], // 17:30 CET
    NYSE: [21, 0],      // 16:00 EST
    NASDAQ: [21, 0],    // 16:00 EST
    COMMODITY: [22, 0]  // 17:00 EST Friday close
  };
  const [hh, mm] = closeUtc[market] || [21, 0];
  const d = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate(), hh, mm, 0));
  while (d.getUTCDay() === 0 || d.getUTCDay() === 6 || d.getTime() > now.getTime()) {
    d.setUTCDate(d.getUTCDate() - 1);
  }
  return d.getTime();
}

const store = {};
function getSeries(sym, baseOverride, interval = "1m") {
  const key = `${sym}_${interval}`;
  if (store[key]) return store[key];
  const info = SYMBOL_INFO[sym] || {};
  const base = Number(baseOverride) || info.base || 150;
  const stepMap = { "1m": 60000, "5m": 300000, "15m": 900000, "1H": 3600000, "1D": 86400000, "1W": 604800000, "1M": 2592000000, "6M": 259200000, "1Y": 432000000 };
  const step = stepMap[interval] || 60000;
  const openNow = isExchangeOpen(info.market || "NYSE");
  const anchorEnd = openNow ? Date.now() : getLastSessionCloseMs(info.market || "NYSE");
  let p = base * 0.985;
  const arr = [];
  for (let i = 80; i >= 0; i--) {
    const ts = anchorEnd - i * step;
    const d = (Math.sin(i / 6 + sym.charCodeAt(0)) * 0.0035) * p;
    const open = +p.toFixed(2);
    const close = i === 0 ? +base.toFixed(2) : +(p + d).toFixed(2);
    arr.push({ symbol: sym, timestamp: ts, open, high: +(Math.max(open, close) * 1.0018).toFixed(2), low: +(Math.min(open, close) * 0.9982).toFixed(2), close, volume: Math.floor(15000 + Math.abs(Math.sin(i)) * 45000) });
    p = close;
  }
  store[key] = arr;
  return arr;
}

if (typeof window !== "undefined") {
  window.__isExchangeOpen = isExchangeOpen;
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
    if (url.includes("/api/signals")) {
      return new Response(JSON.stringify({ signals: [] }), { headers: { "Content-Type": "application/json" } });
    }
    if (url.includes("/api/backtest")) {
      const eq = []; let v = 100000;
      for (let i = 30; i >= 0; i--) { v += (Math.sin(i / 3) * 0.4 + 0.25) * 420; eq.push({ timestamp: Date.now() - i * 86400000, equity: +v.toFixed(2) }); }
      return new Response(JSON.stringify({ results: [{ symbol: "AAPL", totalReturnPct: 4.13, winRatePct: 62.5, maxDrawdownPct: -3.8, sharpeRatio: 1.82, equityCurve: eq, tradeList: [{ entryTime: Date.now() - 864000000, exitTime: Date.now() - 432000000, symbol: "AAPL", side: "BUY", qty: 25, entryPrice: 218.4, exitPrice: 226.9, pnl: 212.5, returnPct: 3.89 }] }] }), { headers: { "Content-Type": "application/json" } });
    }
    return new Response(JSON.stringify({ ok: true, orders: [], items: [], signals: [] }), { headers: { "Content-Type": "application/json" } });
  };

  let activeChartSym = "AAPL";
  window.addEventListener("stockAgent:selectSymbol", (e) => { if (e.detail) activeChartSym = e.detail; });
  let stepCounter = 101;
  let forwardTs = Date.now() + 60000;

  // ONLY emit live ticks for exchanges that are ACTUALLY OPEN right now
  setInterval(() => {
    forwardTs += 60000;
    stepCounter++;
    const syms = Object.keys(SYMBOL_INFO);
    const batch = new Set([activeChartSym, ...syms]);
    for (const sym of batch) {
      const info = SYMBOL_INFO[sym] || {};
      if (!isExchangeOpen(info.market || "NYSE") && !window.__replaySession) continue;
      const series = getSeries(sym);
      const lastBar = series[series.length - 1];
      const base = info.base || 150;
      const prev = lastBar ? lastBar.close : base;
      const d = (Math.sin(stepCounter / 5) * 0.005 + (Math.random() - 0.48) * 0.006) * prev;
      const close = +(prev + d).toFixed(2);
      const high = +(Math.max(prev, close) * 1.0025).toFixed(2);
      const low = +(Math.min(prev, close) * 0.9975).toFixed(2);
      const pct = +(((close - base) / base) * 100).toFixed(2);
      const bar = { symbol: sym, timestamp: forwardTs, open: prev, high, low, close, price: close, percent_change: pct, change_pct: pct, volume: Math.floor(15000 + Math.random() * 50000) };
      series.push(bar);
      if (series.length > 160) series.shift();
      window.dispatchEvent(new CustomEvent("stockAgent:simTick", { detail: bar }));
    }
  }, 1500);
}



