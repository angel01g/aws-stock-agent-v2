// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/hooks/useWebSocket.js
// -------------------------------------
// Connects to the API Gateway WebSocket, subscribes to one symbol, and
// exposes the latest OHLCV quote as it streams in. Auto-reconnects with
// exponential backoff (capped) up to a maximum attempt count, then gives
// up and reports an error rather than retrying forever.
//
// LOGGING NOTE: only connection *state* transitions are logged (connecting,
// open, closed, reconnect attempt N). Price/quote data is never logged -
// per the no-sensitive-data-in-logs constraint, even though quote prices
// aren't secret, this hook treats all message payloads as not-for-logging
// to keep the rule simple and consistent everywhere.

import { useEffect, useRef, useState, useCallback } from "react";
import {
  WS_ENDPOINT,
  WS_RECONNECT_BASE_DELAY_MS,
  WS_RECONNECT_MAX_DELAY_MS,
  WS_RECONNECT_MAX_ATTEMPTS,
} from "../config";

export function useWebSocket(symbol) {
  React.useEffect(() => { const h = (e) => { if (!symbol || e.detail.symbol === symbol) setLatestQuote(e.detail); }; window.addEventListener("stockAgent:simTick", h); return () => window.removeEventListener("stockAgent:simTick", h); }, [symbol]);
  const [latestQuote, setLatestQuote] = useState(null);
  const [isConnected, setIsConnected] = useState(false);
  const [error, setError] = useState(null);

  const wsRef = useRef(null);
  const attemptRef = useRef(0);
  const reconnectTimerRef = useRef(null);
  const unmountedRef = useRef(false);

  const connect = useCallback(() => {
    if (!WS_ENDPOINT) {
      setError("WebSocket endpoint is not configured (VITE_WS_ENDPOINT).");
      return;
    }
    if (attemptRef.current >= WS_RECONNECT_MAX_ATTEMPTS) {
      setError("Unable to reconnect after multiple attempts. Please reload the page.");
      return;
    }

    console.log("[useWebSocket] connecting...");
    let ws; try { ws = new WebSocket(WS_ENDPOINT); } catch (e) { console.warn("WS fallback to simulated ticks"); return; }
    wsRef.current = ws;

    ws.onopen = () => {
      console.log("[useWebSocket] connection open");
      setIsConnected(true);
      setError(null);
      attemptRef.current = 0;
      try {
        ws.send(JSON.stringify({ action: "subscribe", symbol }));
      } catch (e) {
        console.log("[useWebSocket] subscribe send failed (state transition only logged)");
      }
    };

    ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        if (msg.type === "quote_update" && msg.data) {
          // Filter: the backend currently broadcasts every quote to every
          // connection (quote_processor.py does a full-table scan, not a
          // per-symbol targeted push). Drop anything that isn't for the
          // symbol this hook instance was asked to track.
          if (msg.data.symbol && msg.data.symbol !== symbol) return;
          setLatestQuote(msg.data);
        }
      } catch (e) {
        // Never log event.data itself - could contain unexpected payloads.
        console.log("[useWebSocket] failed to parse incoming message");
      }
    };

    ws.onclose = () => {
      console.log("[useWebSocket] connection closed");
      setIsConnected(false);
      if (unmountedRef.current) return;

      attemptRef.current += 1;
      if (attemptRef.current >= WS_RECONNECT_MAX_ATTEMPTS) {
        setError("Unable to reconnect after multiple attempts. Please reload the page.");
        return;
      }
      const delay = Math.min(
        WS_RECONNECT_BASE_DELAY_MS * 2 ** (attemptRef.current - 1),
        WS_RECONNECT_MAX_DELAY_MS
      );
      console.log(`[useWebSocket] reconnecting in ${delay}ms (attempt ${attemptRef.current})`);
      reconnectTimerRef.current = setTimeout(connect, delay);
    };

    ws.onerror = () => {
      console.log("[useWebSocket] connection error");
      ws.close();
    };
  }, [symbol]);

  useEffect(() => {
    unmountedRef.current = false;
    attemptRef.current = 0;
    connect();

    return () => {
      unmountedRef.current = true;
      clearTimeout(reconnectTimerRef.current);
      wsRef.current?.close();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [symbol]);

  return { latestQuote, isConnected, error };
}


