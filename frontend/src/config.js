// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/config.js
// -------------------------
// Single source of truth for every endpoint and magic number used by
// the frontend. No component should hardcode a URL, threshold, or
// interval directly - import it from here instead.

export const SYMBOLS = ["AAPL", "RELIANCE", "VOD", "7203", "BHP", "ASML"];

// Display metadata per symbol - market/region used by HeatmapStrip and
// LiveTicker; mirrors the backend's fetcher/config.py SYMBOLS list.
export const SYMBOL_INFO = {
  AAPL: { market: "NYSE", region: "North America" },
  RELIANCE: { market: "NSE", region: "Asia" },
  VOD: { market: "LSE", region: "Europe" },
  "7203": { market: "TSE", region: "Asia" },
  BHP: { market: "ASX", region: "Oceania" },
  ASML: { market: "EURONEXT", region: "Europe" },
};

// WARNING: anything prefixed VITE_ is bundled into client-side JS and is
// publicly visible in the browser. Never put credentials or secrets in
// these env vars - endpoints only.
export const WS_ENDPOINT = import.meta.env.VITE_WS_ENDPOINT;
export const API_ENDPOINT = import.meta.env.VITE_API_ENDPOINT;

// --- Cognito (Layer 5) ---
// From infra/07-auth.yaml outputs (UserPoolId, UserPoolClientId). These
// are public client identifiers, not secrets - safe to bundle into
// client-side JS like the other VITE_ vars above.
export const COGNITO_USER_POOL_ID = import.meta.env.VITE_COGNITO_USER_POOL_ID;
export const COGNITO_CLIENT_ID = import.meta.env.VITE_COGNITO_CLIENT_ID;

export const CHART_INTERVALS = ["1m", "5m", "15m", "1h", "1d"];
export const DEFAULT_INTERVAL = "1m";

export const PNL_REFRESH_MS = 5000;
export const MAX_CANDLES_DISPLAY = 200;

// --- WebSocket reconnect behavior (used by hooks/useWebSocket.js) ---
export const WS_RECONNECT_BASE_DELAY_MS = 1000;
export const WS_RECONNECT_MAX_DELAY_MS = 30000;
export const WS_RECONNECT_MAX_ATTEMPTS = 10;

// --- SignalHistory polling (WebSocket push for signals arrives in Layer 5) ---
export const SIGNAL_HISTORY_POLL_MS = 30000;
export const SIGNAL_HISTORY_LIMIT = 50;

// --- Technical indicator display thresholds (mirrors backend config.py) ---
export const RSI_OVERSOLD = 30;
export const RSI_OVERBOUGHT = 70;
export const RSI_PERIOD = 14;
export const MACD_FAST_PERIOD = 12;
export const MACD_SLOW_PERIOD = 26;
export const MACD_SIGNAL_PERIOD = 9;
export const MA_PERIODS = [20, 50, 200];

// --- Heatmap color-banding thresholds (percent change) ---
export const HEATMAP_STRONG_POSITIVE_PCT = 2;
export const HEATMAP_STRONG_NEGATIVE_PCT = -2;

// --- localStorage keys (used by ModeBanner, PnLPanel) ---
export const STORAGE_KEY_TRADING_MODE = "stockAgent.tradingMode";
export const STORAGE_KEY_PAPER_POSITIONS = "stockAgent.paperPositions";
export const DEFAULT_TRADING_MODE = "PAPER";
