// Generates models/registry.json (machine-readable manifest) and docs/MODEL_REGISTRY.md from src/lib/models/registry.data.ts.
//   npx tsx scripts/gen-model-registry.mts           write both files
//   npx tsx scripts/gen-model-registry.mts --check   exit 1 when either file has drifted from the data (CI and tests use this)
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { MODELS, REGISTRY_VERIFIED_ON, REGISTRY_VERSION, TIERS, TIER_LABELS, commercialGaps, modelsFor, type ModelEntry } from "../src/lib/models/registry.ts";

export function manifest(): string {
  return JSON.stringify({ version: REGISTRY_VERSION, verifiedOn: REGISTRY_VERIFIED_ON, note: "Generated from src/lib/models/registry.data.ts. Do not edit by hand.", tiers: TIERS.map((t) => ({ tier: t, label: TIER_LABELS[t] })), models: MODELS }, null, 2) + "\n";
}

const modeNames: Record<ModelEntry["mode"], string> = { reasoning: "Reasoning (the brain)", image: "Images", "3d": "3D", video: "Video", music: "Music", speech: "Speech", tools: "Pipeline tools" };
const cell = (s: string): string => s.replace(/\|/g, "\\|");

export function markdown(): string {
  const out: string[] = [];
  out.push("# Model registry", "", `Generated from \`src/lib/models/registry.data.ts\` (do not edit by hand; run \`npx tsx scripts/gen-model-registry.mts\`). Machine-readable copy: \`models/registry.json\`. Facts last checked ${REGISTRY_VERIFIED_ON}.`, "");
  out.push("## How far to trust each row", "", "| Level | Meaning |", "|---|---|", "| model-card | the licence or VRAM text was read on the official model card or licence file |", "| secondary | confirmed by independent third-party write-ups, not the primary text |", "| project | stated in this project's own documentation |", "| spec | taken from the product spec and **not** checked |", "| knowledge | from general knowledge and **not** checked on the date above |", "", "A model counts as **commercial-safe** only when its licence is permissive **and** verified at model-card, secondary or project level. Everything else is excluded from Commercial-safe mode until someone reads its model card and updates the registry.", "");
  for (const mode of Object.keys(modeNames) as ModelEntry["mode"][]) {
    const rows = MODELS.filter((m) => m.mode === mode);
    if (!rows.length) continue;
    out.push(`## ${modeNames[mode]}`, "", "| Model | Role | Licence | Commercial-safe | VRAM | Tier | Checked | Source |", "|---|---|---|---|---|---|---|---|");
    for (const m of rows) out.push(`| ${cell(m.name)} | ${m.role} | ${cell(m.license)} (${m.licenseClass}) | ${m.commercial ? "yes" : "no"} | ${m.vramGb === null ? "not verified" : `${m.vramGb} GB`} | ${m.tier} | ${m.verified} | ${m.source.startsWith("http") ? `[link](${m.source})` : cell(m.source)} |`);
    out.push("");
    for (const m of rows) if (m.restrictions.length) out.push(`- **${m.name}**: ${m.restrictions.map(cell).join("; ")}.`);
    out.push("");
  }
  out.push("## Hardware tiers", "", "A model of tier Tn runs on every tier from Tn upward. Where a row shows no verified VRAM figure, its tier is a planning estimate, not a measurement. This matrix is for the optional self-hosted GPU worker; the hosted product reaches text, vision, images and voice through its configured engines and draws music, video and 3D previews in the app.", "", "| Mode | " + TIERS.map((t) => `${t} (${TIER_LABELS[t]})`).join(" | ") + " |", "|---|" + TIERS.map(() => "---").join("|") + "|");
  for (const mode of Object.keys(modeNames) as ModelEntry["mode"][]) {
    const cells = TIERS.map((t) => { const ms = modelsFor(mode, t).filter((m) => m.role !== "tool" || mode === "tools" || mode === "speech"); return ms.length ? ms.map((m) => m.name).join(", ") : "queued, or the in-app engine"; });
    out.push(`| ${modeNames[mode]} | ${cells.map(cell).join(" | ")} |`);
  }
  const gaps = commercialGaps();
  out.push("", "## Commercial-safe mode", "", "Set `ZEROS_COMMERCIAL_SAFE=1` (a server setting; off by default). Every configured model list (`ZEROS_A_MODELS`, `ZEROS_A_FAST_MODELS`, `ZEROS_B_MODELS`, `ZEROS_B_FAST_MODELS`, `ZEROS_A_IMAGE_MODELS`, `ZEROS_B_IMAGE_MODELS`, `ZEROS_A_VOICE_MODELS`, `ZEROS_I_MODELS`) and every model an engine reports is then filtered: a model is used only if the registry shows it as commercial-safe, or if its name contains a fragment listed in `ZEROS_COMMERCIAL_ALLOW` (comma-separated; for models whose licence you have checked or hold). **Unknown models are blocked** (the mode fails closed). When a whole list is blocked, that service stops being used and the owner health report says so.", "", "Run `npx tsx scripts/commercial-check.mts` to see what the mode would keep and remove for the current settings.", "");
  out.push(`Modes with no verified commercial-safe model in the registry yet: ${gaps.length ? gaps.join(", ") : "none"}. For those, check the provider terms of the model you use and list it in \`ZEROS_COMMERCIAL_ALLOW\`.`, "");
  return out.join("\n");
}

/** The download script: one guarded line per primary model with a repository, for the chosen tier. Checksums are not recorded yet (see the docs). */
export function downloadScript(): string {
  const lines = ["#!/usr/bin/env bash", "# Generated from src/lib/models/registry.data.ts by scripts/gen-model-registry.mts. Do not edit by hand.",
    "# Fetches the PRIMARY model of each mode that has a repository. Read each model's licence before use (docs/MODEL_REGISTRY.md).", "set -euo pipefail",
    'if ! command -v huggingface-cli >/dev/null 2>&1; then echo "install huggingface_hub first: pip install -U huggingface_hub" >&2; exit 1; fi'];
  for (const m of MODELS.filter((x) => x.role === "primary" && x.download)) {
    lines.push(`echo "== ${m.name} (${m.license}, ${m.vramGb === null ? "VRAM not verified" : `${m.vramGb} GB`}, commercial-safe: ${m.commercial ? "yes" : "no"})"`);
    lines.push(m.download as string);
  }
  lines.push('echo "checksums are not recorded yet: add sha256 values after reading each model card"');
  return lines.join("\n") + "\n";
}

const files: [string, string][] = [["models/registry.json", manifest()], ["docs/MODEL_REGISTRY.md", markdown()], ["scripts/download-models.sh", downloadScript()]];
if (process.argv[1]?.endsWith("gen-model-registry.mts")) {
  if (process.argv.includes("--check")) {
    const drift = files.filter(([p, c]) => !existsSync(p) || readFileSync(p, "utf8") !== c).map(([p]) => p);
    if (drift.length) { console.error(`out of date: ${drift.join(", ")} (run npx tsx scripts/gen-model-registry.mts)`); process.exit(1); }
    console.log("model registry files are in sync");
  } else { for (const [p, c] of files) writeFileSync(p, c); console.log("wrote models/registry.json and docs/MODEL_REGISTRY.md"); }
}
