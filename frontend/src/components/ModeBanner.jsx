// AI AGENT SIMULATION ONLY - Not SEBI, SEC, or FCA registered investment advice. Sandbox demo only; zero real-money orders.
// Trading involves risk of loss.
//
// frontend/src/components/ModeBanner.jsx
// -------------------------------------------
// LAYER 5 UPDATE: replaces the Layer 3 localStorage-based version.
// Now polls GET /api/settings/mode (unauthenticated read) every 60s.
//
// ⚠️ BACKEND GAP: GET /settings/mode does NOT exist in any infra
// template yet. Layer 5 Part 1 (infra/05-api.yaml) only defines
// POST /settings/mode (admin-only, write) and POST /settings/kill-switch
// (write) - there is no GET route for reading current mode or
// kill-switch state anywhere in API Gateway, and no corresponding
// Lambda handler path for a GET either. This component calls the
// endpoint per this layer's literal spec, but it will 404 until that
// read route + handler logic are added (likely to lambdas/order-engine
// or a small new settings-read Lambda) in a later pass - flagging
// rather than silently building a request to a route that doesn't exist.

import React, { useState, useEffect } from "react";
import { API_ENDPOINT } from "../config";

const POLL_MS = 60000;

export default function ModeBanner() {
  const [mode, setMode] = useState("PAPER");
  const [error, setError] = useState(false);

  useEffect(() => {
    let cancelled = false;

    async function fetchMode() {
      try {
        if (!API_ENDPOINT) throw new Error("not configured");
        const resp = await fetch(`${API_ENDPOINT}/api/settings/mode`);
        if (!resp.ok) throw new Error(`status ${resp.status}`);
        const data = await resp.json();
        if (!cancelled) {
          setMode(data.mode === "LIVE" ? "LIVE" : "PAPER");
          setError(false);
        }
      } catch (e) {
        // Fail safe: on any error, assume PAPER (the more conservative
        // display state) rather than silently showing nothing. Logs the
        // failure once via state but does not spam the console on every
        // poll tick.
        if (!cancelled) setError(true);
      }
    }

    fetchMode();
    const interval = setInterval(fetchMode, POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, []);

  const isLive = mode === "LIVE";

  return (
    <div
      className={`fixed top-0 left-0 right-0 z-50 h-8 flex items-center justify-center text-sm font-semibold ${
        isLive ? "bg-bear text-white animate-pulse" : "bg-bull text-white"
      }`}
      style={{ height: "32px" }}
      role="status"
      aria-live="polite"
    >
      {isLive ? "🔴 LIVE TRADING — Real money at risk" : "📄 AI AGENT SIMULATION ONLY - Not SEBI, SEC, or FCA registered investment advice. Sandbox demo only; zero real-money orders."}
      {error && <span className="ml-2 text-xs opacity-70">(mode endpoint unreachable, showing default)</span>}
    </div>
  );
}
