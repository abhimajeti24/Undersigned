import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

// The backend serves app.html for these addresses. This does the same while developing.
const productRoutes: Plugin = {
  name: "product-routes",
  configureServer(server) {
    server.middlewares.use((req, _res, next) => {
      if (/^\/(app(\/.*)?|sample)(\?.*)?$/.test(req.url ?? "")) req.url = "/app.html";
      next();
    });
  },
};

export default defineConfig({
  plugins: [react(), productRoutes],
  server: { proxy: { "/api": "http://127.0.0.1:8000", "/auth": "http://127.0.0.1:8000" } },
  build: {
    target: "es2023",
    assetsInlineLimit: 0, // the content policy does not allow data: scripts, workers or fonts
    rollupOptions: { input: { landing: "index.html", app: "app.html" } },
  },
});
