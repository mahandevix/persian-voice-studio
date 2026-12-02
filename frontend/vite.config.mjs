import { defineConfig } from "vite"

export default defineConfig({
  oxc: { jsx: { runtime: "automatic" } },
  // Keep the browser targets used by the Vite 7 build.
  build: { target: ["chrome107", "edge107", "firefox104", "safari16"] },
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
})
