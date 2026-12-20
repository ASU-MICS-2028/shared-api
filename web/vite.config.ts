import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The gateway serves the build from /static/app and returns index.html for every page path.
// In development, `npm run dev` proxies the API to the gateway on port 8000.
const gateway = "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  base: "/static/app/",
  build: { outDir: "../gateway/static/app", emptyOutDir: true },
  server: {
    proxy: Object.fromEntries(["/api", "/simulator", "/agent.md", "/health"].map((p) => [p, gateway])),
  },
});
