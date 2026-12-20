// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/components/ThresholdTuner.jsx
// -----------------------------------------------
// Collapsible slider panel for backtest threshold overrides. Values
// here are passed as the "overrides" object in the POST /backtest body
// - BacktestPage.jsx owns the actual state, this component is
// controlled (reads `overrides`, calls `onChange` with updates).

import React from "react";

const DEFAULTS = {
  RSI_OVERSOLD: 30,
  RSI_OVERBOUGHT: 70,
  VOLUME_SPIKE_MULTIPLIER: 2.0,
  STOP_LOSS_PCT: 0.02,
  TAKE_PROFIT_PCT: 0.04,
  POSITION_SIZE_PCT: 0.1,
}

const FIELDS = [
  { key: "RSI_OVERSOLD", label: "RSI Oversold", min: 10, max: 40, step: 1 },
  { key: "RSI_OVERBOUGHT", label: "RSI Overbought", min: 60, max: 90, step: 1 },
  { key: "VOLUME_SPIKE_MULTIPLIER", label: "Volume Spike Multiplier", min: 1.0, max: 5.0, step: 0.1 },
  { key: "STOP_LOSS_PCT", label: "Stop Loss %", min: 0.005, max: 0.1, step: 0.005, asPct: true },
  { key: "TAKE_PROFIT_PCT", label: "Take Profit %", min: 0.01, max: 0.2, step: 0.005, asPct: true },
  { key: "POSITION_SIZE_PCT", label: "Position Size %", min: 0.01, max: 0.5, step: 0.01, asPct: true },
];

export default function ThresholdTuner({ overrides, onChange }) {
  function valueFor(key) {
    return overrides[key] ?? DEFAULTS[key];
  }

  function handleSlide(key, raw) {
    onChange({ ...overrides, [key]: parseFloat(raw) });
  }

  function handleReset() {
    onChange({});
  }

  return (
    <div className="bg-surface border border-border rounded-lg p-3 mb-3">
      <div className="flex justify-between items-center mb-2">
        <span className="text-neutral text-xs uppercase tracking-wide">Threshold Overrides</span>
        <button type="button" onClick={handleReset} className="text-accent text-xs hover:underline">
          Reset to defaults
        </button>
      </div>

      {FIELDS.map((field) => {
        const value = valueFor(field.key);
        const displayValue = field.asPct ? `${(value * 100).toFixed(1)}%` : value;
        return (
          <div key={field.key} className="mb-2">
            <div className="flex justify-between text-xs text-neutral mb-1">
              <span>{field.label}</span>
              <span className="text-white">{displayValue}</span>
            </div>
            <input
              type="range"
              min={field.min}
              max={field.max}
              step={field.step}
              value={value}
              onChange={(e) => handleSlide(field.key, e.target.value)}
              className="w-full"
            />
          </div>
        );
      })}
    </div>
  );
}
