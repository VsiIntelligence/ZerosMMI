/**
 * Programmatic evidence checks for Deep Research. A claim only counts as supported when its quoted evidence is really present
 * in the text we fetched, shares enough content words with the claim, and contains every number the claim states. Status:
 *   Verified   - supported by 2+ independent sources, or by 1 primary (tier 1) source
 *   Disputed   - a supported source contradicts it, or the independent re-check (CoVe) disagreed
 *   Unverified - anything else
 */

import type { Tier } from "./scoring";

export type Evidence = { sourceId: number; quote: string };
export type CheckedEvidence = Evidence & { ok: boolean; reason: string; url: string; domain: string; tier: Tier; cluster: number; published?: string | undefined };
export type ClaimStatus = "Verified" | "Disputed" | "Unverified";
export type Confidence = "High" | "Medium" | "Low";
export type Claim = {
  id: string; subq: number; text: string; evidence: CheckedEvidence[]; contradictedBy: CheckedEvidence[];
  status: ClaimStatus; confidence: Confidence; cove?: { question: string; answer: string; agrees: boolean } | undefined;
};

const STOP = new Set("a an the of and or to in on for by with as at from is are was were be been being that this these those it its into than then which who whom whose what when where why how not no can could may might will would should has have had do does did over under about after before more most less least also such their there they them our we you your his her he she i".split(" "));

export const normText = (t: string) => t.toLowerCase().normalize("NFKC").replace(/[\u2018\u2019]/g, "'").replace(/[\u201c\u201d]/g, '"').replace(/[^\p{L}\p{N}%.$€£₹\s'-]/gu, " ").replace(/\s+/g, " ").trim();
export const contentWords = (t: string) => normText(t).split(" ").filter((w) => w.length > 2 && !STOP.has(w));
export const numbersIn = (t: string) => (t.match(/\d[\d,]*(?:\.\d+)?/g) ?? []).map((n) => n.replace(/,/g, "")).filter((n) => n.length > 0 && !/^0+$/.test(n));

/** True when the quote appears in the page, allowing whitespace/punctuation/case differences, or 85% of its words in order-ish. */
export function quoteInText(quote: string, page: string): boolean {
  const q = normText(quote), p = normText(page);
  if (q.length < 12) return false;
  if (p.includes(q)) return true;
  // tolerate ellipses and small edits: every 6-word window of the quote must mostly appear
  const words = q.split(" ");
  if (words.length < 6) return false;
  let hit = 0, total = 0;
  for (let i = 0; i + 6 <= words.length; i += 3) { total++; if (p.includes(words.slice(i, i + 6).join(" "))) hit++; }
  return total > 0 && hit / total >= 0.85;
}

/** Checks one piece of evidence for one claim against the fetched page body. */
export function checkEvidence(claim: string, quote: string, page: string): { ok: boolean; reason: string } {
  if (!page) return { ok: false, reason: "page text not fetched" };
  if (!quoteInText(quote, page)) return { ok: false, reason: "quote not found in fetched page" };
  const cw = new Set(contentWords(claim));
  const qw = new Set(contentWords(quote));
  let overlap = 0;
  for (const w of cw) if (qw.has(w) || [...qw].some((x) => x.length > 4 && (x.startsWith(w.slice(0, 5)) || w.startsWith(x.slice(0, 5))))) overlap++;
  const ratio = cw.size ? overlap / cw.size : 0;
  if (ratio < 0.3) return { ok: false, reason: `quote shares too few words with the claim (${Math.round(ratio * 100)}%)` };
  const pageNums = new Set(numbersIn(quote + " " + page.slice(0, 200000)));
  const missing = numbersIn(claim).filter((n) => !pageNums.has(n));
  if (missing.length) return { ok: false, reason: `number(s) ${missing.join(", ")} not in the source` };
  return { ok: true, reason: "quote found; words and numbers match" };
}

export function independentCount(ev: CheckedEvidence[]): number {
  return new Set(ev.filter((e) => e.ok).map((e) => e.cluster)).size;
}

export function decideStatus(c: Pick<Claim, "evidence" | "contradictedBy" | "cove">): { status: ClaimStatus; confidence: Confidence } {
  const good = c.evidence.filter((e) => e.ok);
  const contra = c.contradictedBy.filter((e) => e.ok);
  const indep = independentCount(good);
  const primary = good.some((e) => e.tier === 1);
  if (contra.length || (c.cove && !c.cove.agrees)) return { status: "Disputed", confidence: "Low" };
  if (indep >= 2 || primary) {
    const high = (primary && indep >= 2) || indep >= 3;
    return { status: "Verified", confidence: high ? "High" : "Medium" };
  }
  return { status: "Unverified", confidence: "Low" };
}

/** Quotes shown to readers are capped at 15 words (copyright: short excerpts only). */
export function shortQuote(q: string, max = 15): string {
  const w = q.replace(/\s+/g, " ").trim().split(" ");
  return w.length <= max ? w.join(" ") : `${w.slice(0, max).join(" ")}…`;
}

/** Share of sub-questions that have at least one Verified claim. */
export function coverage(subqs: number, claims: Claim[]): number {
  if (!subqs) return 0;
  const covered = new Set(claims.filter((c) => c.status === "Verified").map((c) => c.subq));
  return covered.size / subqs;
}
