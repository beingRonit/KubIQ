import React from "react";
import { createRoot } from "react-dom/client";
import { MotionConfig } from "motion/react";
import { Agentation } from "agentation";
import App from "./app/App.jsx";
import "./styles/index.css";
import { BrowserRouter } from "react-router-dom";
import { AuthProvider } from "./auth/AuthContext.jsx";
import { ThemeProvider } from "./state/ThemeContext.jsx";
import AppToaster from "./components/ui/AppToaster.jsx";

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <ThemeProvider>
      <MotionConfig reducedMotion="user">
        <AuthProvider>
          <BrowserRouter>
            <App />
          </BrowserRouter>
        </AuthProvider>
        <AppToaster />
        {import.meta.env.DEV && <Agentation />}
      </MotionConfig>
    </ThemeProvider>
  </React.StrictMode>,
);
