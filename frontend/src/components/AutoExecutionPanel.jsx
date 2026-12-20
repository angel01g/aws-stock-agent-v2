// LIVE MODE ROUTES REAL ORDERS TO REAL BROKERS.
// Not financial advice. Trading involves risk of loss.
// Kill switch and duplicate-order filter always enforced.
//
// frontend/src/components/AutoExecutionPanel.jsx
// -------------------------------------------------------
// Admin only. Per-symbol AutoExecution toggle + default_quantity.
// Disabled entirely while mode is PAPER (per spec: "auto-execution
// only available in LIVE") - this mirrors the backend's actual
// behavior where AutoExecution flags only matter once orders are
// actually routed to a real broker; leaving it enabled in PAPER mode
// would be functionally inert anyway.
//
// FIX APPLIED: the India toggle is now DISABLED outright (not just
// shown with a warning) - lambdas/auto-executor/handler.py skips
// India symbols before ever invoking order-engine (writing an
// AuditLog entry explaining why), so enabling this toggle for an
// India symbol would do nothing but create a false impression that
// auto-execution is active for it. Disabling the control itself
// matches the backend's real behavior instead of just warning about it.

import React, { useState, useEffect } from "react";
import { fetchAuthSession } from "aws-amplify/auth";
import { useAuth } from "../context/AuthContext";
import { SYMBOLS, API_ENDPOINT } from "../config";

const INDIA_SYMBOLS = ["RELIANCE"];

export default function AutoExecutionPanel() {
  const { isAdmin } = useAuth();
  const [mode, setMode] = useState("PAPER");
  const [settings, setSettings] = useState({}); // { [symbol]: {enabled, default_quantity} }
  const [saving, setSaving] = useState(null); // symbol currently saving

  useEffect(() => {
    if (!isAdmin) return;
    let cancelled = false;
    async function fetchState() {
      try {
        const modeResp = await fetch(`${API_ENDPOINT}/api/settings/mode`);
        if (modeResp.ok) {
          const modeData = await modeResp.json();
          if (!cancelled) setMode(modeData.mode === "LIVE" ? "LIVE" : "PAPER");
        }
        const settingsResp = await fetch(`${API_ENDPOINT}/api/settings/auto-execution`);
        if (settingsResp.ok) {
          const data = await settingsResp.json();
          if (!cancelled) setSettings(data.settings || {});
        }
      } catch {
        // leave as-is
      }
    }
    fetchState();
  }, [isAdmin]);

  if (!isAdmin) return null;

  const isLive = mode === "LIVE";
  const activeSymbols = SYMBOLS.filter((s) => settings[s]?.enabled);

  async function updateSetting(symbol, updates) {
    const next = { ...settings, [symbol]: { ...settings[symbol], ...updates } };
    setSettings(next);
    setSaving(symbol);
    try {
      const session = await fetchAuthSession();
      const token = session.tokens?.accessToken?.toString();
      await fetch(`${API_ENDPOINT}/api/settings/auto-execution`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: token },
        body: JSON.stringify({ symbol, ...next[symbol] }),
      });
    } catch {
      // leave optimistic UI state as-is; a page refresh will reconcile with the server
    } finally {
      setSaving(null);
    }
  }

  return (
    <div className="bg-panel border border-border rounded-lg p-3">
      <h4 className="text-neutral text-xs uppercase tracking-wide mb-2">Auto-Execution</h4>

      {!isLive && (
        <div className="text-neutral text-xs mb-3">Auto-execution is only available in LIVE mode. Currently in PAPER mode.</div>
      )}

      {activeSymbols.length > 0 && (
        <div className="bg-warning/20 border border-warning text-warning text-xs rounded p-2 mb-3">
          ⚠️ Auto-execution is active for {activeSymbols.join(", ")}. Orders will be placed automatically without manual
          confirmation.
        </div>
      )}

      <div className="flex flex-col gap-2">
        {SYMBOLS.map((symbol) => {
          const s = settings[symbol] || { enabled: false, default_quantity: "" };
          const isIndia = INDIA_SYMBOLS.includes(symbol);
          return (
            <div key={symbol} className="flex items-center gap-2 text-sm">
              <label className="flex items-center gap-1 w-28">
                <input
                  type="checkbox"
                  disabled={!isLive || isIndia}
                  checked={!!s.enabled}
                  onChange={(e) => updateSetting(symbol, { enabled: e.target.checked })}
                />
                <span className={isIndia ? "text-neutral" : "text-white"}>{symbol}</span>
              </label>
              <input
                type="number"
                min="1"
                disabled={!isLive || isIndia}
                placeholder="qty"
                value={s.default_quantity || ""}
                onChange={(e) => updateSetting(symbol, { default_quantity: e.target.value })}
                className="w-20 bg-surface text-white text-xs rounded border border-border px-2 py-1 disabled:opacity-40"
              />
              {saving === symbol && <span className="text-neutral text-xs">saving…</span>}
              {isIndia && (
                <span className="text-warning text-xs">
                  Not supported - requires LIMIT orders
                </span>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
