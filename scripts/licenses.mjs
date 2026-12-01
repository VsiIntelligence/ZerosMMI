#!/usr/bin/env node
/**
 * Builds the machine-readable license manifest (licenses.json) from installed production dependencies, plus the fonts and
 * external services Zeros uses, and checks Commercial-safe mode: no copyleft (GPL/AGPL/LGPL/SSPL) or non-commercial (NC) license.
 *   node scripts/licenses.mjs            write licenses.json
 *   node scripts/licenses.mjs --check    also exit 1 when Commercial-safe mode is violated
 */
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { join } from "node:path";

const root = process.cwd();
const lock = JSON.parse(readFileSync(join(root, "package-lock.json"), "utf8"));
const RISKY = /\b(A?GPL|LGPL|SSPL|CC-BY-NC|NC-|Commons-Clause|BUSL|Elastic)\b/i;
const packages = [];
for (const [path, meta] of Object.entries(lock.packages ?? {})) {
  if (!path.startsWith("node_modules/") || meta.dev || meta.devOptional) continue;
  const name = path.replace(/^.*node_modules\//, "");
  let license = meta.license;
  const pj = join(root, path, "package.json");
  if (!license && existsSync(pj)) { try { const p = JSON.parse(readFileSync(pj, "utf8")); license = p.license ?? (Array.isArray(p.licenses) ? p.licenses.map((l) => l.type).join(" OR ") : undefined); } catch { /* unreadable */ } }
  // "(MIT OR GPL-3.0)" lets us pick MIT: an OR expression is safe when any alternative is safe.
  const safe = (expr) => expr.replace(/[()]/g, "").split(/\s+OR\s+/i).some((alt) => !RISKY.test(alt) && !/UNLICENSED/i.test(alt));
  packages.push({ name, version: meta.version, license: license ?? "UNKNOWN", commercialSafe: !!license && safe(license) });
}
packages.sort((a, b) => a.name.localeCompare(b.name));
const fontsSrc = readFileSync(join(root, "src/lib/web/fonts.ts"), "utf8");
const fonts = [...fontsSrc.matchAll(/family: "([^"]+)"/g)].map((m) => ({ name: m[1], source: "Google Fonts", license: "OFL-1.1", commercialSafe: true }));
const services = [
  { name: "Engine A (text, vision, image, TTS)", use: "reasoning, critics, pictures, voice", license: "provider terms of service; outputs owned by the user per provider terms", commercialSafe: "check provider terms for your plan" },
  { name: "Engine B (text, speech-to-text)", use: "reasoning fallback, transcription", license: "provider terms of service", commercialSafe: "check provider terms for your plan" },
  { name: "Engine I (pictures)", use: "image generation", license: "provider and per-model terms", commercialSafe: "depends on the model; some models are non-commercial" },
  { name: "r.jina.ai reader, DuckDuckGo, Bing RSS, Google News RSS, Wikipedia REST, arXiv API", use: "keyless web search and page reading", license: "public endpoints; Wikipedia text CC BY-SA (attributed by citation); arXiv metadata CC0", commercialSafe: "subject to each site's terms and robots.txt" },
  { name: "Supabase, Firebase Auth, PayPal, Composio", use: "data, sign-in, billing, app connections", license: "provider terms of service", commercialSafe: "yes (commercial SaaS)" },
];
const risky = packages.filter((p) => !p.commercialSafe);
const manifest = { generatedAt: new Date().toISOString(), commercialSafeMode: { violations: risky.map((p) => `${p.name}@${p.version} (${p.license})`) }, counts: { packages: packages.length, fonts: fonts.length }, packages, fonts, services };
writeFileSync(join(root, "licenses.json"), JSON.stringify(manifest, null, 2));
const byLicense = {};
for (const p of packages) byLicense[p.license] = (byLicense[p.license] ?? 0) + 1;
console.log(`licenses.json: ${packages.length} production packages, ${fonts.length} fonts.`);
console.log(Object.entries(byLicense).sort((a, b) => b[1] - a[1]).map(([l, n]) => `  ${l}: ${n}`).join("\n"));
if (risky.length) console.log(`Commercial-safe review needed for:\n  ${manifest.commercialSafeMode.violations.join("\n  ")}`);
if (process.argv.includes("--check") && risky.length) process.exit(1);
