import { randomBytes } from "node:crypto";
import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig(({ command, isPreview, mode }) => {
  const api =
    mode === "e2e" ? "http://127.0.0.1:8011" : "http://127.0.0.1:8000";
  const dev = command === "serve" && !isPreview;
  // Vite injects the refresh preamble and CSS in development only.
  const nonce = dev ? randomBytes(24).toString("base64") : undefined;
  const local = nonce ? "'self' 'nonce-" + nonce + "'" : "'self'";
  const policy = [
    "default-src 'none'",
    "base-uri 'none'",
    "object-src 'none'",
    "form-action 'none'",
    "img-src 'self'",
    "font-src 'self'",
    "connect-src 'self'",
    "script-src " + local,
    "style-src " + local,
  ].join("; ");
  const server = {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    headers: {
      "Content-Security-Policy": policy + "; frame-ancestors 'none'",
      "Referrer-Policy": "no-referrer",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
    },
    // Leave the emailed reset page to the router. Preserve the browser Origin.
    proxy: {
      "^/auth/(?!password-reset(?:$|[?]))": api,
      "^/(rag/query|health|feedback)$": api,
      "^/(admin|audit|documents)/.+": api,
    },
  };
  return {
    plugins: [
      react(),
      tailwindcss(),
      {
        name: "production-policy",
        apply: "build",
        transformIndexHtml: () => [
          {
            tag: "meta",
            attrs: { "http-equiv": "Content-Security-Policy", content: policy },
            injectTo: "head-prepend",
          },
        ],
      },
    ],
    html: { cspNonce: nonce },
    resolve: {
      alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
    },
    server,
    preview: server,
    test: {
      environment: "jsdom",
      include: ["tests/**/*.test.ts*"],
      setupFiles: ["tests/setup.ts"],
    },
  };
});
