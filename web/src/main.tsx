import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { api, type Info } from "./api";
import { ToastProvider } from "./ui";
import { fallbackInfo as fallback, InfoContext } from "./info";
import Landing from "./pages/Landing";
import SignIn from "./pages/SignIn";
import Docs from "./pages/Docs";
import ConsoleLayout from "./pages/console/Layout";
import Home from "./pages/console/Home";
import Apps from "./pages/console/Apps";
import NewApp from "./pages/console/NewApp";
import AppDetail from "./pages/console/AppDetail";
import UsagePage from "./pages/console/Usage";
import "./styles.css";

function App() {
  const [info, setInfo] = useState<Info>(fallback);
  useEffect(() => {
    api<Info>("/api/info").then((i) => setInfo({ ...i, service_code: i.service_code || fallback.service_code })).catch(() => {});
  }, []);
  return (
    <InfoContext.Provider value={info}>
      <ToastProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/" element={<Landing />} />
            <Route path="/sign-in" element={<SignIn />} />
            <Route path="/docs" element={<Docs />} />
            <Route path="/console" element={<ConsoleLayout />}>
              <Route index element={<Home />} />
              <Route path="apps" element={<Apps />} />
              <Route path="apps/new" element={<NewApp />} />
              <Route path="apps/:id" element={<AppDetail />} />
              <Route path="apps/:id/:tab" element={<AppDetail />} />
              <Route path="usage" element={<UsagePage />} />
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </ToastProvider>
    </InfoContext.Provider>
  );
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
