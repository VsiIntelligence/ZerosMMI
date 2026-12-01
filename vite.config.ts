// Lovable's TanStack Start wrapper already provides TanStack Start, React,
// Tailwind, path aliases and the build integration. The Nitro target is chosen
// per host: Vercel builds (VERCEL=1 is set by Vercel) emit the Vercel Build
// Output API; everything else keeps the Cloudflare Pages artifact.
import { defineConfig } from "@lovable.dev/vite-tanstack-config";

const onVercel = !!process.env["VERCEL"];
// Self-hosting (Docker): NITRO_PRESET=node-server builds a plain Node server in .output/.
const presetOverride = process.env["NITRO_PRESET"];

// The wrapper types only list the Cloudflare options; Nitro itself accepts the Vercel ones.
type NitroOptions = { preset?: string };

export default defineConfig({
  tanstackStart: {
    server: { entry: "server" },
  },
  nitro: (presetOverride
    ? { preset: presetOverride }
    : onVercel
    ? {
        preset: "vercel",
        // Long reasoning, deep research, image, 3D and video calls stream for a while.
        vercel: { functions: { maxDuration: 300 } },
      }
    : { preset: "cloudflare-pages" }) as NitroOptions,
});
