const _host = typeof window !== "undefined" ? window.location.hostname : "localhost";
export const API_ENDPOINT = import.meta.env.VITE_API_ENDPOINT || `http://${_host}:4000`;
export const WS_ENDPOINT = import.meta.env.VITE_WS_ENDPOINT || `ws://${_host}:4000`;
export const COGNITO_USER_POOL_ID = import.meta.env.VITE_COGNITO_USER_POOL_ID;
export const COGNITO_CLIENT_ID = import.meta.env.VITE_COGNITO_CLIENT_ID;

export const CURRENCY_META = {
  USD: { symbol: "$", rateFromUSD: 1 },
  INR: { symbol: "\u20B9", rateFromUSD: 92.40 },
  JPY: { symbol: "\u00A5", rateFromUSD: 161.82 },
  GBP: { symbol: "\u00A3", rateFromUSD: 0.783 },
  EUR: { symbol: "\u20AC", rateFromUSD: 0.937 },
  AUD: { symbol: "A$", rateFromUSD: 1.549 }
};

export const BASE_SYMBOL_INFO = {
  AAPL: { name: "Apple Inc.", market: "NYSE", currency: "USD", mcap: "$3.45T", base: 228.4 },
  MSFT: { name: "Microsoft Corp.", market: "NASDAQ", currency: "USD", mcap: "$3.18T", base: 428.5 },
  NVDA: { name: "NVIDIA Corp.", market: "NASDAQ", currency: "USD", mcap: "$3.32T", base: 136.2 },
  GOOGL: { name: "Alphabet Inc.", market: "NASDAQ", currency: "USD", mcap: "$2.14T", base: 174.8 },
  AMZN: { name: "Amazon.com Inc.", market: "NASDAQ", currency: "USD", mcap: "$2.19T", base: 208.6 },
  META: { name: "Meta Platforms", market: "NASDAQ", currency: "USD", mcap: "$1.48T", base: 584.0 },
  TSLA: { name: "Tesla Inc.", market: "NASDAQ", currency: "USD", mcap: "$1.12T", base: 348.5 },
  "BRK.B": { name: "Berkshire Hathaway", market: "NYSE", currency: "USD", mcap: "$995B", base: 462.1 },
  TSM: { name: "Taiwan Semiconductor", market: "NYSE", currency: "USD", mcap: "$980B", base: 189.4 },
  AVGO: { name: "Broadcom Inc.", market: "NASDAQ", currency: "USD", mcap: "$810B", base: 172.3 },
  LLY: { name: "Eli Lilly & Co.", market: "NYSE", currency: "USD", mcap: "$765B", base: 805.2 },
  WMT: { name: "Walmart Inc.", market: "NYSE", currency: "USD", mcap: "$685B", base: 85.4 },
  JPM: { name: "JPMorgan Chase", market: "NYSE", currency: "USD", mcap: "$670B", base: 238.9 },
  V: { name: "Visa Inc.", market: "NYSE", currency: "USD", mcap: "$595B", base: 308.4 },
  ORCL: { name: "Oracle Corp.", market: "NYSE", currency: "USD", mcap: "$485B", base: 174.2 },
  MA: { name: "Mastercard Inc.", market: "NYSE", currency: "USD", mcap: "$478B", base: 518.6 },
  XOM: { name: "Exxon Mobil", market: "NYSE", currency: "USD", mcap: "$512B", base: 116.8 },
  COST: { name: "Costco Wholesale", market: "NASDAQ", currency: "USD", mcap: "$415B", base: 936.5 },
  NFLX: { name: "Netflix Inc.", market: "NASDAQ", currency: "USD", mcap: "$378B", base: 884.0 },
  AMD: { name: "Advanced Micro Devices", market: "NASDAQ", currency: "USD", mcap: "$235B", base: 144.8 },
  RELIANCE: { name: "Reliance Industries", market: "NSE", currency: "INR", mcap: "\u20B917.8L Cr", base: 1312.5 },
  TCS: { name: "Tata Consultancy", market: "NSE", currency: "INR", mcap: "\u20B915.1L Cr", base: 4168.0 },
  HDFCBANK: { name: "HDFC Bank Ltd.", market: "NSE", currency: "INR", mcap: "\u20B913.4L Cr", base: 1756.4 },
  BHARTIARTL: { name: "Bharti Airtel", market: "NSE", currency: "INR", mcap: "\u20B99.6L Cr", base: 1642.0 },
  ICICIBANK: { name: "ICICI Bank Ltd.", market: "NSE", currency: "INR", mcap: "\u20B99.2L Cr", base: 1304.8 },
  INFY: { name: "Infosys Ltd.", market: "NSE", currency: "INR", mcap: "\u20B97.8L Cr", base: 1878.5 },
  SBIN: { name: "State Bank of India", market: "NSE", currency: "INR", mcap: "\u20B97.4L Cr", base: 832.6 },
  ITC: { name: "ITC Limited", market: "NSE", currency: "INR", mcap: "\u20B96.1L Cr", base: 486.2 },
  LT: { name: "Larsen & Toubro", market: "NSE", currency: "INR", mcap: "\u20B95.1L Cr", base: 3695.0 },
  HINDUNILVR: { name: "Hindustan Unilever", market: "NSE", currency: "INR", mcap: "\u20B95.8L Cr", base: 2468.5 },
  BAJFINANCE: { name: "Bajaj Finance", market: "NSE", currency: "INR", mcap: "\u20B94.3L Cr", base: 6945.0 },
  HCLTECH: { name: "HCL Technologies", market: "NSE", currency: "INR", mcap: "\u20B95.0L Cr", base: 1852.4 },
  MARUTI: { name: "Maruti Suzuki India", market: "NSE", currency: "INR", mcap: "\u20B93.6L Cr", base: 11420.0 },
  SUNPHARMA: { name: "Sun Pharma", market: "NSE", currency: "INR", mcap: "\u20B94.4L Cr", base: 1815.6 },
  TATAMOTORS: { name: "Tata Motors Ltd.", market: "NSE", currency: "INR", mcap: "\u20B93.1L Cr", base: 842.3 },
  ASML: { name: "ASML Holding", market: "EURONEXT", currency: "EUR", mcap: "\u20AC272B", base: 742.6 },
  NVO: { name: "Novo Nordisk", market: "NYSE", currency: "USD", mcap: "$465B", base: 104.8 },
  SAP: { name: "SAP SE", market: "EURONEXT", currency: "EUR", mcap: "\u20AC265B", base: 246.5 },
  LVMH: { name: "LVMH Moet Hennessy", market: "EURONEXT", currency: "EUR", mcap: "\u20AC315B", base: 638.0 },
  AZN: { name: "AstraZeneca PLC", market: "LSE", currency: "GBP", mcap: "\u00A3170B", base: 69.4 },
  SHEL: { name: "Shell PLC", market: "LSE", currency: "GBP", mcap: "\u00A3164B", base: 66.8 },
  HSBC: { name: "HSBC Holdings", market: "LSE", currency: "GBP", mcap: "\u00A3139B", base: 48.2 },
  VOD: { name: "Vodafone Group", market: "LSE", currency: "GBP", mcap: "\u00A319B", base: 9.42 },
  "7203": { name: "Toyota Motor Corp.", market: "TSE", currency: "JPY", mcap: "\u00A538.2T", base: 2845.0 },
  SONY: { name: "Sony Group Corp.", market: "TSE", currency: "JPY", mcap: "\u00A519.7T", base: 2140.0 },
  BHP: { name: "BHP Group Ltd.", market: "ASX", currency: "AUD", mcap: "A$218B", base: 41.8 },
  CBA: { name: "Commonwealth Bank", market: "ASX", currency: "AUD", mcap: "A$258B", base: 152.4 },
  RIO: { name: "Rio Tinto Group", market: "ASX", currency: "AUD", mcap: "A$166B", base: 62.5 },
  DIS: { name: "Walt Disney Co.", market: "NYSE", currency: "USD", mcap: "$204B", base: 112.8 },
  CRM: { name: "Salesforce Inc.", market: "NYSE", currency: "USD", mcap: "$312B", base: 326.4 },
  GOLD: { name: "Gold Spot (COMEX)", market: "COMMODITY", currency: "USD", mcap: "$17.5T", base: 2648.5 },
  SILVER: { name: "Silver Spot (COMEX)", market: "COMMODITY", currency: "USD", mcap: "$1.78T", base: 31.45 },
  CRUDEOIL: { name: "WTI Crude Oil", market: "COMMODITY", currency: "USD", mcap: "$2.40T", base: 70.85 },
  NATGAS: { name: "Natural Gas", market: "COMMODITY", currency: "USD", mcap: "$620B", base: 3.18 },
  COPPER: { name: "High-Grade Copper", market: "COMMODITY", currency: "USD", mcap: "$410B", base: 4.19 }
};

function loadCustomSymbols() {
  try { return JSON.parse(localStorage.getItem("stockAgent.customSymbols") || "{}"); } catch { return {}; }
}

export const SYMBOL_INFO = { ...BASE_SYMBOL_INFO, ...loadCustomSymbols() };
export const SYMBOLS = Object.keys(SYMBOL_INFO);
export const CHART_INTERVALS = ["1m", "5m", "15m", "1H", "1D", "1W", "1M", "6M", "1Y"];
export const DEFAULT_INTERVAL = "1m";
export const PNL_REFRESH_MS = 5000;
export const MAX_CANDLES_DISPLAY = 200;
export const WS_RECONNECT_BASE_DELAY_MS = 1000;
export const WS_RECONNECT_MAX_DELAY_MS = 30000;
export const WS_RECONNECT_MAX_ATTEMPTS = 10;
export const SIGNAL_HISTORY_POLL_MS = 30000;
export const SIGNAL_HISTORY_LIMIT = 50;
export const RSI_OVERSOLD = 30;
export const RSI_OVERBOUGHT = 70;
export const RSI_PERIOD = 14;
export const MACD_FAST_PERIOD = 12;
export const MACD_SLOW_PERIOD = 26;
export const MACD_SIGNAL_PERIOD = 9;
export const MA_PERIODS = [20, 50, 200];
export const HEATMAP_STRONG_POSITIVE_PCT = 2;
export const HEATMAP_STRONG_NEGATIVE_PCT = -2;
export const STORAGE_KEY_TRADING_MODE = "stockAgent.tradingMode";
export const STORAGE_KEY_PAPER_POSITIONS = "stockAgent.paperPositions";
export const DEFAULT_TRADING_MODE = "PAPER";

export const EXCHANGE_TZ = {
  NSE: { label: "IST (UTC+5:30)", offsetSec: 19800 },
  BSE: { label: "IST (UTC+5:30)", offsetSec: 19800 },
  NYSE: { label: "EST (UTC-5:00)", offsetSec: -18000 },
  NASDAQ: { label: "EST (UTC-5:00)", offsetSec: -18000 },
  COMMODITY: { label: "EST (UTC-5:00)", offsetSec: -18000 },
  TSE: { label: "JST (UTC+9:00)", offsetSec: 32400 },
  LSE: { label: "GMT (UTC+0:00)", offsetSec: 0 },
  EURONEXT: { label: "CET (UTC+1:00)", offsetSec: 3600 },
  ASX: { label: "AEST (UTC+10:00)", offsetSec: 36000 },
  CRYPTO: { label: "UTC (UTC+0:00)", offsetSec: 0 }
};


