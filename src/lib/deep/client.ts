/** Browser side of Deep Research: streams progress events from /api/research. */
import { authHeaders } from "@/lib/auth-token";
import type { ResearchEvent } from "./research.server";

export type { ResearchEvent };

export async function streamResearch(question: string, onEvent: (e: ResearchEvent) => void, opts: { skipClarify?: boolean; signal?: AbortSignal } = {}): Promise<void> {
  const res = await fetch("/api/research", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(await authHeaders()) },
    body: JSON.stringify({ question, ...(opts.skipClarify ? { skipClarify: true } : {}) }),
    ...(opts.signal ? { signal: opts.signal } : {}),
  });
  if (!res.ok || !res.body) {
    const text = await res.text().catch(() => "");
    let msg = `Deep Research failed (${res.status}).`;
    try { const j = JSON.parse(text) as { error?: string }; if (j.error) msg = j.error; } catch { /* plain text */ }
    throw new Error(msg);
  }
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    const parts = buf.split("\n\n");
    buf = parts.pop() ?? "";
    for (const p of parts) {
      const line = p.split("\n").find((l) => l.startsWith("data:"));
      if (!line) continue;
      const payload = line.slice(5).trim();
      if (payload === "[DONE]") return;
      try { onEvent(JSON.parse(payload) as ResearchEvent); } catch { /* skip malformed */ }
    }
  }
}

/** Markdown shown while research runs ("live" view): plan, stages done, counts. */
export function progressMarkdown(state: { plan?: { scope: string; subquestions: string[]; assumptions: string[] }; stages: string[]; sources?: { count: number; pagesPerMin: number; round: number }; claims?: { verified: number; disputed: number; unverified: number; coverage: number } }): string {
  const L: string[] = ["**Deep Research in progress**", ""];
  if (state.plan) {
    L.push(`Scope: ${state.plan.scope}`, "");
    if (state.plan.assumptions.length) L.push(`Assumptions: ${state.plan.assumptions.join("; ")}`, "");
    L.push("Sub-questions:", ...state.plan.subquestions.map((q, i) => `${i + 1}. ${q}`), "");
  }
  if (state.sources) L.push(`Sources read: ${state.sources.count} (round ${state.sources.round}, ${state.sources.pagesPerMin} pages/min measured)`);
  if (state.claims) L.push(`Claims: ${state.claims.verified} verified, ${state.claims.disputed} disputed, ${state.claims.unverified} unverified · coverage ${Math.round(state.claims.coverage * 100)}%`);
  if (state.stages.length) L.push("", ...state.stages.map((s, i) => `${i === state.stages.length - 1 ? "→" : "✓"} ${s}`));
  return L.join("\n");
}
