import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, MemoryRouter } from "react-router-dom";
import App from "./App";
import { DEMO } from "./lib/api";
import "./index.css";

if (!DEMO) {
  import("virtual:pwa-register").then(({ registerSW }) => registerSW({ immediate: true }));
}

const Router = DEMO ? MemoryRouter : BrowserRouter;

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <Router>
      <App />
    </Router>
  </React.StrictMode>,
);
