/** Runs Deep Research end to end with the configured engine keys and prints measured metrics. Usage: npx tsx evals/run-deep.mts "question" */
import { runDeepResearch } from "../src/lib/deep/research.server";
import { writeFileSync, mkdirSync } from "node:fs";
const q = process.argv[2] ?? "What is the current status of the EU AI Act implementation timeline?";
const t0 = Date.now();
const r = await runDeepResearch(q, (e) => { if (e.type !== "report") console.log(JSON.stringify(e).slice(0, 300)); else { mkdirSync("evals/results", { recursive: true }); writeFileSync(`evals/results/deep-${Date.now()}.md`, e.markdown); } }, { allowClarify: false, budgetMs: Number(process.env["BUDGET_MS"] ?? 150000) });
if (r) console.log(JSON.stringify({ seconds: (Date.now() - t0) / 1000, ...r.metrics, claims: r.claims.length, verified: r.claims.filter((c) => c.status === "Verified").length, disputed: r.claims.filter((c) => c.status === "Disputed").length, sources: r.sources.length }));
