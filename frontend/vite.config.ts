import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { viteSingleFile } from "vite-plugin-singlefile";

// `npm run build`       -> full app (served by FastAPI)
// `npm run build:demo`  -> one self-contained HTML file that opens with a double-click (offline demo)
export default defineConfig(({ mode }) => {
  const demo = mode === "demo";
  return {
    plugins: demo ? [react(), viteSingleFile({ removeViteModuleLoader: true })] : [react()],
    base: demo ? "./" : "/",
    define: demo ? { "import.meta.env.VITE_DEMO": JSON.stringify("1") } : {},
    server: { port: 5173, proxy: { "/api": "http://localhost:8000" } },
    build: demo
      ? { outDir: "../demo-build", emptyOutDir: true, assetsInlineLimit: 100_000_000, chunkSizeWarningLimit: 10000, sourcemap: false }
      : { chunkSizeWarningLimit: 1500, sourcemap: false },
  };
});
