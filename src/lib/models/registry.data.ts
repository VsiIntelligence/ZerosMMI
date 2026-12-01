/**
 * The Zeros model registry: one entry per model the product may use or plan to use, with its licence class, VRAM, hardware tier and
 * HOW WELL THE FACTS WERE CHECKED. This file is the single source of truth; `models/registry.json` (the machine-readable manifest for
 * GPU workers and other tools) and `docs/MODEL_REGISTRY.md` are generated from it by `scripts/gen-model-registry.mts`, and a test fails
 * when they drift.
 *
 * Verification levels (never upgrade one without reading the source):
 *   model-card  the licence/VRAM text was read on the official model card or licence file (source URL given)
 *   secondary   confirmed by independent third-party write-ups, not the primary text
 *   project     stated in this project's own documentation
 *   spec        taken from the product spec; NOT independently checked
 *   knowledge   from the maintainers' general knowledge; NOT checked on the date below
 * A model whose licence is not verified is treated as NOT commercial-safe until it is.
 */
export type Mode = "reasoning" | "image" | "3d" | "video" | "music" | "speech" | "tools";
export type LicenseClass = "permissive" | "restricted" | "non-commercial" | "unverified";
export type Verified = "model-card" | "secondary" | "project" | "spec" | "knowledge";
export type Tier = "T0" | "T1" | "T2" | "T3";

export type ModelEntry = {
  id: string;
  name: string;
  mode: Mode;
  /** primary and fallback pick the model per mode; tool models support a pipeline step (upscale, stems, ASR). */
  role: "primary" | "fallback" | "tool";
  license: string;
  licenseClass: LicenseClass;
  /** Safe to ship in Commercial-safe mode. Only permissive, verified licences qualify. */
  commercial: boolean;
  restrictions: string[];
  /** Approximate VRAM for the main workload; null when it was not verified. */
  vramGb: number | null;
  tier: Tier;
  repo: string;
  source: string;
  verified: Verified;
  verifiedOn: string;
  notes: string;
  /** Lower-case fragments that identify this model inside a configured model name (longest match wins). */
  match: string[];
  /** The command that fetches the weights (null when the source is not a downloadable repository, or is not verified). */
  download: string | null;
};

export const REGISTRY_VERSION = 1;
export const REGISTRY_VERIFIED_ON = "2026-11-19";

const E = (e: Omit<ModelEntry, "verifiedOn" | "commercial" | "download"> & { verifiedOn?: string; download?: string | null }): ModelEntry => ({
  ...e,
  commercial: e.licenseClass === "permissive" && (e.verified === "model-card" || e.verified === "secondary" || e.verified === "project"),
  verifiedOn: e.verifiedOn ?? REGISTRY_VERIFIED_ON,
  download: e.download !== undefined ? e.download : e.repo.includes("/") && !e.repo.startsWith("(") ? `huggingface-cli download ${e.repo}` : null,
});

export const MODELS: ModelEntry[] = [
  /* ---------------------------------------------------------------------------------------------- 3D */
  E({ id: "trellis-2-4b", name: "TRELLIS.2-4B", mode: "3d", role: "primary", license: "MIT", licenseClass: "permissive", restrictions: [], vramGb: 24, tier: "T2", repo: "microsoft/TRELLIS.2-4B", source: "https://huggingface.co/microsoft/TRELLIS.2-4B", verified: "model-card", notes: "Image to textured 3D with PBR (base colour, metallic, roughness, opacity) up to 1536^3. The model card tests only Linux and needs an NVIDIA GPU with at least 24 GB (verified on A100/H100). About 60 s at 1536^3 on an H100.", match: ["trellis.2", "trellis-2", "trellis2"] }),
  E({ id: "hunyuan3d-2.1", name: "Hunyuan3D 2.1", mode: "3d", role: "fallback", license: "Tencent Hunyuan 3D 2.1 Community License", licenseClass: "restricted", restrictions: ["The licence does not apply in the European Union, the United Kingdom or South Korea", "Products above 1 million monthly active users need a separate licence from Tencent", "Requires 'Powered by Tencent Hunyuan' attribution"], vramGb: 29, tier: "T3", repo: "tencent/Hunyuan3D-2.1", source: "https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1", verified: "model-card", notes: "Shape (3.3B) plus PBR paint (2B). Tencent's README lists about 10 GB for shape, 21 GB for texture and 29 GB for both. Strong PBR paint; excluded from Commercial-safe mode.", match: ["hunyuan3d", "hunyuan-3d"] }),
  E({ id: "trellis-1-text-xlarge", name: "TRELLIS text-xlarge (v1)", mode: "3d", role: "fallback", license: "MIT", licenseClass: "permissive", restrictions: [], vramGb: 16, tier: "T2", repo: "microsoft/TRELLIS-text-xlarge", source: "https://github.com/microsoft/TRELLIS", verified: "knowledge", notes: "The text-to-3D backend of services/zeros-3d-engine. The project README cites about 16 GB as TRELLIS's documented minimum. Licence not re-checked on the verification date, so it counts as unverified for Commercial-safe mode.", match: ["trellis-text", "trellis-xlarge", "trellis-image"] }),
  E({ id: "triposr", name: "TripoSR", mode: "3d", role: "tool", license: "MIT", licenseClass: "permissive", restrictions: [], vramGb: null, tier: "T1", repo: "VAST-AI-Research/TripoSR", source: "https://github.com/VAST-AI-Research/TripoSR", verified: "knowledge", notes: "Fast single-image preview mesh (seconds). Not verified on the date above.", match: ["triposr"] }),
  E({ id: "stable-fast-3d", name: "Stable Fast 3D", mode: "3d", role: "tool", license: "Stability AI Community License", licenseClass: "restricted", restrictions: ["Community licence: free commercial use only below a revenue threshold (verify the current figure)"], vramGb: null, tier: "T1", repo: "stabilityai/stable-fast-3d", source: "https://huggingface.co/stabilityai/stable-fast-3d", verified: "knowledge", notes: "Instant preview mesh. Revenue-capped licence, so excluded from Commercial-safe mode.", match: ["stable-fast-3d", "sf3d"] }),

  /* ---------------------------------------------------------------------------------------------- video */
  E({ id: "ltx-2", name: "LTX-2.x", mode: "video", role: "primary", license: "LTX-2.x Community License Agreement", licenseClass: "restricted", restrictions: ["Royalty-free commercial use only below USD 10 million annual revenue; above that a paid Commercial Use Agreement is required", "Use restrictions in the licence's Attachment A; revenue-generating use above the threshold and training/distilling for commercial purposes are excluded"], vramGb: 32, tier: "T3", repo: "Lightricks/LTX-2", source: "https://ltx.io/model/license", verified: "secondary", notes: "Open weights with native synchronized audio and video. Third-party write-ups give about 32 GB VRAM for quantized LTX-2.3 and about 66 GiB of downloads for LTX-2.5; clips are about 5 s per run, so Zeros reaches long videos by shot chaining.", match: ["ltx-2", "ltx2", "ltx-video-2", "ltxv-2"] }),
  E({ id: "wan-2.2", name: "Wan 2.2", mode: "video", role: "fallback", license: "Apache-2.0", licenseClass: "permissive", restrictions: [], vramGb: null, tier: "T3", repo: "Wan-AI/Wan2.2", source: "https://ltx.io/blog/open-source-video-generation-models-guide", verified: "secondary", notes: "Permissive video model without native audio (use separate foley and TTS). One third-party comparison lists a 24 GB quantized minimum for Wan 2.1; Wan 2.2 figures were not verified. Source is that comparison, not the Wan repository.", match: ["wan2.2", "wan-2.2", "wan2.1", "wan-2.1"] }),
  E({ id: "hunyuanvideo-1.5", name: "HunyuanVideo 1.5", mode: "video", role: "fallback", license: "Tencent Hunyuan Community License", licenseClass: "restricted", restrictions: ["Tencent community licence: territory and monthly-active-user limits apply; read the text of the release you use"], vramGb: null, tier: "T3", repo: "Tencent-Hunyuan/HunyuanVideo-1.5", source: "https://ltx.io/blog/best-open-source-video-generation-models", verified: "secondary", notes: "Excluded from Commercial-safe mode. Source is a third-party comparison.", match: ["hunyuanvideo", "hunyuan-video"] }),
  E({ id: "cogvideox-2b", name: "CogVideoX 2B", mode: "video", role: "fallback", license: "Apache-2.0", licenseClass: "permissive", restrictions: [], vramGb: null, tier: "T2", repo: "THUDM/CogVideoX-2b", source: "https://ltx.io/blog/best-open-source-video-generation-models", verified: "secondary", notes: "Small permissive video model. The 5B variant has a different licence (see cogvideox-5b).", match: ["cogvideox-2b", "cogvideox2b"] }),
  E({ id: "cogvideox-5b", name: "CogVideoX 5B", mode: "video", role: "fallback", license: "CogVideoX licence (Tsinghua University)", licenseClass: "restricted", restrictions: ["Commercial use is permitted with restrictions on prohibited applications; review the terms for production use"], vramGb: null, tier: "T2", repo: "THUDM/CogVideoX-5b", source: "https://ltx.io/blog/best-open-source-video-generation-models", verified: "secondary", notes: "Excluded from Commercial-safe mode until its terms are reviewed.", match: ["cogvideox-5b", "cogvideox5b", "cogvideox"] }),
  E({ id: "mochi-1", name: "Mochi 1", mode: "video", role: "fallback", license: "Apache-2.0", licenseClass: "permissive", restrictions: [], vramGb: null, tier: "T3", repo: "genmo/mochi-1-preview", source: "https://huggingface.co/genmo/mochi-1-preview", verified: "knowledge", notes: "Not verified on the date above, so it counts as unverified for Commercial-safe mode.", match: ["mochi"] }),

  /* ---------------------------------------------------------------------------------------------- music */
  E({ id: "ace-step-1.5", name: "ACE-Step 1.5", mode: "music", role: "primary", license: "MIT", licenseClass: "permissive", restrictions: [], vramGb: 4, tier: "T1", repo: "ACE-Step/ACE-Step-1.5", source: "https://arxiv.org/abs/2602.00744", verified: "model-card", notes: "Text-to-music with lyrics in 50+ languages, cover, repaint and vocal-to-BGM. The paper reports under 2 s per full song on an A100, under 10 s on an RTX 3090, and under 4 GB VRAM. The MIT licence is stated on the model cards that mirror the release. Default for Commercial-safe mode.", match: ["ace-step", "acestep"] }),
  E({ id: "yue", name: "YuE", mode: "music", role: "fallback", license: "CC BY-NC (per the product spec)", licenseClass: "non-commercial", restrictions: ["Non-commercial use only"], vramGb: 24, tier: "T2", repo: "multimodal-art-projection/YuE", source: "(product spec)", verified: "spec", notes: "Top public benchmark scores per the spec, about 24 GB VRAM. The non-commercial licence comes from the spec and was not re-checked; excluded from Commercial-safe mode.", match: ["yue2", "yue-", "yue_"] }),
  E({ id: "heartmula", name: "HeartMuLa", mode: "music", role: "fallback", license: "Apache-2.0 (per the product spec)", licenseClass: "unverified", restrictions: ["Licence taken from the spec, not verified"], vramGb: null, tier: "T2", repo: "(to be confirmed)", source: "(product spec)", verified: "spec", notes: "Candidate named in the spec. Counts as unverified until its model card is read.", match: ["heartmula"] }),
  E({ id: "diffrhythm-2", name: "DiffRhythm 2", mode: "music", role: "fallback", license: "Apache-2.0 (per the product spec)", licenseClass: "unverified", restrictions: ["Licence taken from the spec, not verified"], vramGb: null, tier: "T2", repo: "(to be confirmed)", source: "(product spec)", verified: "spec", notes: "Candidate named in the spec. Counts as unverified until its model card is read.", match: ["diffrhythm"] }),
  E({ id: "stable-audio-open", name: "Stable Audio Open", mode: "music", role: "tool", license: "Stability AI Community License", licenseClass: "restricted", restrictions: ["Community licence: free commercial use only below a revenue threshold (verify the current figure)"], vramGb: null, tier: "T1", repo: "stabilityai/stable-audio-open-1.0", source: "https://huggingface.co/stabilityai/stable-audio-open-1.0", verified: "knowledge", notes: "Instrumentals and sound effects. Excluded from Commercial-safe mode.", match: ["stable-audio"] }),

  /* ---------------------------------------------------------------------------------------------- image */
  E({ id: "qwen-image", name: "Qwen-Image", mode: "image", role: "primary", license: "Apache-2.0", licenseClass: "permissive", restrictions: [], vramGb: null, tier: "T3", repo: "Qwen/Qwen-Image", source: "https://huggingface.co/Qwen/Qwen-Image", verified: "knowledge", notes: "Best open model for text rendering inside images. Not re-verified on the date above, so it counts as unverified for Commercial-safe mode.", match: ["qwen-image", "qwenimage"] }),
  E({ id: "flux.2-klein-4b", name: "FLUX.2 [klein] 4B", mode: "image", role: "fallback", license: "Apache-2.0 (per the product spec)", licenseClass: "unverified", restrictions: ["Licence taken from the spec, not verified"], vramGb: null, tier: "T2", repo: "black-forest-labs/FLUX.2-klein-4B", source: "(product spec)", verified: "spec", notes: "Speed route. Counts as unverified until its model card is read.", match: ["klein"] }),
  E({ id: "flux.2-dev", name: "FLUX.2 [dev] / FLUX.1 [dev]", mode: "image", role: "fallback", license: "FLUX [dev] Non-Commercial License", licenseClass: "non-commercial", restrictions: ["Non-commercial use only unless a commercial licence is bought from Black Forest Labs"], vramGb: null, tier: "T3", repo: "black-forest-labs/FLUX.2-dev", source: "https://huggingface.co/black-forest-labs", verified: "knowledge", notes: "Photoreal and multi-reference routes. The dev weights are non-commercial; excluded from Commercial-safe mode.", match: ["flux.2-dev", "flux-2-dev", "flux.1-dev", "flux-1-dev", "flux-dev", "kontext-dev"] }),
  E({ id: "z-image-turbo", name: "Z-Image Turbo", mode: "image", role: "fallback", license: "Apache-2.0", licenseClass: "permissive", restrictions: [], vramGb: null, tier: "T2", repo: "Tongyi-MAI/Z-Image-Turbo", source: "https://huggingface.co/Tongyi-MAI/Z-Image-Turbo", verified: "knowledge", notes: "Few-step speed route. Not re-verified on the date above.", match: ["z-image", "zimage"] }),
  E({ id: "hunyuanimage-3", name: "HunyuanImage 3.0", mode: "image", role: "fallback", license: "Tencent Hunyuan Community License", licenseClass: "restricted", restrictions: ["Tencent community licence: territory and monthly-active-user limits apply"], vramGb: null, tier: "T3", repo: "tencent/HunyuanImage-3.0", source: "https://huggingface.co/tencent/HunyuanImage-3.0", verified: "knowledge", notes: "Reasoning-heavy image model. Excluded from Commercial-safe mode.", match: ["hunyuanimage"] }),
  E({ id: "real-esrgan", name: "Real-ESRGAN", mode: "image", role: "tool", license: "BSD-3-Clause", licenseClass: "permissive", restrictions: [], vramGb: null, tier: "T1", repo: "xinntao/Real-ESRGAN", source: "https://github.com/xinntao/Real-ESRGAN", verified: "knowledge", notes: "Upscale and detail pass.", match: ["real-esrgan", "realesrgan"] }),

  /* ---------------------------------------------------------------------------------------------- reasoning */
  E({ id: "qwen3.6", name: "Qwen3.6", mode: "reasoning", role: "primary", license: "Apache-2.0 for the open tiers (per the product spec)", licenseClass: "unverified", restrictions: ["Licence taken from the spec; check the tier you deploy"], vramGb: null, tier: "T2", repo: "Qwen/Qwen3.6", source: "(product spec)", verified: "spec", notes: "Candidate brain for self-hosting. Counts as unverified until the model card of the chosen size is read.", match: ["qwen3.6", "qwen-3.6"] }),
  E({ id: "deepseek-v4", name: "DeepSeek-V4", mode: "reasoning", role: "fallback", license: "to be verified", licenseClass: "unverified", restrictions: ["Licence not verified"], vramGb: null, tier: "T3", repo: "deepseek-ai/DeepSeek-V4", source: "(product spec)", verified: "spec", notes: "Candidate brain named in the spec; not checked.", match: ["deepseek-v4", "deepseek-v-4"] }),
  E({ id: "glm-5.2", name: "GLM-5.2", mode: "reasoning", role: "fallback", license: "to be verified", licenseClass: "unverified", restrictions: ["Licence not verified"], vramGb: null, tier: "T3", repo: "zai-org/GLM-5.2", source: "(product spec)", verified: "spec", notes: "Candidate brain named in the spec; not checked.", match: ["glm-5"] }),
  E({ id: "kimi-k", name: "Kimi K2.x / K3", mode: "reasoning", role: "fallback", license: "to be verified (the spec says: check)", licenseClass: "unverified", restrictions: ["Licence not verified"], vramGb: null, tier: "T3", repo: "moonshotai/Kimi-K2", source: "(product spec)", verified: "spec", notes: "Candidate brain named in the spec; not checked.", match: ["kimi-k"] }),
  E({ id: "minimax-m3", name: "MiniMax M3", mode: "reasoning", role: "fallback", license: "to be verified", licenseClass: "unverified", restrictions: ["Licence not verified"], vramGb: null, tier: "T3", repo: "MiniMaxAI/MiniMax-M3", source: "(product spec)", verified: "spec", notes: "Candidate brain named in the spec; not checked.", match: ["minimax-m3"] }),

  /* ---------------------------------------------------------------------------------------------- speech and tools */
  E({ id: "whisper", name: "Whisper", mode: "speech", role: "tool", license: "MIT", licenseClass: "permissive", restrictions: [], vramGb: null, tier: "T1", repo: "openai/whisper", source: "https://github.com/openai/whisper", verified: "knowledge", notes: "ASR for subtitles and the lyric-match check on generated songs. Runs locally; not an API. Not re-verified on the date above.", match: ["whisper"] }),
  E({ id: "demucs", name: "Demucs", mode: "tools", role: "tool", license: "MIT", licenseClass: "permissive", restrictions: [], vramGb: null, tier: "T1", repo: "facebookresearch/demucs", source: "https://github.com/facebookresearch/demucs", verified: "knowledge", notes: "Stem separation. Not re-verified on the date above.", match: ["demucs"] }),
  E({ id: "rife", name: "RIFE", mode: "tools", role: "tool", license: "MIT", licenseClass: "permissive", restrictions: [], vramGb: null, tier: "T1", repo: "hzwer/Practical-RIFE", source: "https://github.com/hzwer/Practical-RIFE", verified: "knowledge", notes: "Frame interpolation. Not re-verified on the date above.", match: ["rife"] }),
];
