// What would Commercial-safe mode keep and remove for the CURRENT settings? Run it with the same environment as the server:
//   ZEROS_COMMERCIAL_SAFE=1 npx tsx scripts/commercial-check.mts
// Prints model names, so run it on your own terminal only (names are never sent to browsers). Exits 1 when a service would be left with no model.
import { commercialReport } from "../src/lib/models/registry.ts";
const r = commercialReport();
console.log(`Commercial-safe mode is ${r.enabled ? "ON" : "OFF"}${r.allow.length ? `; cleared by you: ${r.allow.join(", ")}` : ""}`);
if (!r.lists.length) console.log("No model lists are set in this environment (ZEROS_A_MODELS, ZEROS_B_MODELS, ZEROS_I_MODELS ...).");
for (const l of r.lists) {
  console.log(`\n${l.setting}`);
  for (const n of l.allowed) console.log(`  keep    ${n}`);
  for (const b of l.blocked) console.log(`  ${r.enabled ? "REMOVE" : "would be removed"}  ${b.name}  (${b.reason})`);
}
for (const w of r.warnings) console.log(`\nWARNING: ${w}`);
process.exit(r.warnings.length ? 1 : 0);
