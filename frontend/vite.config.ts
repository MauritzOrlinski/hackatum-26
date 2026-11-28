import { reactRouter } from "@react-router/dev/vite";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [tailwindcss(), reactRouter()],
  resolve: {
    tsconfigPaths: true,
  },
  // MapLibre 6 loads its worker as a separate module next to the main file;
  // Vite's dependency pre-bundling breaks that URL, so leave the package as is.
  optimizeDeps: { exclude: ["maplibre-gl"] },
  worker: { format: "es" }, // MapLibre's worker is an ES module
  server: {
    // /api/* -> FastAPI (uv run uvicorn waterpoint.api.main:app)
    proxy: {
      "/api": {
        target: process.env.API_URL ?? "http://127.0.0.1:8000",
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
});
