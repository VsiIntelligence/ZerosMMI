/**
 * Baseline security headers for EVERY response of the app's own server. They used to live only in public/_headers, which Cloudflare
 * Pages and Netlify read and Vercel, Docker and `node .output/server/index.mjs` ignore, so those deployments sent none of them (and
 * API answers were not marked uncacheable). Headers the route already set are never overridden.
 *
 * Deliberately NOT here: a Content-Security-Policy. The app embeds generated sites in sandboxed frames and talks to several
 * third-party services; a policy has to be written and tested against the running app, so it is left to the deployer.
 */
const BASELINE: Readonly<Record<string, string>> = {
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
  "X-Frame-Options": "SAMEORIGIN",
};

export function withSecurityHeaders(response: Response, url: URL): Response {
  /* an upgrade (101) and a Workers WebSocket response cannot be rebuilt */
  if (response.status === 101 || (response as { webSocket?: unknown }).webSocket) return response;
  const headers = new Headers(response.headers);
  for (const [name, value] of Object.entries(BASELINE)) if (!headers.has(name)) headers.set(name, value);
  if (url.protocol === "https:" && !headers.has("Strict-Transport-Security")) headers.set("Strict-Transport-Security", "max-age=31536000; includeSubDomains");
  if (url.pathname.startsWith("/api/") && !headers.has("Cache-Control")) headers.set("Cache-Control", "no-store");
  return new Response(response.body, { status: response.status, statusText: response.statusText, headers });
}
