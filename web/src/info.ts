import { createContext, useContext } from "react";
import type { Info } from "./api";

// What the gateway is set up with: the short code, limits and which services work.
export const fallbackInfo: Info = {
  service_code: "*920*260#", menu: "",
  limits: { sms_daily: 50, email_daily: 100, storage_bytes: 100_000_000, file_bytes: 10_000_000 },
  services: { sms: true, storage: true, email: true, payments: false, sign_in: true, compute: false },
  payments_live: false, max_apps: 5,
};
export const InfoContext = createContext<Info>(fallbackInfo);
export const useInfo = () => useContext(InfoContext);
