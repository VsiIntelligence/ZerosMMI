/**
 * Zeros eval runner. Uses the engine keys already configured in the environment (no other key).
 *   npx tsx evals/run.mts [web|deep|image|code|all] [--limit N]
 * Writes evals/results/<suite>-<timestamp>.json and rewrites evals/SCOREBOARD.md with the latest run of each suite.
 */
import { readFileSync, writeFileSync, mkdirSync, existsSync } from "node:fs";
import { webSearch, guardCitations, canonical } from "../src/lib/web/search.server";
import { runDeepResearch } from "../src/lib/deep/research.server";
import { reportMarkdown } from "../src/lib/deep/report";
import { generateEngineImage, imageEngineConfigured } from "../src/lib/image-engine.server";
import { nativeImageBytes } from "../src/lib/engine.server";
import { criticLoop, withProvenance } from "../src/lib/image-critic.server";
import { normalizeBrief, tokenContrast, assemblePage } from "../src/lib/web/kit";
import { applyUniqueness, hueDistance, isCliche, type StyleFingerprint } from "../src/lib/web/uniqueness";
import { FONT_LIBRARY } from "../src/lib/web/fonts";

const suite = process.argv[2] ?? "all";
const limitArg = process.argv.indexOf("--limit");
const limit = limitArg > 0 ? Number(process.argv[limitArg + 1]) : Infinity;
const prompts = (name: string): string[] => (JSON.parse(readFileSync(`evals/prompts/${name}.json`, "utf8")) as string[]).slice(0, limit);
mkdirSync("evals/results", { recursive: true });
const stamp = new Date().toISOString().replace(/[:.]/g, "-");
const save = (name: string, data: unknown) => writeFileSync(`evals/results/${name}-${stamp}.json`, JSON.stringify(data, null, 2));
const board: Record<string, string> = existsSync("evals/results/board.json") ? JSON.parse(readFileSync("evals/results/board.json", "utf8")) as Record<string, string> : {};
const avg = (xs: number[]) => (xs.length ? Math.round((xs.reduce((a, b) => a + b, 0) / xs.length) * 100) / 100 : 0);

async function web() {
  const rows = [];
  for (const q of prompts("web")) {
    const t0 = Date.now();
    const r = await webSearch(q, []);
    const sources = r?.sources ?? [];
    const fetched = sources.filter((s) => s.body.length > 200);
    const enc = new TextEncoder();
    const fake = new ReadableStream<Uint8Array>({ start(c) { c.enqueue(enc.encode(`data: ${JSON.stringify({ choices: [{ delta: { content: `See [9](https://fabricated.example/x) and [1](${sources[0]?.url ?? "https://none.example"})` } }] })}\n\ndata: [DONE]\n\n`)); c.close(); } });
    const guarded = await new Response(guardCitations(fake, sources)).text();
    rows.push({ q, sources: sources.length, fetched: fetched.length, domains: new Set(sources.map((s) => s.domain)).size, dated: sources.length ? Math.round((sources.filter((s) => s.published).length / sources.length) * 100) / 100 : 0, guard: !guarded.includes("fabricated.example"), seconds: (Date.now() - t0) / 1000 });
    console.log(JSON.stringify(rows.at(-1)));
  }
  save("web", rows);
  board["web"] = `| Web | ${rows.length} | fetched pages avg ${avg(rows.map((r) => r.fetched))}, domains avg ${avg(rows.map((r) => r.domains))}, dated ${avg(rows.map((r) => r.dated))}, fake-link guard ${rows.filter((r) => r.guard).length}/${rows.length}, ${avg(rows.map((r) => r.seconds))}s avg |`;
}

async function deep() {
  const rows = [];
  for (const q of prompts("deep")) {
    const t0 = Date.now();
    const r = await runDeepResearch(q, (e) => { if (e.type === "stage") console.log("  ·", e.detail); }, { allowClarify: false, budgetMs: 160_000 });
    if (!r) { rows.push({ q, error: "no report" }); continue; }
    const md = reportMarkdown(r);
    const fetchedUrls = new Set(r.sources.map((s) => canonical(s.url)));
    const links = [...md.matchAll(/\]\((https?:[^)]+)\)/g)].map((m) => canonical(m[1]!));
    writeFileSync(`evals/results/deep-${stamp}-${rows.length}.md`, md);
    rows.push({ q, coverage: r.metrics.coverage, verified: r.claims.filter((c) => c.status === "Verified").length, disputed: r.claims.filter((c) => c.status === "Disputed").length, unverified: r.claims.filter((c) => c.status === "Unverified").length, citationPrecision: r.metrics.citationsChecked ? Math.round((1 - r.metrics.citationsRejected / r.metrics.citationsChecked) * 100) / 100 : 0, linksFromFetched: links.every((l) => fetchedUrls.has(l)), pages: r.metrics.pagesFetched, pagesPerMin: r.metrics.pagesPerMin, seconds: (Date.now() - t0) / 1000 });
    console.log(JSON.stringify(rows.at(-1)));
  }
  save("deep", rows);
  const ok = rows.filter((r) => !("error" in r)) as { coverage: number; verified: number; citationPrecision: number; linksFromFetched: boolean; pagesPerMin: number; seconds: number }[];
  board["deep"] = `| Deep Research | ${rows.length} | coverage avg ${avg(ok.map((r) => r.coverage))}, verified claims avg ${avg(ok.map((r) => r.verified))}, evidence precision ${avg(ok.map((r) => r.citationPrecision))}, links-from-fetched ${ok.filter((r) => r.linksFromFetched).length}/${ok.length}, ${avg(ok.map((r) => r.pagesPerMin))} pages/min, ${avg(ok.map((r) => r.seconds))}s avg |`;
}

async function image() {
  const rows = [];
  const make = async (p: string) => (imageEngineConfigured() ? await generateEngineImage(p, { budgetMs: 40_000, referrer: process.env["ZEROS_REFERRER"] ?? "zeros-ai.pages.dev" }).catch(() => null) : null) ?? (await nativeImageBytes(p, 30_000).catch(() => null));
  for (const p of prompts("image")) {
    const t0 = Date.now();
    const first = await make(p);
    if (!first) { rows.push({ p, error: "no picture service answered" }); continue; }
    const { image: img, report } = await criticLoop(p, first, make, { maxRounds: 3, budgetMs: 150_000 });
    const out = withProvenance(img.bytes, img.mimeType, p);
    const file = `evals/results/image-${stamp}-${rows.length}.${img.mimeType === "image/png" ? "png" : "jpg"}`;
    writeFileSync(file, out);
    rows.push({ p, file, status: report.status, rounds: report.rounds, scores: report.best?.scores ?? null, ocr: report.best?.ocr ?? "", notes: report.notes, provenance: Buffer.from(out).includes("trainedAlgorithmicMedia"), seconds: (Date.now() - t0) / 1000 });
    console.log(JSON.stringify(rows.at(-1)));
  }
  save("image", rows);
  const ok = rows.filter((r) => !("error" in r)) as { status: string; rounds: number; provenance: boolean; seconds: number }[];
  board["image"] = `| Image | ${rows.length} | pass ${ok.filter((r) => r.status === "pass").length}, draft ${ok.filter((r) => r.status === "draft").length}, unchecked ${ok.filter((r) => r.status === "unchecked").length}, failed ${rows.length - ok.length}; rounds avg ${avg(ok.map((r) => r.rounds))}; provenance ${ok.filter((r) => r.provenance).length}/${ok.length}; ${avg(ok.map((r) => r.seconds))}s avg |`;
}

async function code() {
  const ledger: StyleFingerprint[] = [];
  const library = new Set(Object.values(FONT_LIBRARY).flat().map((f) => f.family));
  const rows = prompts("code").map((p) => {
    const g = applyUniqueness(normalizeBrief({}, p), ledger);
    ledger.push(g.fingerprint);
    const html = assemblePage(g.brief, g.brief.pages[0]!, "<main></main>");
    return { p, wcag: tokenContrast(g.brief).pairs.every((x) => x.ok), minRatio: tokenContrast(g.brief).minRatio, cliche: isCliche(g.brief.palette), fonts: g.brief.families, openFonts: !!g.brief.families && library.has(g.brief.families.display) && library.has(g.brief.families.body), swap: html.includes("display=swap"), hue: Math.round(g.fingerprint.hue), changes: g.changes };
  });
  const fonts = rows.flatMap((r) => [r.fonts?.display, r.fonts?.body]);
  const uniqueFonts = new Set(fonts).size === fonts.length;
  const hueApart = rows.every((a, i) => rows.every((b, j) => i === j || hueDistance(a.hue, b.hue) >= 20));
  rows.forEach((r) => console.log(JSON.stringify(r)));
  save("code", { rows, uniqueFonts, hueApart });
  board["code"] = `| Code (design system, offline) | ${rows.length} | WCAG AA ${rows.filter((r) => r.wcag).length}/${rows.length}, clichés ${rows.filter((r) => r.cliche).length}, open fonts ${rows.filter((r) => r.openFonts).length}/${rows.length}, unique fonts across set ${uniqueFonts ? "yes" : "no"}, hues ≥20° apart ${hueApart ? "yes" : "no"} |`;
}

for (const [name, fn] of [["web", web], ["deep", deep], ["image", image], ["code", code]] as const) if (suite === "all" || suite === name) await fn();
writeFileSync("evals/results/board.json", JSON.stringify(board, null, 2));
writeFileSync("evals/SCOREBOARD.md", `# Zeros scoreboard\n\nLatest measured run per suite (${new Date().toISOString()}). Produced by \`npx tsx evals/run.mts\` with the configured engine keys; see \`evals/rubrics.md\`. No comparison with other products is claimed: none was measured.\n\n| Suite | Items | Result |\n|---|---|---|\n${Object.values(board).join("\n")}\n`);
console.log("\nScoreboard written to evals/SCOREBOARD.md");
