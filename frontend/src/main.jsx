import "./localFallback";
// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/src/main.jsx
// ------------------------
// Vite entry point, referenced by index.html. Not in the Layer 3 file
// list but required for Vite + React to mount - added as the minimal
// glue needed to make App.jsx actually render.

import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App.jsx";
import "./index.css";

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);

