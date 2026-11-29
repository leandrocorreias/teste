import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";

export default defineConfig(({ mode }) => ({
  // Build de demonstração: caminhos relativos, sem service worker.
  base: mode === "demo" ? "./" : "/",
  plugins: [
    react(),
    VitePWA({
      // Na demonstração o service worker não é gerado (o módulo virtual continua disponível).
      disable: mode === "demo",
      registerType: "autoUpdate",
      includeAssets: ["favicon.svg", "apple-touch-icon.png"],
      manifest: {
        id: "/",
        name: "Contagem de Pessoas",
        short_name: "Contagem",
        description: "Contagem de pessoas em praças de alimentação por foto, com revisão manual.",
        lang: "pt-BR",
        start_url: "/",
        scope: "/",
        display: "standalone",
        orientation: "portrait",
        background_color: "#0f172a",
        theme_color: "#0f172a",
        categories: ["business", "productivity", "utilities"],
        icons: [
          { src: "/icon-192.png", sizes: "192x192", type: "image/png" },
          { src: "/icon-512.png", sizes: "512x512", type: "image/png" },
          { src: "/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
        ],
      },
      workbox: {
        globPatterns: ["**/*.{js,css,html,svg,png,woff2}"],
        navigateFallback: "/index.html",
        navigateFallbackDenylist: [/^\/api\//],
        runtimeCaching: [
          {
            // Imagens das fotos: cache para revisão offline de contagens já abertas
            urlPattern: ({ url }) => /^\/api\/photos\/\d+\/image$/.test(url.pathname),
            handler: "CacheFirst",
            options: { cacheName: "photos", expiration: { maxEntries: 60 } },
          },
        ],
      },
    }),
  ],
  server: {
    host: true,
    proxy: { "/api": { target: "http://localhost:8000", timeout: 600000, proxyTimeout: 600000 } },
  },
  build: mode === "demo" ? { outDir: "dist-demo", assetsInlineLimit: 0 } : undefined,
}));
