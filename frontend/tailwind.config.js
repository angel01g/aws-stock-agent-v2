// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/tailwind.config.js

/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        surface: "#0f1117", // page background
        panel: "#1a1d27", // card/panel background
        border: "#2a2d3a", // dividers
        accent: "#3b82f6", // blue - highlights
        bull: "#22c55e", // green - BUY / profit
        bear: "#ef4444", // red - SELL / loss
        neutral: "#94a3b8", // grey - labels
        warning: "#f59e0b", // amber - warnings
      },
    },
  },
  plugins: [],
};
