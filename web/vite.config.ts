import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// In dev (`npm run dev`) API calls go to the running tempus-api; in production FastAPI serves dist/.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { proxy: { "/v1": "http://127.0.0.1:8000" } },
  build: { outDir: "dist", chunkSizeWarningLimit: 900 },
});
