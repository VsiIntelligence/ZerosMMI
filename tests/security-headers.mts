/** Baseline security headers on every response of the app's own server (they used to exist only for hosts that read public/_headers). */
import { withSecurityHeaders } from "../src/lib/security-headers.ts";

let pass = 0, fail = 0;
const check = (name: string, ok: boolean, detail = "") => { if (ok) pass++; else fail++; console.log(`${ok ? "PASS" : "FAIL"}  ${name}${!ok && detail ? `  [${detail.slice(0, 200)}]` : ""}`); };
const H = (r: Response, n: string) => r.headers.get(n);

const page = withSecurityHeaders(new Response("<h1>hi</h1>", { headers: { "content-type": "text/html" } }), new URL("https://zeros.example/chat"));
check("a page gets nosniff, a referrer policy, a permissions policy and frame protection", H(page, "x-content-type-options") === "nosniff" && H(page, "referrer-policy") === "strict-origin-when-cross-origin" && /microphone=\(\)/.test(H(page, "permissions-policy") ?? "") && H(page, "x-frame-options") === "SAMEORIGIN");
check("over https it also gets HSTS", /max-age=31536000/.test(H(page, "strict-transport-security") ?? ""));
check("a page is not marked no-store (it may be cached)", H(page, "cache-control") === null);
check("the body and status are untouched", (await page.text()) === "<h1>hi</h1>" && page.status === 200 && H(page, "content-type") === "text/html");

const http = withSecurityHeaders(new Response("x"), new URL("http://localhost:3000/"));
check("over plain http (local development) there is no HSTS", H(http, "strict-transport-security") === null);

const api = withSecurityHeaders(Response.json({ ok: true }), new URL("https://zeros.example/api/billing/status"));
check("an /api answer is marked no-store", H(api, "cache-control") === "no-store" && (await api.json()).ok === true);

const own = withSecurityHeaders(new Response("x", { headers: { "Cache-Control": "public, max-age=60", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer" } }), new URL("https://zeros.example/api/x"));
check("headers the route set itself are never overridden", H(own, "cache-control") === "public, max-age=60" && H(own, "x-frame-options") === "DENY" && H(own, "referrer-policy") === "no-referrer");

const cookies = new Headers(); cookies.append("Set-Cookie", "a=1; Path=/"); cookies.append("Set-Cookie", "b=2; Path=/");
const withCookies = withSecurityHeaders(new Response("x", { headers: cookies }), new URL("https://zeros.example/"));
check("several Set-Cookie headers survive", withCookies.headers.getSetCookie().length === 2);

const encoder = new TextEncoder();
const stream = new ReadableStream<Uint8Array>({ async start(c) { for (const part of ["data: 1\n\n", "data: 2\n\n", "data: 3\n\n"]) { c.enqueue(encoder.encode(part)); await new Promise((r) => setTimeout(r, 5)); } c.close(); } });
const sse = withSecurityHeaders(new Response(stream, { headers: { "content-type": "text/event-stream" } }), new URL("https://zeros.example/api/chat"));
check("a streamed (SSE) body still streams, in order", (await sse.text()) === "data: 1\n\ndata: 2\n\ndata: 3\n\n" && H(sse, "content-type") === "text/event-stream");

const redirect = withSecurityHeaders(new Response(null, { status: 302, headers: { Location: "/chat" } }), new URL("https://zeros.example/"));
check("a redirect keeps its status and Location", redirect.status === 302 && H(redirect, "location") === "/chat" && H(redirect, "x-frame-options") === "SAMEORIGIN");
for (const status of [204, 304]) check(`a ${status} (no body allowed) is rebuilt without error`, withSecurityHeaders(new Response(null, { status }), new URL("https://zeros.example/api/x")).status === status);
check("a 500 error page keeps its status", withSecurityHeaders(new Response("oops", { status: 500, statusText: "Server Error" }), new URL("https://zeros.example/")).status === 500);
const upgrade = { status: 101, headers: new Headers() } as unknown as Response;
check("a protocol upgrade (101) is returned as it is", withSecurityHeaders(upgrade, new URL("https://zeros.example/ws")) === upgrade);
check("the original response object is not modified", (() => { const r = new Response("x"); withSecurityHeaders(r, new URL("https://zeros.example/")); return r.headers.get("x-frame-options") === null; })());

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
