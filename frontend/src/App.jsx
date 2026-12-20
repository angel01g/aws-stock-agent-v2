// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/App.jsx
// -----------------------
// LAYER 5 UPDATE: wraps the app in AuthProvider (Cognito/Amplify) and
// the real OrderTicketProvider (replacing Layer 3's inline no-op
// stub). Adds KillSwitchButton to the header, OrderTicket + OrderHistory
// to the right column, and an admin-only /audit route.
//
// Still using the Layer 4 hand-rolled hash router (no react-router-dom
// added) - /audit follows the same pattern as /backtest.
//
// ⚠️ DESIGN CONFLICT FLAG: Amplify's <Authenticator> (inside
// AuthProvider, from components/AuthProvider.jsx) gates ALL of its
// children behind sign-in by design - there is no "render some children
// publicly, gate others" mode built into it. But Layer 3/4 explicitly
// wanted the dashboard and backtest pages to be PUBLIC/unauthenticated
// ("Layer 3 frontend is unauthenticated... Cognito auth comes in Layer
// 5 with the order ticket"). Wrapping all of AppContent in AuthProvider
// as done below forces sign-in for EVERYTHING, contradicting that
// earlier explicit decision. This needs a call before Layer 6: either
// (a) don't wrap the whole app in Authenticator - only gate the
// specific authenticated actions (order ticket, kill switch, audit)
// and show a sign-in prompt inline just for those, or (b) accept the
// whole app now requires sign-in. This file currently implements (b)
// structurally - flagging for your review rather than deciding silently.

import React, { useState, useEffect } from "react";
import AuthProvider from "./components/AuthProvider";
import { AuthProvider as AuthContextProvider, useAuth } from "./context/AuthContext";
import { OrderTicketProvider } from "./context/OrderTicketContext";
import ModeBanner from "./components/ModeBanner";
import LiveTicker from "./components/LiveTicker";
import HeatmapStrip from "./components/HeatmapStrip";
import CandlestickChart from "./components/CandlestickChart";
import VolumeChart from "./components/VolumeChart";
import RSIChart from "./components/RSIChart";
import MACDChart from "./components/MACDChart";
import PnLPanel from "./components/PnLPanel";
import SignalHistory from "./components/SignalHistory";
import OrderTicket from "./components/OrderTicket";
import OrderHistory from "./components/OrderHistory";
import KillSwitchButton from "./components/KillSwitchButton";
import AuditPanel from "./components/AuditPanel";
import LiveModeSwitch from "./components/LiveModeSwitch";
import AutoExecutionPanel from "./components/AutoExecutionPanel";
import BacktestPage from "./pages/BacktestPage";
import { SYMBOLS, DEFAULT_INTERVAL } from "./config";

function getPageFromHash() {
  if (window.location.hash === "#/backtest") return "backtest";
  if (window.location.hash === "#/audit") return "audit";
  return "dashboard";
}

function NavHeader({ page, onNavigate }) {
  const { isAdmin } = useAuth();
  return (
    <nav
      className="fixed left-0 right-0 bg-panel border-b border-border flex gap-4 px-4 py-2 text-sm items-center"
      style={{ top: "72px", zIndex: 30 }}
    >
      <button
        onClick={() => onNavigate("dashboard")}
        className={page === "dashboard" ? "text-white font-semibold" : "text-neutral hover:text-white"}
      >
        Dashboard
      </button>
      <button
        onClick={() => onNavigate("backtest")}
        className={page === "backtest" ? "text-white font-semibold" : "text-neutral hover:text-white"}
      >
        Backtest
      </button>
      {isAdmin && (
        <button
          onClick={() => onNavigate("audit")}
          className={page === "audit" ? "text-white font-semibold" : "text-neutral hover:text-white"}
        >
          Audit
        </button>
      )}
      <div className="ml-auto">
        <KillSwitchButton />
      </div>
    </nav>
  );
}

function AppContent() {
  const [activeSymbol, setActiveSymbol] = useState(SYMBOLS[0]);
  const [interval] = useState(DEFAULT_INTERVAL);
  const [page, setPage] = useState(getPageFromHash());
  const { isAdmin } = useAuth();

  useEffect(() => {
    const onHashChange = () => setPage(getPageFromHash());
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  function navigate(target) {
    const hashMap = { backtest: "#/backtest", audit: "#/audit", dashboard: "#/" };
    window.location.hash = hashMap[target] || "#/";
    setPage(target);
  }

  return (
    <div className="min-h-screen bg-surface" style={{ paddingTop: "32px" }}>
      <ModeBanner />
      <div style={{ height: "40px" }} /> {/* reserves space for the fixed LiveTicker below ModeBanner */}
      <LiveTicker />
      <NavHeader page={page} onNavigate={navigate} />
      <div style={{ height: "36px" }} /> {/* reserves space for the fixed NavHeader */}

      {page === "dashboard" && (
        <>
          <HeatmapStrip activeSymbol={activeSymbol} onSelectSymbol={setActiveSymbol} />

          <div className="grid grid-cols-1 lg:grid-cols-10 gap-3 p-3">
            <div className="lg:col-span-7 flex flex-col gap-3">
              <CandlestickChart symbol={activeSymbol} interval={interval} signals={[]} />
              <VolumeChart symbol={activeSymbol} />
              <RSIChart symbol={activeSymbol} />
              <MACDChart symbol={activeSymbol} />
            </div>

            <div className="lg:col-span-3 flex flex-col gap-3">
              <PnLPanel />
              <OrderTicket />
              <SignalHistory symbol={activeSymbol} />
              <OrderHistory />
            </div>
          </div>
        </>
      )}

      {page === "backtest" && <BacktestPage />}

      {page === "audit" && (isAdmin ? <AuditPanel /> : <div className="text-neutral text-sm text-center py-6">Admin access required.</div>)}
      {page === "audit" && isAdmin && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 p-3">
          <LiveModeSwitch />
          <AutoExecutionPanel />
        </div>
      )}
    </div>
  );
}

export default function App() {
  return (
    <AuthContextProvider>
      <AuthProvider>
        <OrderTicketProvider>
          <AppContent />
        </OrderTicketProvider>
      </AuthProvider>
    </AuthContextProvider>
  );
}
