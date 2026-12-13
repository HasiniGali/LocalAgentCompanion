import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: "127.0.0.1", // this laptop only, until we add login
    port: 5173,
    proxy: {
      // The page calls /api/..., and Vite forwards it to FastAPI.
      "/api": { target: "http://127.0.0.1:8000", changeOrigin: true },
    },
  },
});
