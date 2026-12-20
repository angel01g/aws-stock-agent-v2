// LIVE MODE ROUTES REAL ORDERS TO REAL BROKERS.
// Not financial advice. Trading involves risk of loss.
// Kill switch and duplicate-order filter always enforced.
//
// frontend/src/components/LiveModeSwitch.jsx
// -------------------------------------------------
// Admin only - hidden entirely (not just disabled) for non-admin users.
//
// ⚠️ KNOWN GAP: lambdas/live-mode/handler.py's safety checks
// deliberately ALWAYS fail the "paper_orders_verified" check (that
// verification has no real implementation yet - see that file's
// docstring). This means submitting "Switch to LIVE" through this UI
// will currently always receive a 409 with failedCheck =
// "paper_orders_verified", by design, not as a bug in this component.

import React, { useState, useEffect } from "react";
import { fetchAuthSession } from "aws-amplify/auth";
import { useAuth } from "../context/AuthContext";
import { API_ENDPOINT } from "../config";

const REQUIRED_PHRASE = "I UNDERSTAND REAL MONEY WILL BE USED";

const CHECK_REMEDIATION = {
  kill_switch_reachable: "SettingsTable could not be read - check DynamoDB connectivity/IAM before retrying.",
  audit_log_writable: "AuditLogTable could not be written - check DynamoDB connectivity/IAM before retrying.",
  paper_orders_verified: "Paper-order verification is not yet implemented in this build - LIVE mode cannot be activated until that check is built out.",
  unlimited_live_acknowledged: "UNLIMITED_LIVE_ACKNOWLEDGED is False in lambdas/order-engine/config.py - this must be set deliberately by redeploying the Lambda, not via this UI.",
};

export default function LiveModeSwitch() {
  const { isAdmin } = useAuth();
  const [mode, setMode] = useState("PAPER");
  const [step, setStep] = useState(0); // 0 = hidden, 1 = confirm dialog, 2 = typed confirmation (LIVE only)
  const [typedPhrase, setTypedPhrase] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);
  const [failedCheck, setFailedCheck] = useState(null);

  useEffect(() => {
    if (!isAdmin) return;
    let cancelled = false;
    async function fetchMode() {
      try {
        const resp = await fetch(`${API_ENDPOINT}/api/settings/mode`);
        if (!resp.ok) return;
        const data = await resp.json();
        if (!cancelled) setMode(data.mode === "LIVE" ? "LIVE" : "PAPER");
      } catch {
        // leave as-is
      }
    }
    fetchMode();
    const interval = setInterval(fetchMode, 60000);
    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, [isAdmin]);

  if (!isAdmin) return null; // hidden entirely, not just disabled

  const targetMode = mode === "LIVE" ? "PAPER" : "LIVE";

  function openStep1() {
    setError(null);
    setFailedCheck(null);
    setTypedPhrase("");
    setStep(1);
  }

  async function confirmSwitch() {
    setSubmitting(true);
    setError(null);
    setFailedCheck(null);
    try {
      const session = await fetchAuthSession();
      const token = session.tokens?.accessToken?.toString();
      const resp = await fetch(`${API_ENDPOINT}/api/settings/mode`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: token },
        body: JSON.stringify({ mode: targetMode, current_mode: mode }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        if (data.failed_check) {
          setFailedCheck(data.failed_check);
        } else {
          setError(data.error || `Request failed (${resp.status})`);
        }
        return;
      }
      setMode(data.mode);
      setStep(0);
    } catch (e) {
      setError(e.message);
    } finally {
      setSubmitting(false);
    }
  }

  const canConfirmLive = targetMode !== "LIVE" || typedPhrase === REQUIRED_PHRASE;

  return (
    <div className="bg-panel border border-border rounded-lg p-3">
      <div className="flex justify-between items-center">
        <div>
          <span className="text-neutral text-xs uppercase tracking-wide">Trading Mode</span>
          <div className={`font-semibold ${mode === "LIVE" ? "text-bear" : "text-bull"}`}>
            {mode === "LIVE" ? "🔴 LIVE" : "📄 PAPER"}
          </div>
        </div>
        <button
          onClick={openStep1}
          className={`px-3 py-1 rounded text-xs font-semibold ${targetMode === "LIVE" ? "bg-bear text-white" : "bg-bull text-white"}`}
        >
          Switch to {targetMode}
        </button>
      </div>

      {step >= 1 && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
          <div className="bg-panel border border-border rounded-lg p-4 w-96">
            <h4 className="text-white font-semibold mb-2">Switch to {targetMode} trading?</h4>

            {targetMode === "LIVE" && (
              <>
                <p className="text-warning text-xs mb-3">
                  ⚠️ LIVE mode routes real orders to real brokers. Not financial advice. Trading involves risk of loss.
                </p>
                <label className="text-neutral text-xs block mb-1">
                  Type "{REQUIRED_PHRASE}" exactly to confirm
                </label>
                <input
                  type="text"
                  value={typedPhrase}
                  onChange={(e) => setTypedPhrase(e.target.value)}
                  className="w-full bg-surface text-white text-sm rounded border border-border px-2 py-1 mb-3"
                />
              </>
            )}

            {failedCheck && (
              <div className="text-bear text-xs mb-3">
                Safety check failed: <span className="font-semibold">{failedCheck}</span>
                <div className="text-neutral mt-1">{CHECK_REMEDIATION[failedCheck] || "No remediation hint available."}</div>
              </div>
            )}
            {error && <div className="text-bear text-xs mb-3">{error}</div>}

            <div className="flex gap-2">
              <button onClick={() => setStep(0)} className="flex-1 border border-border text-neutral rounded py-2 text-sm">
                Cancel
              </button>
              <button
                onClick={confirmSwitch}
                disabled={!canConfirmLive || submitting}
                className={`flex-1 rounded py-2 text-sm font-semibold text-white disabled:opacity-40 ${
                  targetMode === "LIVE" ? "bg-bear" : "bg-bull"
                }`}
              >
                {submitting ? "…" : `Confirm Switch to ${targetMode}`}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
