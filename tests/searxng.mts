/** Self-hosted SearXNG source (spec 4.1). Uses a local mock instance; no network, no keys.
 *  Run: NODE_PATH=/opt/npm-tools/node_modules tsx tests/searxng.mts */
import { createServer } from "node:http";
import { indexesFor, searxngSearch } from "../src/lib/web/search.server.ts";

let pass = 0, fail = 0;
const check = (name: string, ok: boolean, detail = "") => {
  if (ok) pass++; else fail++;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${!ok && detail ? `  [${detail.slice(0, 300)}]` : ""}`);
};

const seen: string[] = [];
let mode: "ok" | "error" | "junk" = "ok";
const server = createServer((req, res) => {
  seen.push(req.url ?? "");
  if (mode === "error") { res.writeHead(500); res.end("boom"); return; }
  if (mode === "junk") { res.writeHead(200, { "content-type": "application/json" }); res.end("this is not json"); return; }
  res.writeHead(200, { "content-type": "application/json" });
  res.end(JSON.stringify({
    results: [
      { title: "Alpha &amp; Beta", url: "https://example.org/a", content: "First <b>snippet</b> here", publishedDate: "2026-01-02T00:00:00", engine: "duckduckgo" },
      { title: "No URL at all", content: "dropped" },
      { title: "Unsafe scheme", url: "javascript:alert(1)", content: "dropped" },
      { title: "Gamma", url: "https://example.net/g", content: "", engine: "wikipedia" },
    ],
  }));
});
await new Promise<void>((r) => server.listen(0, "127.0.0.1", () => r()));
const port = (server.address() as { port: number }).port;
const base = `http://127.0.0.1:${port}`;

delete process.env.ZEROS_SEARXNG_URL;
check("not in the source list when the setting is absent", indexesFor("weather in Lisbon").length === 4);
process.env.ZEROS_SEARXNG_URL = `${base}/`;
check("added to the source list when configured", indexesFor("weather in Lisbon").length === 5);
process.env.ZEROS_SEARXNG_URL = "javascript:alert(1)";
check("an unsafe configured value is ignored", indexesFor("weather in Lisbon").length === 4 && (await searxngSearch("x")).length === 0);
process.env.ZEROS_SEARXNG_URL = `${base}/`;

const hits = await searxngSearch("quantum error correction");
check("queries the configured instance with JSON output", seen.some((u) => u.startsWith("/search?q=quantum%20error%20correction") && u.includes("format=json")), seen.join(" | "));
check("keeps only http(s) results that have a URL", hits.length === 2, JSON.stringify(hits.map((h) => h.url)));
check("decodes entities and strips markup from snippets", hits[0]?.title === "Alpha & Beta" && hits[0]?.snippet === "First snippet here", JSON.stringify(hits[0]));
check("keeps the upstream engine label and the publication date", hits[0]?.engine === "searxng:duckduckgo" && hits[0]?.published === "2026-01-02T00:00:00", JSON.stringify(hits[0]));

mode = "error";
check("an error status returns no hits instead of throwing", (await searxngSearch("q")).length === 0);
mode = "junk";
check("a non-JSON reply returns no hits instead of throwing", (await searxngSearch("q")).length === 0);

server.close();
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
