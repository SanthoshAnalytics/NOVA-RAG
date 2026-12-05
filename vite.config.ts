import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The backend runs on port 8000. During development Vite forwards /api calls to it,
// so the browser never needs to know the backend address (and there are no CORS issues).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": { target: "http://127.0.0.1:8000", changeOrigin: true } },
  },
});
