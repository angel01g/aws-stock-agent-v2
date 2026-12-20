// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/context/OrderTicketContext.jsx
// ---------------------------------------------------
// Replaces the Layer 3 no-op stub (which lived inline in App.jsx).
// SignalBadge calls openTicket(signal) to pre-fill from a signal;
// OrderTicket reads ticketState and calls closeTicket() on
// cancel/submit-complete.

import React, { createContext, useContext, useState, useCallback } from "react";

const OrderTicketContext = createContext(null);

const EMPTY_TICKET = {
  open: false,
  symbol: null,
  side: null,
  quantity: null,
  orderType: "MARKET",
  limitPrice: null,
  prefillSource: "manual",
};

export function OrderTicketProvider({ children }) {
  const [ticketState, setTicketState] = useState(EMPTY_TICKET);

  const openTicket = useCallback((signal) => {
    if (signal) {
      setTicketState({
        open: true,
        symbol: signal.symbol,
        side: signal.side,
        quantity: null,
        orderType: "MARKET",
        limitPrice: null,
        prefillSource: "signal",
      });
    } else {
      setTicketState({ ...EMPTY_TICKET, open: true, prefillSource: "manual" });
    }
  }, []);

  const closeTicket = useCallback(() => {
    setTicketState(EMPTY_TICKET);
  }, []);

  const updateTicket = useCallback((updates) => {
    setTicketState((prev) => ({ ...prev, ...updates }));
  }, []);

  return (
    <OrderTicketContext.Provider value={{ ticketState, openTicket, closeTicket, updateTicket }}>
      {children}
    </OrderTicketContext.Provider>
  );
}

export function useOrderTicket() {
  const ctx = useContext(OrderTicketContext);
  if (!ctx) throw new Error("useOrderTicket must be used within OrderTicketProvider");
  return ctx;
}
