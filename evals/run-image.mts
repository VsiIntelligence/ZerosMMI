/** Generates one picture with the configured keys, runs the critic loop, writes the file with provenance. Usage: npx tsx evals/run-image.mts "prompt" */
import { nativeImageBytes } from "../src/lib/engine.server";
import { generateEngineImage, imageEngineConfigured } from "../src/lib/image-engine.server";
import { criticLoop, withProvenance } from "../src/lib/image-critic.server";
import { writeFileSync, mkdirSync } from "node:fs";
const prompt = process.argv[2] ?? 'A cozy bookshop storefront at dusk with a hand-painted sign that says "OPEN LATE", warm window light, 35mm photo';
const t0 = Date.now();
const make = async (p: string) => (imageEngineConfigured() ? await generateEngineImage(p, { budgetMs: 40_000, referrer: process.env["ZEROS_REFERRER"] ?? "zeros-ai.pages.dev" }).catch((e) => { console.error(String(e)); return null; }) : null) ?? (await nativeImageBytes(p, 40_000).catch(() => null));
const first = await make(prompt);
if (!first) { console.log(JSON.stringify({ error: "no picture service answered" })); process.exit(1); }
const { image, report } = await criticLoop(prompt, first, make, { maxRounds: 3, budgetMs: 150_000 });
mkdirSync("evals/results", { recursive: true });
const ext = image.mimeType === "image/jpeg" ? "jpg" : "png";
const file = `evals/results/image-${Date.now()}.${ext}`;
writeFileSync(file, withProvenance(image.bytes, image.mimeType, prompt));
console.log(JSON.stringify({ file, seconds: (Date.now() - t0) / 1000, ...report }, null, 1));
