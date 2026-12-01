/**
 * Deep Research report model + Markdown renderer. Isomorphic (used by the server and by the browser for exports).
 * Every citation in the rendered report comes from a checked Evidence entry; there is no free-text citation path.
 */

import type { Claim } from "./verify";
import { shortQuote } from "./verify";

export type ReportSource = { id: number; title: string; url: string; domain: string; tier: 1 | 2 | 3; weight: number; published?: string | undefined; cluster: number };
export type ResearchReport = {
  question: string;
  scope: string;
  assumptions: string[];
  subquestions: string[];
  summary: string[]; // each sentence references claim ids like [C3]
  claims: Claim[];
  sources: ReportSource[];
  limitations: string[];
  metrics: { pagesFetched: number; pagesPerMin: number; rounds: number; coverage: number; seconds: number; dupUrl: number; dupContent: number; citationsChecked: number; citationsRejected: number };
  generatedAt: string;
};

const cite = (c: Claim) =>
  [...new Set(c.evidence.filter((e) => e.ok).map((e) => `[${e.sourceId}](${e.url})`))].join(" ");

/** Replaces [C3] markers with that claim's real citations; drops sentences that reference no known verified claim. */
export function renderSummary(summary: string[], claims: Claim[]): string[] {
  const byId = new Map(claims.map((c) => [c.id, c]));
  const out: string[] = [];
  for (const s of summary) {
    const ids = [...s.matchAll(/\[(C\d+)\]/g)].map((m) => m[1]!);
    const known = ids.map((id) => byId.get(id)).filter((c): c is Claim => !!c && c.status !== "Unverified");
    if (!known.length) continue;
    const text = s.replace(/\s*\[C\d+\]/g, "").trim();
    const tag = known.some((c) => c.status === "Disputed") ? " (disputed)" : "";
    const links = [...new Set(known.flatMap((c) => c.evidence.filter((e) => e.ok).map((e) => `[${e.sourceId}](${e.url})`)))];
    out.push(`${text}${tag} ${links.join(" ")}`.trim());
  }
  return out;
}

export function reportMarkdown(r: ResearchReport): string {
  const L: string[] = [];
  L.push(`# ${r.question}`, "", `Generated ${r.generatedAt} by Zeros Deep Research. Scope: ${r.scope}`, "");
  if (r.assumptions.length) { L.push("**Assumptions:** " + r.assumptions.join("; "), ""); }
  L.push("## Executive summary", "");
  const sum = renderSummary(r.summary, r.claims);
  if (sum.length) for (const s of sum) L.push(`- ${s}`); else L.push("- No finding reached Verified status, so no summary is given. See the findings below.");
  L.push("");
  L.push("## Key findings", "");
  r.subquestions.forEach((q, i) => {
    const cs = r.claims.filter((c) => c.subq === i && c.status !== "Unverified");
    L.push(`### ${i + 1}. ${q}`, "");
    if (!cs.length) { L.push("No supported finding. Listed under “What I could not verify”.", ""); return; }
    for (const c of cs.sort((a, b) => rank(a) - rank(b))) {
      L.push(`- **${c.confidence}** · ${c.status} · ${c.text} ${cite(c)}`);
      for (const e of c.evidence.filter((x) => x.ok).slice(0, 2)) L.push(`  - “${shortQuote(e.quote)}” (${e.domain}${e.published ? `, ${e.published.slice(0, 10)}` : ""}, tier ${e.tier})`);
    }
    L.push("");
  });
  const disputed = r.claims.filter((c) => c.status === "Disputed");
  L.push("## Contradictions", "");
  if (!disputed.length) L.push("None found among the sources read.");
  for (const c of disputed) {
    const against = c.contradictedBy.filter((e) => e.ok).map((e) => `[${e.sourceId}](${e.url}) “${shortQuote(e.quote)}”`).join("; ");
    L.push(`- ${c.text} ${cite(c)}${against ? ` — contradicted by ${against}` : ""}${c.cove && !c.cove.agrees ? ` — independent re-check answered: “${shortQuote(c.cove.answer, 25)}”` : ""}`);
  }
  L.push("", "## Limitations", "");
  for (const l of r.limitations) L.push(`- ${l}`);
  L.push("", "## What I could not verify", "");
  const unv = r.claims.filter((c) => c.status === "Unverified");
  if (!unv.length && r.subquestions.every((_, i) => r.claims.some((c) => c.subq === i && c.status === "Verified"))) L.push("Every sub-question has at least one verified finding.");
  for (const c of unv) L.push(`- ${c.text}${c.evidence.length ? ` (${c.evidence.map((e) => e.ok ? `only one non-primary source: ${e.domain}` : `${e.domain}: ${e.reason}`).join("; ")})` : ""}`);
  r.subquestions.forEach((q, i) => { if (!r.claims.some((c) => c.subq === i)) L.push(`- ${q}: no source in the time budget answered this.`); });
  L.push("", "## Sources", "");
  for (const s of r.sources) L.push(`${s.id}. [${s.title.replace(/[[\]]/g, "")}](${s.url}) — ${s.domain}, tier ${s.tier}${s.published ? `, ${s.published.slice(0, 10)}` : ""}`);
  const m = r.metrics;
  L.push("", "## Method", "", `${m.rounds} retrieval round(s), ${m.pagesFetched} pages read at ${m.pagesPerMin} pages/min (measured), ${m.dupUrl + m.dupContent} duplicates skipped, ${m.citationsChecked} evidence quotes checked programmatically (${m.citationsRejected} rejected), coverage ${Math.round(m.coverage * 100)}% of sub-questions, ${m.seconds}s total.`);
  return L.join("\n");
}

const rank = (c: Claim) => (c.confidence === "High" ? 0 : c.confidence === "Medium" ? 1 : 2);
