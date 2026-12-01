/**
 * Model registry and Commercial-safe mode (spec parts 2.3, 3, 10).
 *   npx tsx tests/model-registry.mts          (no network, no API keys)
 */
import { readFileSync } from "node:fs";
import { MODELS, TIERS, classify, commercialAllow, commercialGaps, commercialModels, commercialReport, commercialSafeOn, judge, modelsFor, type ModelEntry } from "../src/lib/models/registry.ts";
import { engineCatalog } from "../src/lib/zeros-models.server.ts";
import { imageEngineConfigured } from "../src/lib/image-engine.server.ts";
import { downloadScript, manifest, markdown } from "../scripts/gen-model-registry.mts";

let pass = 0, fail = 0;
const check = (name: string, ok: boolean, detail = "") => { if (ok) pass++; else fail++; console.log(`${ok ? "PASS" : "FAIL"}  ${name}${!ok && detail ? `  [${String(detail).slice(0, 300)}]` : ""}`); };
const section = (s: string) => console.log(`\n== ${s}`);
const on = { ZEROS_COMMERCIAL_SAFE: "1" }, off = {};
const get = (id: string): ModelEntry => MODELS.find((m) => m.id === id)!;

section("Registry integrity");
check("every entry has a unique id and the required fields", new Set(MODELS.map((m) => m.id)).size === MODELS.length && MODELS.every((m) => m.id && m.name && m.license && m.repo && m.notes && m.match.length > 0 && m.verifiedOn === "2026-11-19"));
check("match fragments are lower-case and non-trivial (they identify models inside configured names)", MODELS.every((m) => m.match.every((f) => f === f.toLowerCase() && f.length >= 4)));
check("tiers and modes are valid, and VRAM is a number or explicitly not verified (null)", MODELS.every((m) => (TIERS as readonly string[]).includes(m.tier) && (m.vramGb === null || (typeof m.vramGb === "number" && m.vramGb > 0 && m.vramGb <= 200))));
check("commercial-safe means permissive AND verified: spec- and knowledge-level facts are never enough", MODELS.every((m) => !m.commercial || (m.licenseClass === "permissive" && ["model-card", "secondary", "project"].includes(m.verified))) && MODELS.filter((m) => m.verified === "spec" || m.verified === "knowledge").every((m) => !m.commercial));
check("restricted, non-commercial and unverified licences always list why", MODELS.filter((m) => m.licenseClass !== "permissive").every((m) => m.restrictions.length > 0));
check("model-card and secondary rows carry a real source URL", MODELS.filter((m) => m.verified === "model-card" || m.verified === "secondary").every((m) => /^https:\/\//.test(m.source)));
check("every fragment resolves to its own entry (no entry shadows another by accident)", MODELS.every((m) => m.match.every((f) => { const hit = classify(`vendor/${f}-test`); return hit !== null && (hit.id === m.id || hit.match.some((g) => g.length >= f.length && `vendor/${f}-test`.includes(g))); })));

section("Facts checked against official sources on 2026-11-19");
check("TRELLIS.2-4B: MIT, 24 GB NVIDIA, model card, the 3D primary and commercial-safe", (() => { const m = get("trellis-2-4b"); return m.license === "MIT" && m.vramGb === 24 && m.verified === "model-card" && m.role === "primary" && m.mode === "3d" && m.commercial && /huggingface\.co\/microsoft\/TRELLIS\.2-4B/.test(m.source); })());
check("Hunyuan3D 2.1: restricted: excludes EU, UK and South Korea, 1M monthly users, about 29 GB for shape plus paint", (() => { const m = get("hunyuan3d-2.1"); const r = m.restrictions.join(" "); return m.licenseClass === "restricted" && !m.commercial && /European Union.*United Kingdom.*South Korea/.test(r) && /1 million monthly active users/.test(r) && m.vramGb === 29; })());
check("LTX-2.x: restricted by a USD 10M revenue threshold, so it is excluded from Commercial-safe mode", (() => { const m = get("ltx-2"); return m.licenseClass === "restricted" && !m.commercial && /USD 10 million/.test(m.restrictions.join(" ")); })());
check("ACE-Step 1.5: MIT, about 4 GB, the music primary and the Commercial-safe default", (() => { const m = get("ace-step-1.5"); return m.license === "MIT" && m.vramGb === 4 && m.role === "primary" && m.mode === "music" && m.commercial; })());
check("the spec's own claims stay marked as spec: YuE non-commercial, klein, HeartMuLa, DiffRhythm 2, Qwen3.6", ["yue", "flux.2-klein-4b", "heartmula", "diffrhythm-2", "qwen3.6"].every((id) => get(id).verified === "spec" && !get(id).commercial));

section("Classifying configured model names");
check("names are matched case-insensitively inside longer provider names", classify("Microsoft/TRELLIS.2-4B")?.id === "trellis-2-4b" && classify("acestep-v15-turbo")?.id === "ace-step-1.5" && classify("tencent/Hunyuan3D-2.1-shape")?.id === "hunyuan3d-2.1");
check("the longest matching fragment wins (flux dev vs klein, cogvideox 2b vs 5b)", classify("black-forest-labs/FLUX.2-dev")?.id === "flux.2-dev" && classify("flux.2-klein-4b")?.id === "flux.2-klein-4b" && classify("THUDM/CogVideoX-2b")?.id === "cogvideox-2b" && classify("THUDM/CogVideoX-5b-I2V")?.id === "cogvideox-5b");
check("unknown names classify as null", classify("some-hosted-model-2") === null && classify("") === null);

section("Commercial-safe mode");
check("the switch reads 1, true, yes and on; anything else is off", ["1", "true", "TRUE", "yes", "On"].every((v) => commercialSafeOn({ ZEROS_COMMERCIAL_SAFE: v })) && ["", "0", "false", "no", "off", undefined, "maybe"].every((v) => !commercialSafeOn({ ZEROS_COMMERCIAL_SAFE: v })));
const names = ["trellis.2-4b", "Hunyuan3D-2.1", "ltx-2.3-fp8", "flux.1-dev", "wan2.2-t2v", "ACE-Step-v1.5-turbo", "qwen-image", "mystery-model-9", "yue-s1"];
check("mode OFF: nothing changes: same names, same order, unknown models untouched", JSON.stringify(commercialModels(names, off)) === JSON.stringify(names) && names.every((n) => judge(n, off).allowed));
check("mode ON keeps verified permissive models (TRELLIS.2, Wan 2.2, ACE-Step)", JSON.stringify(commercialModels(names, on)) === JSON.stringify(["trellis.2-4b", "wan2.2-t2v", "ACE-Step-v1.5-turbo"]), JSON.stringify(commercialModels(names, on)));
check("mode ON removes restricted, non-commercial, merely-permissive-looking and unknown models, with a reason each", (() => { const bad = ["Hunyuan3D-2.1", "ltx-2.3-fp8", "flux.1-dev", "qwen-image", "mystery-model-9", "yue-s1"].map((n) => judge(n, on)); return bad.every((v) => !v.allowed && v.reason.length > 10) && /not in the model registry/.test(judge("mystery-model-9", on).reason) && /not verified/.test(judge("qwen-image", on).reason) && /Non-commercial|non-commercial/.test(judge("yue-s1", on).reason + judge("yue-s1", on).licenseClass); })());
check("mode ON fails closed: a model the registry has never heard of is blocked", !judge("brand-new-model", on).allowed && commercialModels(["brand-new-model"], on).length === 0);
check("the owner can clear a model with ZEROS_COMMERCIAL_ALLOW (a fragment, case-insensitive), and that wins over the registry", (() => { const e = { ...on, ZEROS_COMMERCIAL_ALLOW: "Mystery-Model, hunyuan3d" }; return judge("mystery-model-9", e).allowed && judge("Hunyuan3D-2.1", e).allowed && /cleared by the owner/.test(judge("Hunyuan3D-2.1", e).reason) && !judge("ltx-2.3-fp8", e).allowed && JSON.stringify(commercialAllow(e)) === JSON.stringify(["mystery-model", "hunyuan3d"]); })());
check("the allow list means nothing while the mode is off (the mode itself is the switch)", commercialModels(names, { ZEROS_COMMERCIAL_ALLOW: "trellis" }).length === names.length);

section("The engines honour it");
const env = { ZEROS_A_MODELS: "hosted-pro-1, hosted-pro-2", ZEROS_A_FAST_MODELS: "hosted-fast-1", ZEROS_B_MODELS: "wan2.2-text, mystery-b", ZEROS_COMMERCIAL_SAFE: "1" };
check("engineCatalog: mode OFF returns the configured lists untouched", (() => { const c = engineCatalog({ ...env, ZEROS_COMMERCIAL_SAFE: "" }); return JSON.stringify(c.a.best) === JSON.stringify(["hosted-pro-1", "hosted-pro-2"]) && JSON.stringify(c.a.fast) === JSON.stringify(["hosted-fast-1"]) && JSON.stringify(c.b.best) === JSON.stringify(["wan2.2-text", "mystery-b"]); })());
check("engineCatalog: mode ON removes unknown and restricted models, keeps cleared ones", (() => { const c = engineCatalog(env); return c.a.best.length === 0 && c.a.fast.length === 0 && JSON.stringify(c.b.best) === JSON.stringify(["wan2.2-text"]); })());
check("engineCatalog: allow fragments bring hosted models back, in their original order", (() => { const c = engineCatalog({ ...env, ZEROS_COMMERCIAL_ALLOW: "hosted-pro, hosted-fast" }); return JSON.stringify(c.a.best) === JSON.stringify(["hosted-pro-1", "hosted-pro-2"]) && JSON.stringify(c.a.fast) === JSON.stringify(["hosted-fast-1"]); })());
check("the picture service is not configured when the mode blocks every one of its models, and is when they are cleared", (() => {
  const saved = { ...process.env };
  try {
    Object.assign(process.env, { ZEROS_I_URL: "https://pictures.invalid", ZEROS_I_KEY: "k", ZEROS_I_MODELS: "some-picture-model" });
    delete process.env["ZEROS_COMMERCIAL_SAFE"]; delete process.env["ZEROS_COMMERCIAL_ALLOW"];
    const offOk = imageEngineConfigured();
    process.env["ZEROS_COMMERCIAL_SAFE"] = "1";
    const blocked = !imageEngineConfigured();
    process.env["ZEROS_COMMERCIAL_ALLOW"] = "some-picture";
    const cleared = imageEngineConfigured();
    return offOk && blocked && cleared;
  } finally { for (const k of Object.keys(process.env)) if (!(k in saved)) delete process.env[k]; Object.assign(process.env, saved); }
})());

section("Owner report");
check("the report lists keep/remove per setting with reasons, and warns when a whole service would be left without a model", (() => { const r = commercialReport({ ...env, ZEROS_I_MODELS: "some-picture-model" }); const a = r.lists.find((l) => l.setting === "ZEROS_A_MODELS")!; return r.enabled && a.allowed.length === 0 && a.blocked.length === 2 && a.blocked[0]!.reason.length > 5 && r.warnings.some((w) => /ZEROS_A_MODELS: every model is blocked/.test(w)) && r.warnings.some((w) => /ZEROS_I_MODELS/.test(w)); })());
check("with the mode off the report says so and warns about nothing", (() => { const r = commercialReport({ ZEROS_A_MODELS: "x" }); return !r.enabled && r.warnings.length === 0; })());

section("Hardware tiers and gaps");
check("T0 (CPU only) runs no GPU media model; T1 runs ACE-Step; T2 runs TRELLIS.2; T3 runs everything", modelsFor("3d", "T0").length === 0 && modelsFor("video", "T1").length === 0 && modelsFor("music", "T1").some((m) => m.id === "ace-step-1.5") && modelsFor("3d", "T2").some((m) => m.id === "trellis-2-4b") && modelsFor("3d", "T3").length >= modelsFor("3d", "T2").length);
check("the gap report names exactly the modes with no commercial-safe model", JSON.stringify(commercialGaps()) === JSON.stringify((["reasoning", "image", "3d", "video", "music", "speech", "tools"] as const).filter((m) => !MODELS.some((x) => x.mode === m && x.commercial))) && !commercialGaps().includes("3d") && !commercialGaps().includes("music") && !commercialGaps().includes("video"));

section("Generated files stay in sync");
check("models/registry.json equals what the registry data generates", readFileSync("models/registry.json", "utf8") === manifest());
check("docs/MODEL_REGISTRY.md equals what the registry data generates", readFileSync("docs/MODEL_REGISTRY.md", "utf8") === markdown());
check("scripts/download-models.sh equals what the registry data generates", readFileSync("scripts/download-models.sh", "utf8") === downloadScript());
check("every primary model with a repository has a guarded download line", MODELS.filter((m) => m.role === "primary" && m.download).every((m) => downloadScript().includes(m.download as string)) && MODELS.filter((m) => m.role === "primary" && m.repo.includes("/")).every((m) => m.download !== null));
check("the manifest is valid JSON that Python workers can read, with one record per model", (() => { const j = JSON.parse(readFileSync("models/registry.json", "utf8")); return j.version === 1 && j.models.length === MODELS.length && j.models.every((m: ModelEntry) => typeof m.commercial === "boolean" && Array.isArray(m.match)); })());

console.log(`\n${pass} passed, ${fail} failed`);
if (fail) process.exit(1);
