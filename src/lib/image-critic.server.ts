/**
 * Image quality gate: a vision critic (engine A, already configured) scores each picture against a fixed checklist and reads any
 * visible text (OCR). Requested text (anything the user put in quotes) must be spelled exactly. A failing picture gets a revised
 * prompt and is regenerated, at most `maxRounds` times; the best round is kept and, if it still fails, it is labelled "draft".
 *
 * Also embeds AI-generation provenance (XMP with IPTC DigitalSourceType = trainedAlgorithmicMedia) into PNG and JPEG files.
 * Note: this is XMP disclosure metadata, not a cryptographically signed C2PA manifest (signing needs a certificate Zeros does not have).
 */

import { engineJson, type ImageInput } from "@/lib/engine.server";

export const CHECKS = ["subject", "composition", "artifacts", "text", "style", "unwanted"] as const;
export type CheckName = (typeof CHECKS)[number];
export type Critique = { scores: Record<CheckName, number>; ocr: string; issues: string[]; revisedPrompt: string; pass: boolean; textOk: boolean };
export type CriticReport = { status: "pass" | "draft" | "unchecked"; rounds: number; best: Critique | null; notes: string[] };

/** Text the user explicitly asked to appear in the picture ("a sign that says \"OPEN\""). */
export function requestedText(prompt: string): string[] {
  return [...prompt.matchAll(/["“]([^"”]{1,60})["”]/g)].map((m) => m[1]!.trim()).filter(Boolean);
}

const norm = (s: string) => s.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
export function textMatches(wanted: string[], ocr: string): boolean {
  const seen = ` ${norm(ocr)} `;
  return wanted.every((w) => seen.includes(` ${norm(w)} `));
}

export const PASS_MARK = 7;
export function judge(scores: Partial<Record<CheckName, number>>, wanted: string[], ocr: string): { pass: boolean; textOk: boolean; scores: Record<CheckName, number> } {
  const s = Object.fromEntries(CHECKS.map((k) => [k, Math.max(0, Math.min(10, Number(scores[k] ?? 0)))])) as Record<CheckName, number>;
  const textOk = wanted.length ? textMatches(wanted, ocr) : true;
  if (!wanted.length) s.text = Math.max(s.text, 10); // nothing to read, nothing to fail
  const pass = textOk && CHECKS.every((k) => s[k] >= PASS_MARK);
  return { pass, textOk, scores: s };
}

/** An issue that describes broken lettering. */
export const textDefect = (issue: string): boolean => /misspel|garbl|gibberish|illegible|typo|nonsens|malformed (text|letter)|wrong (text|letter|spelling)|reads ['"‘“][^'"’”]+['"’”] instead|instead of ['"‘“]/i.test(issue);

const total = (c: Critique) => CHECKS.reduce((a, k) => a + c.scores[k], 0) + (c.textOk ? 10 : 0);

export async function critique(prompt: string, image: ImageInput, timeoutMs = 20_000): Promise<Critique | null> {
  const wanted = requestedText(prompt);
  const out = await engineJson<{ scores?: Partial<Record<CheckName, number>>; ocr?: string; issues?: string[]; revisedPrompt?: string }>(
    "You are a strict art director checking a generated picture against its brief. Score 0-10 each: subject (every requested subject/attribute present and correct), " +
      "composition (framing, balance, nothing important cropped), artifacts (anatomy, hands, faces, warped geometry, smears; 10 = none), text (requested text spelled exactly and legible; 10 if none requested), " +
      "style (medium, palette, lighting and mood as asked), unwanted (no watermark, logo, signature or stray text that was not asked for; 10 = clean). " +
      "ocr: transcribe ALL visible text exactly (empty string if none). issues: short concrete problems. revisedPrompt: the brief rewritten to fix the issues (keep everything the user asked for). " +
      "Return JSON {scores:{subject,composition,artifacts,text,style,unwanted}, ocr, issues:string[], revisedPrompt}.",
    `Brief: ${prompt}${wanted.length ? `\nText that must appear exactly: ${wanted.map((w) => `"${w}"`).join(", ")}` : ""}`,
    { images: [image], maxTokens: 900, temperature: 0, timeoutMs },
  ).catch(() => null);
  if (!out?.scores) return null;
  const ocr = typeof out.ocr === "string" ? out.ocr.slice(0, 500) : "";
  const issues = (out.issues ?? []).filter((x): x is string => typeof x === "string").map((x) => x.slice(0, 160)).slice(0, 6);
  // The model sometimes notices garbled lettering in its issues yet still scores it high: its own words override its score.
  const scores = { ...out.scores };
  if (issues.some(textDefect)) scores.text = Math.min(Number(scores.text ?? 0), 6);
  if (issues.some((i) => /watermark|signature|logo|stray text/i.test(i))) scores.unwanted = Math.min(Number(scores.unwanted ?? 0), 6);
  const j = judge(scores, wanted, ocr);
  if (!j.textOk) issues.unshift(`Requested text not read back exactly (read: "${ocr.slice(0, 80)}")`);
  return { ...j, ocr, issues, revisedPrompt: typeof out.revisedPrompt === "string" && out.revisedPrompt.length > 12 ? out.revisedPrompt.slice(0, 900) : prompt };
}

const b64 = (bytes: Uint8Array): string => {
  let s = "";
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(s);
};

/**
 * Runs the critic loop. `regenerate` makes a new picture from a revised prompt. Stops at the first pass, when the time budget is
 * used, or after maxRounds critiques.
 */
export async function criticLoop<T extends { bytes: Uint8Array; mimeType: string }>(
  prompt: string,
  first: T,
  regenerate: (revised: string) => Promise<T | null>,
  opts: { maxRounds?: number; budgetMs?: number } = {},
): Promise<{ image: T; report: CriticReport }> {
  const deadline = Date.now() + (opts.budgetMs ?? 60_000);
  const maxRounds = opts.maxRounds ?? 3;
  if (!/^image\/(png|jpeg|webp)$/.test(first.mimeType)) return { image: first, report: { status: "unchecked", rounds: 0, best: null, notes: ["Illustration fallback: not checked by the critic."] } };
  let best: { image: T; c: Critique } | null = null;
  let current = first;
  const notes: string[] = [];
  let rounds = 0;
  let brief = prompt;
  while (rounds < maxRounds && Date.now() < deadline - 8_000) {
    rounds++;
    const c = await critique(prompt, { mimeType: current.mimeType, data: b64(current.bytes) }, Math.min(25_000, deadline - Date.now()));
    if (!c) { notes.push(`Round ${rounds}: critic unavailable.`); break; }
    if (!best || total(c) > total(best.c)) best = { image: current, c };
    if (c.pass) { notes.push(`Round ${rounds}: passed every check.`); break; }
    notes.push(`Round ${rounds}: ${c.issues.slice(0, 3).join("; ") || "below the pass mark"}.`);
    if (rounds >= maxRounds || Date.now() > deadline - 30_000) break;
    brief = c.revisedPrompt || brief;
    const next = await regenerate(brief).catch(() => null);
    if (!next) { notes.push("Regeneration failed; kept the best picture so far."); break; }
    current = next;
  }
  if (!best) return { image: first, report: { status: "unchecked", rounds, best: null, notes } };
  return { image: best.image, report: { status: best.c.pass ? "pass" : "draft", rounds, best: best.c, notes } };
}

/* ------------------------------------------------------------------ provenance metadata */

export function xmpPacket(prompt: string, when = new Date()): string {
  const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  return `<?xpacket begin="\uFEFF" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="" xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/" xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/" Iptc4xmpExt:DigitalSourceType="http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia" xmp:CreatorTool="Zeros (ZerosX2.0 by VsiStudio)" xmp:CreateDate="${when.toISOString()}"><dc:description><rdf:Alt><rdf:li xml:lang="x-default">AI-generated image. Prompt: ${esc(prompt.slice(0, 400))}</rdf:li></rdf:Alt></dc:description></rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end="r"?>`;
}

const CRC_TABLE = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
export function crc32(bytes: Uint8Array): number { let c = 0xffffffff; for (const b of bytes) c = CRC_TABLE[(c ^ b) & 0xff]! ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; }

/** Inserts an iTXt "XML:com.adobe.xmp" chunk right after IHDR. */
export function pngWithXmp(png: Uint8Array, xmp: string): Uint8Array {
  if (png.length < 33 || png[1] !== 0x50 || png[2] !== 0x4e || png[3] !== 0x47) return png;
  const enc = new TextEncoder();
  const data = new Uint8Array([...enc.encode("XML:com.adobe.xmp"), 0, 0, 0, 0, 0, ...enc.encode(xmp)]);
  const type = enc.encode("iTXt");
  const chunk = new Uint8Array(12 + data.length);
  const dv = new DataView(chunk.buffer);
  dv.setUint32(0, data.length);
  chunk.set(type, 4); chunk.set(data, 8);
  dv.setUint32(8 + data.length, crc32(chunk.subarray(4, 8 + data.length)));
  const ihdrEnd = 8 + 8 + new DataView(png.buffer, png.byteOffset).getUint32(8) + 4;
  const out = new Uint8Array(png.length + chunk.length);
  out.set(png.subarray(0, ihdrEnd)); out.set(chunk, ihdrEnd); out.set(png.subarray(ihdrEnd), ihdrEnd + chunk.length);
  return out;
}

/** Inserts an APP1 XMP segment right after SOI. */
export function jpegWithXmp(jpg: Uint8Array, xmp: string): Uint8Array {
  if (jpg[0] !== 0xff || jpg[1] !== 0xd8) return jpg;
  const enc = new TextEncoder();
  const body = new Uint8Array([...enc.encode("http://ns.adobe.com/xap/1.0/"), 0, ...enc.encode(xmp)]);
  if (body.length + 2 > 0xffff) return jpg;
  const seg = new Uint8Array(4 + body.length);
  seg[0] = 0xff; seg[1] = 0xe1; seg[2] = ((body.length + 2) >> 8) & 0xff; seg[3] = (body.length + 2) & 0xff;
  seg.set(body, 4);
  const out = new Uint8Array(jpg.length + seg.length);
  out.set(jpg.subarray(0, 2)); out.set(seg, 2); out.set(jpg.subarray(2), 2 + seg.length);
  return out;
}

export function withProvenance(bytes: Uint8Array, mimeType: string, prompt: string): Uint8Array {
  const xmp = xmpPacket(prompt);
  if (mimeType === "image/png") return pngWithXmp(bytes, xmp);
  if (mimeType === "image/jpeg") return jpegWithXmp(bytes, xmp);
  return bytes;
}
