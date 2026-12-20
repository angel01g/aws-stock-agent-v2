// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/components/KillSwitchButton.jsx
// ----------------------------------------------------
// ⚠️ Same backend gap as OrderTicket/ModeBanner: GET /api/settings does
// not exist as a route yet (only POST /settings/kill-switch to SET the
// flag). Built per spec; will 404 on the read until a settings-read
// endpoint is added.

import React, { useState, useEffect } from "react";
import { fetchAuthSession } from "aws-amplify/auth";
import { useAuth } from "../context/AuthContext";
import { API_ENDPOINT } from "../config";

export default function KillSwitchButton() {
  const { isTrader, isAuthenticated } = useAuth();
  const [killSwitchOn, setKillSwitchOn] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    let cancelled = false;
    async function fetchState() {
      try {
        if (!API_ENDPOINT) return;
        const resp = await fetch(`${API_ENDPOINT}/api/settings`);
        if (!resp.ok) return;
        const data = await resp.json();
        if (!cancelled) setKillSwitchOn(!!data.killSwitch);
      } catch {
        // leave as-is
      }
    }
    fetchState();
    const interval = setInterval(fetchState, 10000);
    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, []);

  async function handleToggle() {
    setSubmitting(true);
    try {
      const session = await fetchAuthSession();
      const token = session.tokens?.accessToken?.toString();
      const resp = await fetch(`${API_ENDPOINT}/api/settings/kill-switch`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: token },
        body: JSON.stringify({ enabled: !killSwitchOn }),
      });
      if (resp.ok) {
        setKillSwitchOn((prev) => !prev);
      }
    } catch {
      // leave state unchanged on failure
    } finally {
      setSubmitting(false);
      setShowConfirm(false);
    }
  }

  const disabled = !isAuthenticated || !isTrader;

  return (
    <>
      <button
        onClick={() => !disabled && setShowConfirm(true)}
        disabled={disabled}
        title={disabled ? "Requires trader or admin access" : ""}
        className={`px-3 py-1 rounded text-xs font-semibold disabled:opacity-40 disabled:cursor-not-allowed ${
          killSwitchOn ? "bg-bear text-white animate-pulse" : "bg-border text-neutral"
        }`}
      >
        {killSwitchOn ? "🔴 STOPPED" : "🟢 Kill Switch"}
      </button>

      {showConfirm && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
          <div className="bg-panel border border-border rounded-lg p-4 w-80">
            <h4 className="text-white font-semibold mb-2">
              {killSwitchOn ? "Resume trading?" : "Stop ALL automated and manual orders?"}
            </h4>
            <p className="text-neutral text-xs mb-3">This cannot be undone without admin access.</p>
            <div className="flex gap-2">
              <button
                onClick={() => setShowConfirm(false)}
                className="flex-1 border border-border text-neutral rounded py-2 text-sm"
              >
                Cancel
              </button>
              <button
                onClick={handleToggle}
                disabled={submitting}
                className="flex-1 bg-bear text-white rounded py-2 text-sm font-semibold disabled:opacity-40"
              >
                {submitting ? "…" : "Confirm"}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
