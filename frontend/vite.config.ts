import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  build: {
    // Python serves the built app, so running it does not need Node.
    outDir: "../src/attendance/static",
    emptyOutDir: true,
    assetsInlineLimit: 0,
  },
  server: {
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        // The server refuses changes whose Origin is not its own address.
        headers: { origin: "http://127.0.0.1:8000" },
        changeOrigin: true,
      },
    },
  },
});
