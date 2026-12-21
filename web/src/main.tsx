import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { api, type Info } from "./api";
import { ConfirmProvider, ToastProvider } from "./ui";
import { fallbackInfo as fallback, InfoContext } from "./info";
import Landing from "./pages/Landing";
import SignIn from "./pages/SignIn";
import Docs, { ConsoleDocs } from "./pages/Docs";
import ConsoleLayout from "./pages/console/Layout";
import Home from "./pages/console/Home";
import Apps from "./pages/console/Apps";
import NewApp from "./pages/console/NewApp";
import AppDetail from "./pages/console/AppDetail";
import UsagePage from "./pages/console/Usage";
import LogsPage from "./pages/console/Logs";
import Stacks from "./pages/console/Stacks";
import NewStack from "./pages/console/NewStack";
import StackDetail from "./pages/console/StackDetail";
import "@fontsource/radio-canada-big/400.css";
import "@fontsource/radio-canada-big/500.css";
import "@fontsource/radio-canada-big/600.css";
import "@fontsource/radio-canada-big/700.css";
import "@fontsource/jetbrains-mono/400.css";
import "@fontsource/jetbrains-mono/500.css";
import "./styles.css";
import NotFound from "./pages/NotFound";

function App() {
  const [info, setInfo] = useState<Info>(fallback);
  useEffect(() => {
    api<Info>("/api/info").then((i) => setInfo({ ...i, service_code: i.service_code || fallback.service_code })).catch(() => {});
  }, []);
  return (
    <InfoContext.Provider value={info}>
      <ToastProvider>
        <ConfirmProvider>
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
              <Route path="logs" element={<LogsPage />} />
              <Route path="docs" element={<ConsoleDocs />} />
              <Route path="stacks" element={<Stacks />} />
              <Route path="stacks/new" element={<NewStack />} />
              <Route path="stacks/:id" element={<StackDetail />} />
            </Route>
            <Route path="*" element={<NotFound />} />
          </Routes>
        </BrowserRouter>
        </ConfirmProvider>
      </ToastProvider>
    </InfoContext.Provider>
  );
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
