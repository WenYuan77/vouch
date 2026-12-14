import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import "@fontsource/instrument-serif/400.css";
import "@fontsource/instrument-serif/400-italic.css";
import "../styles/base.css";
import "../styles/landing.css";
import "../styles/store.css";
import "../styles/receipt.css";
import "../styles/zh.css";
import "./panel.css";

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { LangProvider } from "../lib/i18n";
import { Panel } from "./Panel";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <LangProvider>
      <Panel />
    </LangProvider>
  </StrictMode>,
);
