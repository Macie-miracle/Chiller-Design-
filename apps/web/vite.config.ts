import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// base "./" so the same build works on GitHub Pages under /chiller-design-/ and locally.
export default defineConfig({
  base: "./",
  plugins: [react()],
  worker: { format: "es" },
  optimizeDeps: { exclude: ["pyodide"] },
});
