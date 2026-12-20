import React, { useState, useEffect } from "react";
import { usePnL } from "../hooks/usePnL";
import { useWebSocket } from "../hooks/useWebSocket";
import { SYMBOLS, SYMBOL_INFO, CURRENCY_META, STORAGE_KEY_PAPER_POSITIONS, API_ENDPOINT } from "../config";

const PROFILE_KEY = "stockAgent.userProfile";
const WALLET_KEY = "stockAgent.userWalletZeroInit";
const WISHLIST_KEY = "stockAgent.wishlist";
const HIDDEN_KEY = "stockAgent.hiddenSymbols";
const CUSTOM_KEY = "stockAgent.customSymbols";

const VALID_UPI_HANDLES = new Set([
  "okicici", "okhdfcbank", "oksbi", "okaxis", "ybl", "ibl", "axl",
  "paytm", "ptyes", "ptsbi", "pthdfc", "apl", "rapl", "icici", "sbi",
  "hdfcbank", "axisbank", "kotak", "indus", "federal", "airtel", "jio"
]);

function getCurrencySign(sym, allSymbols) {
  const code = allSymbols[sym]?.currency || "USD";
  return CURRENCY_META[code]?.symbol || "$";
}

function toUSD(amount, currencyCode) {
  const rate = CURRENCY_META[currencyCode]?.rateFromUSD || 1;
  return amount / rate;
}

function validateUpi(upi) {
  const clean = upi.trim().toLowerCase();
  const parts = clean.split("@");
  if (parts.length !== 2) return "Invalid UPI ID - enter format like name@okicici or name@ybl.";
  const [user, handle] = parts;
  if (!/^[a-z0-9._-]{3,30}$/.test(user)) return "Invalid UPI username before '@'.";
  if (!VALID_UPI_HANDLES.has(handle)) return `Unrecognized UPI handle '@${handle}'. Use @okicici, @ybl, @oksbi, @paytm, or @axl.`;
  return null;
}

function validateCard(num, exp, cvv) {
  const digits = num.replace(/\s+/g, "");
  if (!/^\d{16}$/.test(digits)) return "Enter a valid 16-digit card number.";
  if (/^(\d)\1{15}$/.test(digits) || digits === "1234567812345678") return "Test card declined by gateway.";
  let sum = 0;
  for (let i = 0; i < 16; i++) {
    let d = parseInt(digits[15 - i], 10);
    if (i % 2 === 1) { d *= 2; if (d > 9) d -= 9; }
    sum += d;
  }
  if (sum % 10 !== 0) return "Card failed Luhn verification.";
  if (!/^(0[1-9]|1[0-2])\/\d{2}$/.test(exp.trim())) return "Enter expiry in MM/YY format.";
  if (!/^\d{3,4}$/.test(cvv.trim())) return "Enter a valid 3 or 4-digit CVV.";
  return null;
}

function detectCandlestickPatterns(candles) {
  if (!Array.isArray(candles) || candles.length < 3) {
    return [{ name: "Scanning Candles...", bias: "NEUTRAL", desc: "Collecting live OHLC bars to classify candlestick patterns." }];
  }
  const c1 = candles[candles.length - 3], c2 = candles[candles.length - 2], c3 = candles[candles.length - 1];
  const body = (c) => Math.abs(c.close - c.open);
  const range = (c) => Math.max(c.high - c.low, 0.0001);
  const upperWick = (c) => c.high - Math.max(c.open, c.close);
  const lowerWick = (c) => Math.min(c.open, c.close) - c.low;
  const isBull = (c) => c.close > c.open;
  const isBear = (c) => c.close < c.open;

  const found = [];
  if (body(c3) / range(c3) < 0.12) found.push({ name: "Doji (Reversal Watch)", bias: "NEUTRAL", desc: "Open and close nearly equal - equilibrium before breakout." });
  if (isBear(c2) && isBull(c3) && c3.open <= c2.close && c3.close >= c2.open && body(c3) > body(c2)) found.push({ name: "Bullish Engulfing", bias: "BULLISH", desc: "Strong green candle engulfs prior red body - buyers taking control." });
  if (isBull(c2) && isBear(c3) && c3.open >= c2.close && c3.close <= c2.open && body(c3) > body(c2)) found.push({ name: "Bearish Engulfing", bias: "BEARISH", desc: "Large red candle engulfs prior green candle - strong downward pressure." });
  if (lowerWick(c3) >= body(c3) * 2 && upperWick(c3) <= body(c3) * 0.5) found.push({ name: isBull(c3) ? "Bullish Hammer" : "Hanging Hammer", bias: isBull(c3) ? "BULLISH" : "BEARISH", desc: "Long lower shadow shows buyers rejected lower prices near support." });
  if (upperWick(c3) >= body(c3) * 2 && lowerWick(c3) <= body(c3) * 0.5) found.push({ name: "Shooting Star", bias: "BEARISH", desc: "Long upper wick indicates sellers rejected intraday highs." });
  if (isBull(c1) && isBull(c2) && isBull(c3) && c2.close > c1.close && c3.close > c2.close) found.push({ name: "Three White Soldiers", bias: "BULLISH", desc: "Three consecutive higher green closes confirm strong upward momentum." });
  if (isBear(c1) && isBear(c2) && isBear(c3) && c2.close < c1.close && c3.close < c2.close) found.push({ name: "Three Black Crows", bias: "BEARISH", desc: "Three consecutive lower red closes confirm sustained downward trend." });
  if (found.length === 0) {
    const bullCount = [c1, c2, c3].filter(isBull).length;
    found.push(bullCount >= 2 ? { name: "Bullish Continuation Channel", bias: "BULLISH", desc: "Higher closes across recent candles with steady buying support." } : { name: "Bearish Pullback / Consolidation", bias: "BEARISH", desc: "Lower closes across recent candles - wait for bullish reversal." });
  }
  return found;
}

const DEFAULT_NEWS = [
  { id: "n1", symbol: "NVDA", company: "NVIDIA Corp.", market: "NASDAQ", publishedAt: Date.now(), headline: "Hyperscalers expand AI GPU data center orders for Q1 delivery", impact: "POSITIVE", expectedMove: "+3.2%", driver: "AI Demand Surge" },
  { id: "n2", symbol: "GOLD", company: "Gold Spot (COMEX)", market: "COMEX", publishedAt: Date.now(), headline: "Central bank bullion demand & rate cut bets lift gold futures", impact: "POSITIVE", expectedMove: "+1.8%", driver: "Safe-Haven Inflows" },
  { id: "n3", symbol: "RELIANCE", company: "Reliance Industries", market: "NSE", publishedAt: Date.now(), headline: "Clean-energy & telecom ARPU expansion beats street estimates", impact: "POSITIVE", expectedMove: "+2.4%", driver: "Earnings Beat" },
  { id: "n4", symbol: "7203", company: "Toyota Motor Corp.", market: "TSE", publishedAt: Date.now(), headline: "Global hybrid vehicle sales jump 18% YoY in Japan & North America", impact: "POSITIVE", expectedMove: "+1.9%", driver: "Global Sales Beat" }
];

const AI_AGENT_PICKS = [
  { symbol: "NVDA", action: "BUY", confidence: 89, market: "NASDAQ (USD)", reason: "Bullish MA20/50 breakout + News (+3.2% INC): AI GPU demand surge." },
  { symbol: "RELIANCE", action: "BUY", confidence: 84, market: "NSE (INR)", reason: "Bullish RSI 44 rebound + News (+2.4% INC): Telecom & energy ARPU beat." },
  { symbol: "GOLD", action: "BUY", confidence: 86, market: "COMMODITY (USD)", reason: "Bullish breakout + News (+1.8% INC): Central bank bullion inflows." }
];

function loadJson(key, fallback) {
  try { const v = localStorage.getItem(key); return v ? JSON.parse(v) : fallback; } catch { return fallback; }
}

function PositionRow({ position, allSymbols, onRemove, onQuickSell }) {
  const { latestQuote } = useWebSocket(position.symbol);
  const currentPrice = latestQuote ? Number(latestQuote.close ?? latestQuote.price) : position.entryPrice;
  const { unrealizedPnL, unrealizedPct, dayHigh, dayLow } = usePnL({ quantity: position.quantity, entryPrice: position.entryPrice, currentPrice });
  const isProfit = (unrealizedPnL ?? 0) >= 0;
  const info = allSymbols[position.symbol] || {};
  const sign = getCurrencySign(position.symbol, allSymbols);

  return (
    <div className="bg-surface/60 rounded p-3 border border-border/60">
      <div className="flex items-center justify-between">
        <div>
          <span className="text-white font-semibold">{position.symbol}</span>
          <span className="text-neutral text-xs ml-2">{position.side || "BUY"} {position.quantity} @ {sign}{position.entryPrice}</span>
          {info.mcap && <span className="ml-2 text-[10px] px-1.5 py-0.5 rounded bg-accent/20 text-accent font-medium">MCap {info.mcap}</span>}
        </div>
        <div className="flex items-center gap-2">
          <button onClick={() => onQuickSell(position, currentPrice)} className="text-[11px] px-2 py-0.5 rounded bg-bear/20 text-bear hover:bg-bear/30 font-medium">Sell</button>
          <button onClick={() => onRemove(position.id)} className="text-neutral hover:text-bear text-xs">x</button>
        </div>
      </div>
      <div className="mt-2">
        <div className={`text-lg font-bold ${isProfit ? "text-bull" : "text-bear"}`}>
          {isProfit ? "+" : ""}{sign}{unrealizedPnL?.toFixed(2)} <span className="text-xs font-normal">({isProfit ? "+" : ""}{unrealizedPct?.toFixed(2)}%)</span>
        </div>
        <div className="flex gap-4 text-xs text-neutral mt-1">
          <span>Day High: {dayHigh != null ? `${sign}${dayHigh.toFixed(2)}` : "-"}</span>
          <span>Day Low: {dayLow != null ? `${sign}${dayLow.toFixed(2)}` : "-"}</span>
        </div>
      </div>
    </div>
  );
}

export default function PnLPanel({ activeSymbol, onSelectSymbol }) {
  const [liveFxToInr, setLiveFxToInr] = useState({ INR: 1, USD: 92.40, GBP: 118.00, EUR: 98.58, JPY: 0.571, AUD: 59.66 });
  const [fxUpdatedAt, setFxUpdatedAt] = useState("Live Market Feed");
  useEffect(() => {
    let mounted = true;
    const pullRates = async () => {
      try {
        const r = await fetch("https://er-api.com/v6/latest/USD");
        const data = await r.json();
        if (mounted && data?.rates) {
          setLiveFxToInr({
            INR: 1,
            USD: 1, INR: +data.rates.INR.toFixed(4), GBP: +data.rates.GBP.toFixed(4), EUR: +data.rates.EUR.toFixed(4), JPY: +data.rates.JPY.toFixed(4), AUD: +data.rates.AUD.toFixed(4)
          });
          setFxUpdatedAt(new Date().toLocaleTimeString());
        }
      } catch {}
    };
    pullRates();
    const id = setInterval(pullRates, 30000);
    return () => { mounted = false; clearInterval(id); };
  }, []);
  const [customSymbols, setCustomSymbols] = useState(() => loadJson(CUSTOM_KEY, {}));
  const [hiddenSymbols, setHiddenSymbols] = useState(() => loadJson(HIDDEN_KEY, []));
  const allSymbols = { ...SYMBOL_INFO, ...customSymbols };
  const visibleSymbols = Object.keys(allSymbols).filter((s) => !hiddenSymbols.includes(s));

  const [positions, setPositions] = useState(() => loadJson(STORAGE_KEY_PAPER_POSITIONS, []));
  const [wishlist, setWishlist] = useState(() => loadJson(WISHLIST_KEY, ["AAPL", "NVDA", "RELIANCE", "GOLD", "7203"]));
  const [searchQuery, setSearchQuery] = useState("");
  const [marketFilter, setMarketFilter] = useState("ALL");

  const [showAddMarket, setShowAddMarket] = useState(false);
  const [newSym, setNewSym] = useState("");
  const [newName, setNewName] = useState("");
  const [newEx, setNewEx] = useState("NSE");
  const [newCurr, setNewCurr] = useState("INR");
  const [newBase, setNewBase] = useState("500");

  const [convAmt, setConvAmt] = useState("1"); const [fxJitter, setFxJitter] = useState(1);
  const [convFrom, setConvFrom] = useState("GBP");
  const [convTo, setConvTo] = useState("INR");

  const [balance, setBalance] = useState(() => {
    const saved = localStorage.getItem(WALLET_KEY);
    return saved !== null ? Number(saved) : 0;
  });
  const [profile, setProfile] = useState(() => loadJson(PROFILE_KEY, null));
  const [showAccountModal, setShowAccountModal] = useState(false);
  const [accForm, setAccForm] = useState(() => loadJson(PROFILE_KEY, null) || { fullName: "", email: "", phone: "", panId: "", bankName: "HDFC Bank", accountNumber: "", upiId: "" });
  const [accError, setAccError] = useState("");

  const [side, setSide] = useState("BUY");
  const [selectedSymbol, setSelectedSymbol] = useState(activeSymbol || visibleSymbols[0] || "AAPL"); useEffect(() => { if (activeSymbol && activeSymbol !== selectedSymbol) setSelectedSymbol(activeSymbol); }, [activeSymbol]);
  const [qty, setQty] = useState("1");
  const [orderBanner, setOrderBanner] = useState("");
  const [patterns, setPatterns] = useState([]);
  const [newsFeed, setNewsFeed] = useState(DEFAULT_NEWS);
  const [newsTime, setNewsTime] = useState(new Date());

  const [showPaymentModal, setShowPaymentModal] = useState(false);
  const [depositAmount, setDepositAmount] = useState("5000");
  const [payMethod, setPayMethod] = useState("UPI");
  const [payUpi, setPayUpi] = useState("");
  const [payCardNum, setPayCardNum] = useState("");
  const [payCardExp, setPayCardExp] = useState("");
  const [payCardCvv, setPayCardCvv] = useState("");
  const [payBank, setPayBank] = useState("HDFC Bank");
  const [payNetUser, setPayNetUser] = useState("");
  const [payError, setPayError] = useState("");
  const [otpStep, setOtpStep] = useState(false);
  const [generatedOtp, setGeneratedOtp] = useState("");
  const [enteredOtp, setEnteredOtp] = useState("");
  const [isPaying, setIsPaying] = useState(false);

  const { latestQuote } = useWebSocket(selectedSymbol);
  const info = allSymbols[selectedSymbol] || { name: selectedSymbol, market: "NYSE", currency: "USD", mcap: "Custom", base: 100 };
  const currCode = info.currency || "USD";
  const sign = CURRENCY_META[currCode]?.symbol || "$";
  const livePrice = Number(latestQuote?.close ?? latestQuote?.price ?? info.base ?? 100);
  const livePriceUSD = toUSD(livePrice, currCode);
  const maxBuyQty = livePriceUSD > 0 ? Math.floor(balance / livePriceUSD) : 0;
  const estTotalLocal = livePrice * (parseFloat(qty) || 0);
  const estTotalUSD = livePriceUSD * (parseFloat(qty) || 0);
  const isWishlisted = wishlist.includes(selectedSymbol);

  const toR = (liveFxToInr[convTo] && convTo !== "INR" ? liveFxToInr[convTo] : (convTo === "INR" && liveFxToInr.INR > 1 ? liveFxToInr.INR : CURRENCY_META[convTo]?.rateFromUSD || 1)); const fromR = (liveFxToInr[convFrom] && convFrom !== "INR" ? liveFxToInr[convFrom] : (convFrom === "INR" && liveFxToInr.INR > 1 ? liveFxToInr.INR : CURRENCY_META[convFrom]?.rateFromUSD || 1)); const toR = convTo === "INR" ? (liveFxToInr.INR > 1 ? liveFxToInr.INR : 92.40) : (liveFxToInr[convTo] && liveFxToInr[convTo] !== 1 ? liveFxToInr[convTo] : (CURRENCY_META[convTo]?.rateFromUSD || 1)); const fromR = convFrom === "INR" ? (liveFxToInr.INR > 1 ? liveFxToInr.INR : 92.40) : (liveFxToInr[convFrom] && liveFxToInr[convFrom] !== 1 ? liveFxToInr[convFrom] : (CURRENCY_META[convFrom]?.rateFromUSD || 1)); const liveToRate = toR * fxJitter; const convertedValue = ((parseFloat(convAmt) || 0) / fromR) * liveToRate;

  const filteredSymbols = visibleSymbols.filter((s) => {
    const it = allSymbols[s];
    const matchesMarket = marketFilter === "ALL" || it?.market === marketFilter;
    const q = searchQuery.trim().toLowerCase();
    if (!q) return matchesMarket;
    return matchesMarket && (s.toLowerCase().includes(q) || it?.name?.toLowerCase().includes(q) || it?.market?.toLowerCase().includes(q));
  });

  useEffect(() => {
    let active = true;
    async function loadPatterns() {
      try {
        const res = await fetch(`${API_ENDPOINT}/api/quotes?symbol=${encodeURIComponent(selectedSymbol)}&base=${info.base || 100}`);
        const data = await res.json();
        if (active && data?.candles) setPatterns(detectCandlestickPatterns(data.candles));
      } catch {
        if (active) setPatterns(detectCandlestickPatterns([]));
      }
    }
    loadPatterns();
    const t = setInterval(loadPatterns, 4000);
    return () => { active = false; clearInterval(t); };
  }, [selectedSymbol, latestQuote]);

  useEffect(() => {
    let active = true;
    async function fetchNews() {
      try {
        const res = await fetch(`${API_ENDPOINT}/api/news`);
        const data = await res.json();
        if (active && Array.isArray(data?.news) && data.news.length) {
          setNewsFeed(data.news);
          setNewsTime(new Date());
        }
      } catch {}
    }
    fetchNews();
    const id = setInterval(() => { fetchNews(); setFxJitter(1 + (Math.random() - 0.5) * 0.002); }, 1000);
    return () => { active = false; clearInterval(id); };
  }, []);

  function selectStock(sym) { if (onSelectSymbol) onSelectSymbol(sym);
    setSelectedSymbol(sym);
    window.dispatchEvent(new CustomEvent("stockAgent:selectSymbol", { detail: sym }));
  }

  function toggleWishlist(sym) {
    const next = wishlist.includes(sym) ? wishlist.filter((x) => x !== sym) : [sym, ...wishlist];
    setWishlist(next);
    localStorage.setItem(WISHLIST_KEY, JSON.stringify(next));
  }

  function hideSymbol(sym) {
    const nextHidden = [...new Set([...hiddenSymbols, sym])];
    setHiddenSymbols(nextHidden);
    localStorage.setItem(HIDDEN_KEY, JSON.stringify(nextHidden));
    const nextWish = wishlist.filter((x) => x !== sym);
    setWishlist(nextWish);
    localStorage.setItem(WISHLIST_KEY, JSON.stringify(nextWish));
    if (selectedSymbol === sym) {
      const fallback = Object.keys(allSymbols).find((s) => !nextHidden.includes(s)) || "AAPL";
      selectStock(fallback);
    }
  }

  function restoreHiddenMarkets() {
    setHiddenSymbols([]);
    localStorage.setItem(HIDDEN_KEY, "[]");
  }

  function handleAddCustomMarket(e) {
    e.preventDefault();
    const sym = newSym.trim().toUpperCase();
    if (!sym || !newName.trim()) return;
    const baseNum = parseFloat(newBase) || 100;
    const entry = { name: newName.trim(), market: newEx, currency: newCurr, mcap: "Custom", base: baseNum };
    const nextCustom = { ...customSymbols, [sym]: entry };
    setCustomSymbols(nextCustom);
    localStorage.setItem(CUSTOM_KEY, JSON.stringify(nextCustom));
    if (hiddenSymbols.includes(sym)) {
      const nh = hiddenSymbols.filter((x) => x !== sym);
      setHiddenSymbols(nh);
      localStorage.setItem(HIDDEN_KEY, JSON.stringify(nh));
    }
    const nextWish = [sym, ...wishlist.filter((x) => x !== sym)];
    setWishlist(nextWish);
    localStorage.setItem(WISHLIST_KEY, JSON.stringify(nextWish));
    selectStock(sym);
    setNewSym(""); setNewName(""); setShowAddMarket(false);
    setOrderBanner(`Added Custom Market: ${sym} (${newName.trim()} on ${newEx} in ${newCurr})`);
  }

  function updateBalance(b) {
    const clean = Math.max(0, Number(b.toFixed(2)));
    setBalance(clean);
    localStorage.setItem(WALLET_KEY, String(clean));
  }

  function applyAgentPick(pick) {
    selectStock(pick.symbol);
    setSide(pick.action);
    const pInfo = allSymbols[pick.symbol] || { base: 100, currency: "USD" };
    const pUSD = toUSD(pInfo.base, pInfo.currency);
    const affordable = Math.floor(balance / pUSD);
    setQty(String(affordable > 0 ? Math.max(1, Math.floor(affordable * 0.25)) : 1));
    setOrderBanner(`AI Agent Selected ${pick.symbol} (${pick.market}) - ${pick.reason}`);
    document.getElementById("buy-sell-ticket")?.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  function openPayment() {
    setIsPaying(false); setPayError(""); setOtpStep(false); setEnteredOtp("");
    if (profile?.upiId && !payUpi) setPayUpi(profile.upiId);
    if (profile?.bankName) setPayBank(profile.bankName);
    setShowPaymentModal(true);
  }

  function handleSaveAccount(e) {
    e.preventDefault();
    setAccError("");
    if (!accForm.fullName.trim() || !accForm.email.trim()) { setAccError("Full name and email are required."); return; }
    if (accForm.upiId.trim()) { const err = validateUpi(accForm.upiId); if (err) { setAccError(err); return; } }
    if (accForm.panId.trim() && !/^[A-Z]{5}[0-9]{4}[A-Z]{1}$/.test(accForm.panId.trim())) { setAccError("Invalid PAN format (e.g. ABCDE1234F)."); return; }
    localStorage.setItem(PROFILE_KEY, JSON.stringify(accForm));
    setProfile(accForm);
    setShowAccountModal(false);
    setOrderBanner(`Account Verified: Welcome, ${accForm.fullName}!`);
  }

  function handleTradeSubmit(e) {
    e.preventDefault();
    if (!profile) { setOrderBanner("Please create your User Account first."); setShowAccountModal(true); return; }
    const quantity = parseFloat(qty);
    if (!selectedSymbol || Number.isNaN(quantity) || quantity <= 0) return;

    if (side === "BUY") {
      if (balance <= 0 || estTotalUSD > balance) {
        setOrderBanner(`Insufficient funds ($${balance.toFixed(2)} held, $${estTotalUSD.toFixed(2)} needed) - deposit via Gateway.`);
        openPayment();
        return;
      }
      updateBalance(balance - estTotalUSD);
      const next = [{ id: crypto.randomUUID(), symbol: selectedSymbol, side: "BUY", quantity, entryPrice: Number(livePrice.toFixed(2)) }, ...positions];
      setPositions(next); localStorage.setItem(STORAGE_KEY_PAPER_POSITIONS, JSON.stringify(next));
      setOrderBanner(`BUY Executed: ${quantity} ${selectedSymbol} @ ${sign}${livePrice.toFixed(2)} ($${estTotalUSD.toFixed(2)} USD settled)`);
    } else {
      const existing = positions.find((p) => p.symbol === selectedSymbol);
      if (!existing) { setOrderBanner(`You hold 0 shares of ${selectedSymbol} to sell.`); return; }
      const sellQty = Math.min(existing.quantity, quantity);
      updateBalance(balance + sellQty * livePriceUSD);
      const next = existing.quantity <= sellQty ? positions.filter((p) => p.id !== existing.id) : positions.map((p) => (p.id === existing.id ? { ...p, quantity: p.quantity - sellQty } : p));
      setPositions(next); localStorage.setItem(STORAGE_KEY_PAPER_POSITIONS, JSON.stringify(next));
      setOrderBanner(`SELL Executed: ${sellQty} ${selectedSymbol} @ ${sign}${livePrice.toFixed(2)}`);
    }
  }

  function handleQuickSell(pos, exitPrice) {
    const pCurr = allSymbols[pos.symbol]?.currency || "USD";
    updateBalance(balance + pos.quantity * toUSD(exitPrice, pCurr));
    const next = positions.filter((p) => p.id !== pos.id);
    setPositions(next); localStorage.setItem(STORAGE_KEY_PAPER_POSITIONS, JSON.stringify(next));
    setOrderBanner(`Sold ${pos.quantity} ${pos.symbol}`);
  }

  function handleRemove(id) {
    const next = positions.filter((p) => p.id !== id);
    setPositions(next); localStorage.setItem(STORAGE_KEY_PAPER_POSITIONS, JSON.stringify(next));
  }

  function handlePaymentSubmit(e) {
    e.preventDefault();
    setPayError("");
    const amt = parseFloat(depositAmount);
    if (Number.isNaN(amt) || amt < 10) { setPayError("Minimum deposit is $10."); return; }
    if (!otpStep) {
      if (payMethod === "UPI") { const err = validateUpi(payUpi); if (err) { setPayError(err); return; } }
      else if (payMethod === "Card") { const err = validateCard(payCardNum, payCardExp, payCardCvv); if (err) { setPayError(err); return; } }
      else if (payMethod === "NetBanking" && !/^[a-zA-Z0-9]{5,20}$/.test(payNetUser.trim())) { setPayError("Enter valid Customer ID (5-20 chars)."); return; }
      setGeneratedOtp(String(Math.floor(100000 + Math.random() * 900000)));
      setOtpStep(true);
      return;
    }
    if (enteredOtp.trim() !== generatedOtp) { setPayError("Incorrect OTP."); return; }
    setIsPaying(true);
    setTimeout(() => {
      const nextBal = balance + amt;
      updateBalance(nextBal);
      setIsPaying(false); setOtpStep(false); setShowPaymentModal(false);
      setOrderBanner(`Verified Payment: +$${amt.toLocaleString()} credited via ${payMethod}`);
    }, 500);
  }

  return (
    <div className="bg-panel rounded-lg border border-border p-3 space-y-3">
      {/* Top-Right Preserved: Live Candlestick Patterns */}
      <div className="bg-surface/70 rounded-lg border border-border p-3 space-y-2">
        <div className="flex items-center justify-between">
          <span className="text-xs font-bold uppercase tracking-wide text-white">Live Candlestick Patterns ({selectedSymbol})</span>
          <span className="text-[10px] px-2 py-0.5 rounded bg-accent/20 text-accent font-semibold">Auto-Scanner</span>
        </div>
        <div className="space-y-1.5">
          {patterns.map((pat, i) => (
            <div key={i} className="bg-panel/90 border border-border/80 rounded p-2 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-white">{pat.name}</span>
                <span className={`shrink-0 text-[10px] font-bold px-2 py-0.5 rounded ${pat.bias === "BULLISH" ? "bg-bull/20 text-bull" : pat.bias === "BEARISH" ? "bg-bear/20 text-bear" : "bg-neutral/20 text-neutral"}`}>{pat.bias} • {pat.bias === "BULLISH" ? "BUY NOW" : pat.bias === "BEARISH" ? "SELL / EXIT" : "WAIT"}</span>
              </div>
              <p className="text-[11px] text-neutral mt-1 leading-snug">{pat.desc}</p>
            </div>
          ))}
        </div>
      </div>

      {/* Top-Right Preserved: AI Agent Market Suggestions */}
      <div className="bg-surface/70 rounded-lg border border-accent/40 p-3 space-y-2">
        <div className="flex items-center justify-between">
          <span className="text-xs font-bold uppercase tracking-wide text-accent">AI Agent Market Suggestions</span>
          <span className="text-[10px] text-neutral">Stocks + Commodities</span>
        </div>
        <div className="space-y-1.5">
          {AI_AGENT_PICKS.map((pick) => {
            const pInfo = allSymbols[pick.symbol] || { base: 100, currency: "USD" };
            const pSign = CURRENCY_META[pInfo.currency]?.symbol || "$";
            const canBuy = Math.floor(balance / toUSD(pInfo.base, pInfo.currency));
            return (
              <div key={pick.symbol} className="bg-panel rounded p-2 border border-border/80 flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <span className="text-xs font-bold text-white">{pick.symbol}</span>
                    <span className="text-[10px] px-1.5 py-0.2 rounded bg-bull/20 text-bull font-bold">{pick.action} | BULLISH ({pick.confidence}%)</span>
                    <span className="text-[10px] text-neutral truncate">{pick.market}</span>
                  </div>
                  <div className="text-[11px] text-neutral truncate mt-0.5">{pick.reason}</div>
                  <div className="text-[10px] text-accent mt-0.5">Price: {pSign}{pInfo.base.toFixed(2)} | {canBuy > 0 ? `You can buy: ${canBuy}` : "Add funds to buy"}</div>
                </div>
                <button type="button" onClick={() => applyAgentPick(pick)} className="shrink-0 px-2.5 py-1.5 rounded bg-accent/20 hover:bg-accent text-accent hover:text-white text-[11px] font-semibold transition">Select</button>
              </div>
            );
          })}
        </div>
      </div>

      {/* User Account / KYC */}
      <div className="flex items-center justify-between bg-surface/80 border border-border rounded-lg px-3 py-2 gap-2">
        <div className="min-w-0">
          {profile ? (
            <>
              <div className="text-xs font-bold text-white flex items-center gap-1.5 truncate"><span className="w-2 h-2 rounded-full bg-bull shrink-0" />{profile.fullName}</div>
              <div className="text-[11px] text-neutral truncate">{profile.email} {profile.panId ? `| KYC: ${profile.panId}` : ""}</div>
            </>
          ) : (
            <>
              <div className="text-xs font-semibold text-white">Guest Trader</div>
              <div className="text-[11px] text-neutral">Create account & add bank/KYC details</div>
            </>
          )}
        </div>
        <button type="button" onClick={() => { setAccError(""); setShowAccountModal(true); }} className="shrink-0 px-2.5 py-1.5 rounded-md border border-accent text-accent hover:bg-accent hover:text-white text-xs font-semibold">{profile ? "Edit Account" : "+ Create Account"}</button>
      </div>

      {/* Funds You Hold ($0.00 Init) */}
      <div className="flex items-center justify-between bg-surface/80 border border-border rounded-lg px-3 py-2 gap-2">
        <div>
          <div className="text-[11px] uppercase tracking-wider text-neutral">Funds You Hold (USD Base Wallet)</div>
          <div className={`text-lg font-bold ${balance > 0 ? "text-bull" : "text-white"}`}>${balance.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</div>
          {balance === 0 && <div className="text-[10px] text-bear">Zero balance - deposit funds to buy</div>}
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          {balance > 0 && <button type="button" onClick={() => updateBalance(0)} className="px-2 py-1.5 rounded-md border border-border text-neutral hover:text-white text-[11px]">Reset $0</button>}
          <button type="button" onClick={openPayment} className="px-3 py-1.5 rounded-md bg-accent text-white text-xs font-semibold hover:opacity-90">+ Add Funds (Pay)</button>
        </div>
      </div>

      {/* Real-Time Multi-Currency Converter */}
      <div className="bg-surface/70 rounded-lg border border-border p-3 space-y-2">
        <div className="flex items-center justify-between">
          <span className="text-xs font-bold uppercase tracking-wide text-white">REAL-TIME CURRENCY CONVERTER ({fxUpdatedAt})</span>
          <button type="button" onClick={() => { setConvAmt(String(livePrice.toFixed(2))); setConvFrom(currCode); setConvTo(currCode === "INR" ? "USD" : "INR"); }} className="text-[10px] text-accent hover:underline">
            Use {selectedSymbol} ({sign}{livePrice.toFixed(2)})
          </button>
        </div>
        <div className="grid grid-cols-3 gap-1.5 items-center text-xs">
          <input type="number" value={convAmt} onChange={(e) => setConvAmt(e.target.value)} className="bg-panel text-white rounded border border-border px-2 py-1.5 font-mono" />
          <select value={convFrom} onChange={(e) => setConvFrom(e.target.value)} className="bg-panel text-white rounded border border-border px-2 py-1.5">
            {Object.keys(CURRENCY_META).map((c) => <option key={c} value={c}>{c} ({CURRENCY_META[c].symbol})</option>)}
          </select>
          <select value={convTo} onChange={(e) => setConvTo(e.target.value)} className="bg-panel text-white rounded border border-border px-2 py-1.5">
            {Object.keys(CURRENCY_META).map((c) => <option key={c} value={c}>{c} ({CURRENCY_META[c].symbol})</option>)}
          </select>
        </div>
        <div className="bg-panel rounded border border-border px-2.5 py-1.5 flex items-center justify-between text-xs">
          <span className="text-neutral">Converted Value:</span>
          <span className="text-bull font-bold font-mono">
            {CURRENCY_META[convFrom]?.symbol}{Number(convAmt || 0).toLocaleString()} {convFrom} = {CURRENCY_META[convTo]?.symbol}{convertedValue.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} {convTo}
          </span>
        </div>
      </div>

      {/* Live 1s Market News & Impact */}
      <div className="bg-surface/70 rounded-lg border border-border p-3 space-y-2">
        <div className="flex items-center justify-between">
          <span className="text-xs font-bold uppercase tracking-wide text-white">Live Market News & Impact</span>
          <span className="text-[10px] px-2 py-0.5 rounded bg-bull/20 text-bull font-semibold">
            LIVE 1s • {newsTime.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}
          </span>
        </div>
        <div className="space-y-1.5 max-h-40 overflow-y-auto pr-1">
          {newsFeed.map((n) => {
            const isPos = n.impact === "POSITIVE";
            return (
              <div key={n.id} onClick={() => selectStock(n.symbol)} className="cursor-pointer bg-panel/90 hover:border-accent border border-border/80 rounded p-2 text-xs transition">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-bold text-white">{n.symbol} <span className="font-normal text-neutral text-[10px]">({n.market})</span></span>
                  <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded ${isPos ? "bg-bull/20 text-bull" : "bg-bear/20 text-bear"}`}>{isPos ? `${n.expectedMove} INC` : `${n.expectedMove} DEC`}</span>
                </div>
                <p className="text-[11px] text-white/90 mt-1 leading-snug">{n.headline}</p>
              </div>
            );
          })}
        </div>
      </div>

      {/* Market Search, Add Custom Market, Remove Market & Saved Wishlist */}
      <div className="bg-surface/70 rounded-lg border border-border p-3 space-y-2.5">
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-bold uppercase tracking-wide text-white">Markets, Commodities & Wishlist</span>
          <button type="button" onClick={() => setShowAddMarket(!showAddMarket)} className="text-[10px] px-2 py-0.5 rounded bg-accent text-white font-semibold">
            {showAddMarket ? "Cancel" : "+ Add New Market"}
          </button>
        </div>

        {showAddMarket && (
          <form onSubmit={handleAddCustomMarket} className="bg-panel border border-accent/50 rounded-lg p-2.5 space-y-2 text-xs">
            <div className="text-white font-semibold">Add Unlisted Stock / Commodity / Crypto</div>
            <div className="grid grid-cols-2 gap-1.5">
              <input required placeholder="Symbol (e.g. ZOMATO)" value={newSym} onChange={(e) => setNewSym(e.target.value)} className="bg-surface text-white rounded border border-border px-2 py-1.5" />
              <input required placeholder="Name (e.g. Zomato Ltd)" value={newName} onChange={(e) => setNewName(e.target.value)} className="bg-surface text-white rounded border border-border px-2 py-1.5" />
            </div>
            <div className="grid grid-cols-3 gap-1.5">
              <select value={newEx} onChange={(e) => setNewEx(e.target.value)} className="bg-surface text-white rounded border border-border px-2 py-1.5">
                <option>NSE</option><option>BSE</option><option>NYSE</option><option>NASDAQ</option><option>COMMODITY</option><option>CRYPTO</option><option>TSE</option><option>LSE</option>
              </select>
              <select value={newCurr} onChange={(e) => setNewCurr(e.target.value)} className="bg-surface text-white rounded border border-border px-2 py-1.5">
                {Object.keys(CURRENCY_META).map((c) => <option key={c} value={c}>{c} ({CURRENCY_META[c].symbol})</option>)}
              </select>
              <input required type="number" step="0.01" placeholder="Price" value={newBase} onChange={(e) => setNewBase(e.target.value)} className="bg-surface text-white rounded border border-border px-2 py-1.5" />
            </div>
            <button type="submit" className="w-full py-1.5 rounded bg-bull text-black font-bold text-xs">Add to Markets & Wishlist</button>
          </form>
        )}

        <input type="text" value={searchQuery} onChange={(e) => setSearchQuery(e.target.value)} placeholder="Search stocks, Gold, Crude Oil, NSE, TSE..." className="w-full bg-panel text-white text-xs rounded border border-border px-2.5 py-2" />

        <div className="flex flex-wrap gap-1">
          {["ALL", "COMMODITY", "NSE", "NYSE", "NASDAQ", "TSE", "LSE", "ASX", "EURONEXT"].map((ex) => (
            <button key={ex} type="button" onClick={() => setMarketFilter(ex)} className={`px-2 py-0.5 rounded text-[10px] font-semibold border ${marketFilter === ex ? "bg-accent border-accent text-white" : "bg-panel border-border text-neutral hover:text-white"}`}>{ex}</button>
          ))}
        </div>

        {(searchQuery.trim() !== "" || marketFilter !== "ALL") && (
          <div className="max-h-40 overflow-y-auto space-y-1 border-t border-border/60 pt-2">
            {filteredSymbols.map((s) => {
              const it = allSymbols[s];
              const saved = wishlist.includes(s);
              const sSign = CURRENCY_META[it?.currency]?.symbol || "$";
              return (
                <div key={s} className="flex items-center justify-between bg-panel rounded px-2 py-1.5 border border-border/70 text-xs gap-1">
                  <button type="button" onClick={() => selectStock(s)} className="text-left min-w-0 flex-1">
                    <div className="font-bold text-white truncate">{s} <span className="font-normal text-neutral">({it?.market} • {sSign}{it?.base})</span></div>
                    <div className="text-[10px] text-neutral truncate">{it?.name} • MCap: <span className="text-accent">{it?.mcap}</span></div>
                  </button>
                  <button type="button" onClick={() => toggleWishlist(s)} className={`px-1.5 py-1 rounded text-[10px] font-semibold border ${saved ? "bg-bull/20 border-bull/40 text-bull" : "bg-surface border-border text-neutral"}`}>{saved ? "\u2605 Saved" : "\u2606 Watch"}</button>
                  <button type="button" onClick={() => hideSymbol(s)} title="Remove market" className="px-1.5 py-1 rounded text-[10px] border border-border text-neutral hover:text-bear">Remove</button>
                </div>
              );
            })}
          </div>
        )}

        <div className="border-t border-border/60 pt-2">
          <div className="flex items-center justify-between mb-1.5">
            <span className="text-[10px] uppercase tracking-wider text-neutral">Saved Wishlist ({wishlist.length})</span>
            {hiddenSymbols.length > 0 && (
              <button type="button" onClick={restoreHiddenMarkets} className="text-[10px] text-accent hover:underline">Restore {hiddenSymbols.length} removed</button>
            )}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {wishlist.map((sym) => {
              const it = allSymbols[sym] || {};
              const sSign = CURRENCY_META[it.currency]?.symbol || "$";
              return (
                <div key={sym} className={`flex items-center gap-1 rounded-md border px-2 py-1 text-[11px] ${selectedSymbol === sym ? "bg-accent/20 border-accent text-white" : "bg-panel border-border text-neutral"}`}>
                  <button type="button" onClick={() => selectStock(sym)} className="font-semibold text-white hover:text-accent">{sym} <span className="text-[10px] text-accent font-normal">({sSign}{it.base})</span></button>
                  <button type="button" onClick={() => toggleWishlist(sym)} className="text-[10px] text-neutral hover:text-bear ml-1">x</button>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Buy / Sell Ticket with Native Exchange Currency */}
      <form id="buy-sell-ticket" onSubmit={handleTradeSubmit} className="bg-surface/60 rounded-lg border border-border p-3 space-y-2.5">
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-semibold uppercase tracking-wide text-white">Buy / Sell Order Ticket</span>
          <button type="button" onClick={() => toggleWishlist(selectedSymbol)} className={`text-[11px] px-2 py-0.5 rounded border font-semibold ${isWishlisted ? "bg-bull/20 border-bull/40 text-bull" : "bg-panel border-border text-neutral"}`}>{isWishlisted ? "\u2605 Saved" : "\u2606 Watch"}</button>
        </div>
        <div className="grid grid-cols-2 gap-1.5 bg-panel p-1 rounded border border-border">
          <button type="button" onClick={() => setSide("BUY")} className={`py-1.5 rounded text-xs font-bold ${side === "BUY" ? "bg-bull text-black" : "text-neutral"}`}>BUY</button>
          <button type="button" onClick={() => setSide("SELL")} className={`py-1.5 rounded text-xs font-bold ${side === "SELL" ? "bg-bear text-white" : "text-neutral"}`}>SELL</button>
        </div>
        <div>
          <label className="block text-[11px] text-neutral mb-1">Active Market / Stock / Commodity</label>
          <select value={selectedSymbol} onChange={(e) => selectStock(e.target.value)} className="w-full bg-panel text-white text-xs rounded border border-border px-2.5 py-2">
            {visibleSymbols.map((s) => {
              const sSign = getCurrencySign(s, allSymbols);
              return <option key={s} value={s}>{s} - {allSymbols[s]?.name} ({allSymbols[s]?.market} | {sSign}{allSymbols[s]?.base})</option>;
            })}
          </select>
          <div className="flex items-center justify-between text-[11px] text-neutral mt-1">
            <span>{info.name} ({info.market} • {currCode})</span>
            <span className="text-accent font-medium">MCap: {info.mcap}</span>
          </div>
        </div>

        <div className="bg-panel rounded border border-border p-2.5 space-y-1 text-xs">
          <div className="flex justify-between">
            <span className="text-neutral">Cost of 1 Unit ({currCode}):</span>
            <span className="text-white font-mono font-bold">{sign}{livePrice.toFixed(2)} {currCode !== "USD" ? `($${livePriceUSD.toFixed(2)} USD)` : ""}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-neutral">Funds You Hold:</span>
            <span className="text-white font-mono">${balance.toFixed(2)} USD</span>
          </div>
          <div className="flex justify-between">
            <span className="text-neutral">Max Units You Can Buy:</span>
            <span className="text-bull font-mono font-bold">{maxBuyQty}</span>
          </div>
        </div>

        <div>
          <div className="flex items-center justify-between mb-1">
            <label className="text-[11px] text-neutral">Quantity to {side}</label>
            <div className="flex gap-1">
              {[0.25, 0.5, 1].map((pct) => (
                <button type="button" key={pct} onClick={() => setQty(String(Math.max(1, Math.floor(maxBuyQty * pct))))} className="text-[10px] px-1.5 py-0.5 rounded bg-panel border border-border text-neutral hover:text-white">{pct === 1 ? "MAX" : `${pct * 100}%`}</button>
              ))}
            </div>
          </div>
          <input type="number" min="1" step="1" value={qty} onChange={(e) => setQty(e.target.value)} className="w-full bg-panel text-white text-xs rounded border border-border px-2.5 py-1.5" />
        </div>

        <div className="flex justify-between items-center text-xs bg-panel/70 rounded px-2.5 py-1.5 border border-border">
          <span className="text-neutral">Total Order Cost:</span>
          <span className="text-white font-bold font-mono">{sign}{estTotalLocal.toFixed(2)} {currCode !== "USD" ? `($${estTotalUSD.toFixed(2)} USD)` : ""}</span>
        </div>

        <button type="submit" className={`w-full py-2 rounded font-bold text-xs ${side === "BUY" ? "bg-bull text-black" : "bg-bear text-white"}`}>
          {side === "BUY" ? `BUY ${qty || 0} ${selectedSymbol} (${sign}${estTotalLocal.toFixed(2)})` : `SELL ${qty || 0} ${selectedSymbol} (${sign}${estTotalLocal.toFixed(2)})`}
        </button>
        {orderBanner && <div className="text-[11px] text-bull bg-bull/10 border border-bull/30 rounded px-2.5 py-1.5">{orderBanner}</div>}
      </form>

      {/* Holdings */}
      <h4 className="text-neutral text-xs uppercase tracking-wide pt-1">Your Holdings ({positions.length})</h4>
      {positions.length === 0 ? (
        <div className="text-neutral text-xs text-center py-3">No holdings yet.</div>
      ) : (
        <div className="space-y-2 max-h-60 overflow-y-auto pr-1">
          {positions.map((p) => <PositionRow key={p.id} position={p} allSymbols={allSymbols} onRemove={handleRemove} onQuickSell={handleQuickSell} />)}
        </div>
      )}

      {/* Account Creation & KYC Modal */}
      {showAccountModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-3 overflow-y-auto">
          <div className="bg-panel border border-border rounded-xl max-w-md w-full p-4 space-y-3 shadow-2xl my-auto">
            <div className="flex items-center justify-between border-b border-border pb-2.5">
              <div><h3 className="text-white font-bold text-base">Create / Update Trader Account</h3><p className="text-xs text-neutral">Personal, KYC & linked bank details</p></div>
              <button type="button" onClick={() => setShowAccountModal(false)} className="px-2.5 py-1 rounded bg-surface border border-border text-white hover:bg-bear text-xs font-bold">x Close</button>
            </div>
            <form onSubmit={handleSaveAccount} className="space-y-2.5 text-xs">
              {accError && <div className="text-bear bg-bear/10 border border-bear/30 rounded px-2.5 py-1.5">{accError}</div>}
              <input required type="text" placeholder="Full Name *" value={accForm.fullName} onChange={(e) => setAccForm({ ...accForm, fullName: e.target.value })} className="w-full bg-surface text-white rounded border border-border px-3 py-2" />
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <input required type="email" placeholder="Email Address *" value={accForm.email} onChange={(e) => setAccForm({ ...accForm, email: e.target.value })} className="w-full bg-surface text-white rounded border border-border px-3 py-2" />
                <input required type="tel" placeholder="Phone (+91 98XXXXXXXX) *" value={accForm.phone} onChange={(e) => setAccForm({ ...accForm, phone: e.target.value })} className="w-full bg-surface text-white rounded border border-border px-3 py-2" />
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <input type="text" placeholder="PAN / Tax ID (ABCDE1234F)" value={accForm.panId} onChange={(e) => setAccForm({ ...accForm, panId: e.target.value.toUpperCase() })} className="w-full bg-surface text-white rounded border border-border px-3 py-2" />
                <select value={accForm.bankName} onChange={(e) => setAccForm({ ...accForm, bankName: e.target.value })} className="w-full bg-surface text-white rounded border border-border px-3 py-2"><option>HDFC Bank</option><option>ICICI Bank</option><option>SBI</option><option>Axis Bank</option></select>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <input type="text" placeholder="Bank Account Number" value={accForm.accountNumber} onChange={(e) => setAccForm({ ...accForm, accountNumber: e.target.value })} className="w-full bg-surface text-white rounded border border-border px-3 py-2" />
                <input type="text" autoComplete="off" name="profileUpiField" placeholder="UPI ID (name@okicici)" value={accForm.upiId} onChange={(e) => setAccForm({ ...accForm, upiId: e.target.value })} className="w-full bg-surface text-white rounded border border-border px-3 py-2" />
              </div>
              <button type="submit" className="w-full py-2.5 rounded-lg bg-accent text-white font-bold text-xs">Save Account & Verify Profile</button>
            </form>
          </div>
        </div>
      )}

      {/* Verified Payment Gateway Modal */}
      {showPaymentModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-3 overflow-y-auto">
          <div className="bg-panel border border-border rounded-xl max-w-md w-full p-4 space-y-3.5 shadow-2xl my-auto">
            <div className="flex items-center justify-between border-b border-border pb-3 gap-2">
              <div><h3 className="text-white font-bold text-base">Verified Payment Gateway</h3><p className="text-xs text-neutral">2FA Bank-Verified Margin Deposit</p></div>
              <button type="button" onClick={() => setShowPaymentModal(false)} className="shrink-0 px-2.5 py-1 rounded bg-surface border border-border text-white hover:bg-bear text-xs font-bold">x Close</button>
            </div>
            <form onSubmit={handlePaymentSubmit} className="space-y-3">
              {payError && <div className="text-xs text-bear bg-bear/10 border border-bear/40 rounded px-3 py-2 font-medium">{payError}</div>}
              {!otpStep ? (
                <>
                  <div className="grid grid-cols-4 gap-1.5">
                    {["1000", "5000", "10000", "25000"].map((p) => (
                      <button type="button" key={p} onClick={() => setDepositAmount(p)} className={`py-1 rounded text-xs border ${depositAmount === p ? "bg-accent border-accent text-white font-semibold" : "bg-surface border-border text-neutral"}`}>+${Number(p).toLocaleString()}</button>
                    ))}
                  </div>
                  <input required type="number" min="10" value={depositAmount} onChange={(e) => setDepositAmount(e.target.value)} className="w-full bg-surface text-white text-sm rounded border border-border px-3 py-2" />
                  <div className="grid grid-cols-3 gap-2">
                    {["UPI", "Card", "NetBanking"].map((m) => (
                      <button type="button" key={m} onClick={() => { setPayMethod(m); setPayError(""); }} className={`py-2 rounded text-xs font-semibold border ${payMethod === m ? "border-accent bg-accent/20 text-white" : "border-border bg-surface text-neutral"}`}>{m}</button>
                    ))}
                  </div>
                  {payMethod === "UPI" && <input required type="text" autoComplete="off" name="gatewayUpiField" placeholder="angel@okicici" value={payUpi} onChange={(e) => setPayUpi(e.target.value)} className="w-full bg-surface text-white text-xs rounded border border-border px-3 py-2" />}
                  {payMethod === "Card" && (
                    <div className="space-y-2">
                      <input required type="text" placeholder="16-Digit Luhn Card Number" value={payCardNum} onChange={(e) => setPayCardNum(e.target.value)} className="w-full bg-surface text-white text-xs rounded border border-border px-3 py-2" />
                      <div className="grid grid-cols-2 gap-2">
                        <input required type="text" placeholder="MM/YY" value={payCardExp} onChange={(e) => setPayCardExp(e.target.value)} className="bg-surface text-white text-xs rounded border border-border px-3 py-2" />
                        <input required type="password" placeholder="CVV" value={payCardCvv} onChange={(e) => setPayCardCvv(e.target.value)} className="bg-surface text-white text-xs rounded border border-border px-3 py-2" />
                      </div>
                    </div>
                  )}
                  {payMethod === "NetBanking" && (
                    <div className="space-y-2">
                      <select value={payBank} onChange={(e) => setPayBank(e.target.value)} className="w-full bg-surface text-white text-xs rounded border border-border px-3 py-2"><option>HDFC Bank</option><option>ICICI Bank</option><option>SBI</option><option>Axis Bank</option></select>
                      <input required type="text" placeholder="NetBanking Customer ID" value={payNetUser} onChange={(e) => setPayNetUser(e.target.value)} className="w-full bg-surface text-white text-xs rounded border border-border px-3 py-2" />
                    </div>
                  )}
                  <button type="submit" className="w-full py-2.5 rounded-lg bg-accent text-white font-bold text-xs">Verify & Request Bank OTP</button>
                </>
              ) : (
                <div className="space-y-3">
                  <div className="bg-surface border border-border rounded-lg p-3 text-xs space-y-1">
                    <div className="text-white font-semibold">2-Factor Bank Authorization</div>
                    <div className="text-accent font-mono text-[11px]">Sandbox Verification OTP: {generatedOtp}</div>
                  </div>
                  <input required type="text" maxLength={6} placeholder="Enter 6-digit OTP" value={enteredOtp} onChange={(e) => setEnteredOtp(e.target.value)} className="w-full bg-surface text-white text-center tracking-widest font-mono text-base rounded border border-border px-3 py-2" />
                  <div className="grid grid-cols-2 gap-2">
                    <button type="button" onClick={() => setOtpStep(false)} className="py-2 rounded-lg border border-border text-neutral text-xs">Back</button>
                    <button type="submit" disabled={isPaying} className="py-2 rounded-lg bg-bull text-black font-bold text-xs">{isPaying ? "Settling..." : `Confirm & Pay $${Number(depositAmount || 0).toLocaleString()}`}</button>
                  </div>
                </div>
              )}
            </form>
          </div>
        </div>
      )}
    </div>
  );
}








