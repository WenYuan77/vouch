import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import react from "@vitejs/plugin-react";
import { type Plugin, defineConfig, loadEnv } from "vite";

/**
 * Builds the browser extension into ../dist-extension:
 *
 *   VITE_API_BASE=https://your-vouch-site npm run build:extension
 *
 * The panel is the same React code as the website's store page. The static
 * parts (service worker, icons, store-listing strings) are copied from
 * ../extension/static, and the manifest is written from its template with the
 * site's address filled in.
 */
function manifest(site: string, dev: boolean): Plugin {
  return {
    name: "vouch-manifest",
    generateBundle() {
      const template = JSON.parse(readFileSync(resolve(__dirname, "../extension/manifest.template.json"), "utf8"));
      const pkg = JSON.parse(readFileSync(resolve(__dirname, "package.json"), "utf8"));
      const out = { ...template, version: pkg.version, homepage_url: site };
      if (dev) {
        // For automated testing only: lets a test read tab addresses without the
        // click that grants activeTab. Never part of a published build.
        out.name = "Vouch (dev build)";
        out.permissions = [...out.permissions, "tabs"];
      }
      this.emitFile({ type: "asset", fileName: "manifest.json", source: JSON.stringify(out, null, 2) });
    },
  };
}

export default defineConfig(({ mode }) => {
  const env = { ...loadEnv(mode, __dirname, "VITE_"), ...process.env };
  const site = (env.VITE_API_BASE ?? "").replace(/\/$/, "");
  if (!/^https?:\/\//.test(site)) {
    throw new Error("Set VITE_API_BASE to the address of the Vouch site, e.g. https://example.com");
  }
  return {
    base: "",
    define: { "import.meta.env.VITE_TARGET": JSON.stringify("extension") },
    plugins: [react(), manifest(site, env.VOUCH_EXTENSION_DEV === "1")],
    publicDir: resolve(__dirname, "../extension/static"),
    build: {
      outDir: resolve(__dirname, env.VOUCH_EXTENSION_OUT ?? "../dist-extension"),
      emptyOutDir: true,
      rollupOptions: { input: resolve(__dirname, "panel.html") },
    },
  };
});
