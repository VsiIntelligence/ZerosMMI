/**
 * Licence discipline at runtime (spec part 2.3): Commercial-safe mode.
 *
 *   ZEROS_COMMERCIAL_SAFE=1            turn the mode on (server setting, owner only; off by default)
 *   ZEROS_COMMERCIAL_ALLOW=a,b,c       model-name fragments the owner has cleared (a licence they hold, a model they verified)
 *
 * When the mode is on, a configured model is used only if it matches a registry entry that is verified permissive, or matches an
 * allow fragment. Everything else is skipped, INCLUDING models the registry does not know: the mode fails closed, because "not known
 * to be restricted" is not "known to be safe". Allow fragments win over registry entries, because the owner is the one who holds the
 * licence. Model names are never sent to browsers; the report below is for the owner's health page and terminal.
 */
import { MODELS, type LicenseClass, type ModelEntry } from "./registry.data";

export { MODELS, REGISTRY_VERIFIED_ON, REGISTRY_VERSION } from "./registry.data";
export type { LicenseClass, Mode, ModelEntry, Tier, Verified } from "./registry.data";

type Env = Record<string, string | undefined>;
const defaultEnv = (): Env => (typeof process !== "undefined" && process.env ? (process.env as Env) : {});
const list = (v: string | undefined): string[] => [...new Set((v ?? "").split(",").map((s) => s.trim().toLowerCase()).filter(Boolean))];

export const commercialSafeOn = (env: Env = defaultEnv()): boolean => /^(1|true|yes|on)$/i.test((env["ZEROS_COMMERCIAL_SAFE"] ?? "").trim());
export const commercialAllow = (env: Env = defaultEnv()): string[] => list(env["ZEROS_COMMERCIAL_ALLOW"]);

/** The registry entry a configured model name refers to (the longest matching fragment wins), or null when the name is unknown. */
export function classify(name: string, models: ModelEntry[] = MODELS): ModelEntry | null {
  const n = name.toLowerCase();
  let best: ModelEntry | null = null, bestLen = 0;
  for (const m of models) for (const frag of m.match) if (frag && n.includes(frag) && frag.length > bestLen) { best = m; bestLen = frag.length; }
  return best;
}

export type Verdict = { name: string; allowed: boolean; reason: string; licenseClass: LicenseClass | "unknown"; entry: ModelEntry | null };

/** The verdict for one configured model name under the given settings (`allowed` is always true when the mode is off). */
export function judge(name: string, env: Env = defaultEnv()): Verdict {
  const entry = classify(name), n = name.toLowerCase(), cls: LicenseClass | "unknown" = entry?.licenseClass ?? "unknown";
  if (!commercialSafeOn(env)) return { name, allowed: true, reason: "Commercial-safe mode is off", licenseClass: cls, entry };
  const cleared = commercialAllow(env).find((f) => n.includes(f));
  if (cleared) return { name, allowed: true, reason: `cleared by the owner (ZEROS_COMMERCIAL_ALLOW "${cleared}")`, licenseClass: cls, entry };
  if (!entry) return { name, allowed: false, reason: "not in the model registry, so its licence is unknown", licenseClass: cls, entry };
  if (entry.commercial) return { name, allowed: true, reason: `${entry.license}, verified (${entry.verified})`, licenseClass: cls, entry };
  const why = entry.licenseClass === "permissive" ? `licence looks permissive (${entry.license}) but was not verified (${entry.verified})` : entry.licenseClass === "unverified" ? "licence not verified" : `${entry.license}: ${entry.restrictions[0] ?? entry.licenseClass}`;
  return { name, allowed: false, reason: why, licenseClass: cls, entry };
}

/** Filters a configured model list. With the mode off it is returned unchanged (same order, same names). */
export function commercialModels(names: string[], env: Env = defaultEnv()): string[] {
  return commercialSafeOn(env) ? names.filter((n) => judge(n, env).allowed) : names;
}

export type CommercialReport = { enabled: boolean; allow: string[]; lists: { setting: string; allowed: string[]; blocked: { name: string; reason: string }[] }[]; warnings: string[] };

/** What the mode keeps and removes, per configured list. For the owner's health page and `scripts/commercial-check.mts`; never for clients. */
export function commercialReport(env: Env = defaultEnv()): CommercialReport {
  const settings = ["ZEROS_A_MODELS", "ZEROS_A_FAST_MODELS", "ZEROS_B_MODELS", "ZEROS_B_FAST_MODELS", "ZEROS_A_IMAGE_MODELS", "ZEROS_B_IMAGE_MODELS", "ZEROS_A_VOICE_MODELS", "ZEROS_I_MODELS", "ZEROS_I_MODEL"];
  const enabled = commercialSafeOn(env), lists = settings.filter((s) => (env[s] ?? "").trim()).map((setting) => {
    const names = [...new Set((env[setting] ?? "").split(",").map((x) => x.trim()).filter(Boolean))], verdicts = names.map((n) => judge(n, env));
    return { setting, allowed: verdicts.filter((v) => v.allowed).map((v) => v.name), blocked: verdicts.filter((v) => !v.allowed).map((v) => ({ name: v.name, reason: v.reason })) };
  });
  const warnings: string[] = [];
  if (enabled) for (const l of lists) if (l.blocked.length && !l.allowed.length) warnings.push(`${l.setting}: every model is blocked, so this service will not be used. Add the names you have cleared to ZEROS_COMMERCIAL_ALLOW, or turn the mode off.`);
  return { enabled, allow: commercialAllow(env), lists, warnings };
}

export const TIERS = ["T0", "T1", "T2", "T3"] as const;
export const TIER_LABELS: Record<(typeof TIERS)[number], string> = { T0: "CPU only", T1: "8 to 12 GB VRAM", T2: "16 to 24 GB", T3: "48 GB or more / multi-GPU" };

/** The models of a mode that run on a tier (a model of tier Tn runs on every tier from Tn up). */
export const modelsFor = (mode: ModelEntry["mode"], tier: (typeof TIERS)[number], models: ModelEntry[] = MODELS): ModelEntry[] => models.filter((m) => m.mode === mode && TIERS.indexOf(m.tier) <= TIERS.indexOf(tier));

/** Modes that have no verified commercial-safe model yet: the honest gaps Commercial-safe mode cannot fill from the registry alone. */
export const commercialGaps = (models: ModelEntry[] = MODELS): ModelEntry["mode"][] => (["reasoning", "image", "3d", "video", "music", "speech", "tools"] as const).filter((mode) => !models.some((m) => m.mode === mode && m.commercial));
