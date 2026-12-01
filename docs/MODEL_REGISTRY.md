# Model registry

Generated from `src/lib/models/registry.data.ts` (do not edit by hand; run `npx tsx scripts/gen-model-registry.mts`). Machine-readable copy: `models/registry.json`. Facts last checked 2026-11-19.

## How far to trust each row

| Level | Meaning |
|---|---|
| model-card | the licence or VRAM text was read on the official model card or licence file |
| secondary | confirmed by independent third-party write-ups, not the primary text |
| project | stated in this project's own documentation |
| spec | taken from the product spec and **not** checked |
| knowledge | from general knowledge and **not** checked on the date above |

A model counts as **commercial-safe** only when its licence is permissive **and** verified at model-card, secondary or project level. Everything else is excluded from Commercial-safe mode until someone reads its model card and updates the registry.

## Reasoning (the brain)

| Model | Role | Licence | Commercial-safe | VRAM | Tier | Checked | Source |
|---|---|---|---|---|---|---|---|
| Qwen3.6 | primary | Apache-2.0 for the open tiers (per the product spec) (unverified) | no | not verified | T2 | spec | (product spec) |
| DeepSeek-V4 | fallback | to be verified (unverified) | no | not verified | T3 | spec | (product spec) |
| GLM-5.2 | fallback | to be verified (unverified) | no | not verified | T3 | spec | (product spec) |
| Kimi K2.x / K3 | fallback | to be verified (the spec says: check) (unverified) | no | not verified | T3 | spec | (product spec) |
| MiniMax M3 | fallback | to be verified (unverified) | no | not verified | T3 | spec | (product spec) |

- **Qwen3.6**: Licence taken from the spec; check the tier you deploy.
- **DeepSeek-V4**: Licence not verified.
- **GLM-5.2**: Licence not verified.
- **Kimi K2.x / K3**: Licence not verified.
- **MiniMax M3**: Licence not verified.

## Images

| Model | Role | Licence | Commercial-safe | VRAM | Tier | Checked | Source |
|---|---|---|---|---|---|---|---|
| Qwen-Image | primary | Apache-2.0 (permissive) | no | not verified | T3 | knowledge | [link](https://huggingface.co/Qwen/Qwen-Image) |
| FLUX.2 [klein] 4B | fallback | Apache-2.0 (per the product spec) (unverified) | no | not verified | T2 | spec | (product spec) |
| FLUX.2 [dev] / FLUX.1 [dev] | fallback | FLUX [dev] Non-Commercial License (non-commercial) | no | not verified | T3 | knowledge | [link](https://huggingface.co/black-forest-labs) |
| Z-Image Turbo | fallback | Apache-2.0 (permissive) | no | not verified | T2 | knowledge | [link](https://huggingface.co/Tongyi-MAI/Z-Image-Turbo) |
| HunyuanImage 3.0 | fallback | Tencent Hunyuan Community License (restricted) | no | not verified | T3 | knowledge | [link](https://huggingface.co/tencent/HunyuanImage-3.0) |
| Real-ESRGAN | tool | BSD-3-Clause (permissive) | no | not verified | T1 | knowledge | [link](https://github.com/xinntao/Real-ESRGAN) |

- **FLUX.2 [klein] 4B**: Licence taken from the spec, not verified.
- **FLUX.2 [dev] / FLUX.1 [dev]**: Non-commercial use only unless a commercial licence is bought from Black Forest Labs.
- **HunyuanImage 3.0**: Tencent community licence: territory and monthly-active-user limits apply.

## 3D

| Model | Role | Licence | Commercial-safe | VRAM | Tier | Checked | Source |
|---|---|---|---|---|---|---|---|
| TRELLIS.2-4B | primary | MIT (permissive) | yes | 24 GB | T2 | model-card | [link](https://huggingface.co/microsoft/TRELLIS.2-4B) |
| Hunyuan3D 2.1 | fallback | Tencent Hunyuan 3D 2.1 Community License (restricted) | no | 29 GB | T3 | model-card | [link](https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1) |
| TRELLIS text-xlarge (v1) | fallback | MIT (permissive) | no | 16 GB | T2 | knowledge | [link](https://github.com/microsoft/TRELLIS) |
| TripoSR | tool | MIT (permissive) | no | not verified | T1 | knowledge | [link](https://github.com/VAST-AI-Research/TripoSR) |
| Stable Fast 3D | tool | Stability AI Community License (restricted) | no | not verified | T1 | knowledge | [link](https://huggingface.co/stabilityai/stable-fast-3d) |

- **Hunyuan3D 2.1**: The licence does not apply in the European Union, the United Kingdom or South Korea; Products above 1 million monthly active users need a separate licence from Tencent; Requires 'Powered by Tencent Hunyuan' attribution.
- **Stable Fast 3D**: Community licence: free commercial use only below a revenue threshold (verify the current figure).

## Video

| Model | Role | Licence | Commercial-safe | VRAM | Tier | Checked | Source |
|---|---|---|---|---|---|---|---|
| LTX-2.x | primary | LTX-2.x Community License Agreement (restricted) | no | 32 GB | T3 | secondary | [link](https://ltx.io/model/license) |
| Wan 2.2 | fallback | Apache-2.0 (permissive) | yes | not verified | T3 | secondary | [link](https://ltx.io/blog/open-source-video-generation-models-guide) |
| HunyuanVideo 1.5 | fallback | Tencent Hunyuan Community License (restricted) | no | not verified | T3 | secondary | [link](https://ltx.io/blog/best-open-source-video-generation-models) |
| CogVideoX 2B | fallback | Apache-2.0 (permissive) | yes | not verified | T2 | secondary | [link](https://ltx.io/blog/best-open-source-video-generation-models) |
| CogVideoX 5B | fallback | CogVideoX licence (Tsinghua University) (restricted) | no | not verified | T2 | secondary | [link](https://ltx.io/blog/best-open-source-video-generation-models) |
| Mochi 1 | fallback | Apache-2.0 (permissive) | no | not verified | T3 | knowledge | [link](https://huggingface.co/genmo/mochi-1-preview) |

- **LTX-2.x**: Royalty-free commercial use only below USD 10 million annual revenue; above that a paid Commercial Use Agreement is required; Use restrictions in the licence's Attachment A; revenue-generating use above the threshold and training/distilling for commercial purposes are excluded.
- **HunyuanVideo 1.5**: Tencent community licence: territory and monthly-active-user limits apply; read the text of the release you use.
- **CogVideoX 5B**: Commercial use is permitted with restrictions on prohibited applications; review the terms for production use.

## Music

| Model | Role | Licence | Commercial-safe | VRAM | Tier | Checked | Source |
|---|---|---|---|---|---|---|---|
| ACE-Step 1.5 | primary | MIT (permissive) | yes | 4 GB | T1 | model-card | [link](https://arxiv.org/abs/2602.00744) |
| YuE | fallback | CC BY-NC (per the product spec) (non-commercial) | no | 24 GB | T2 | spec | (product spec) |
| HeartMuLa | fallback | Apache-2.0 (per the product spec) (unverified) | no | not verified | T2 | spec | (product spec) |
| DiffRhythm 2 | fallback | Apache-2.0 (per the product spec) (unverified) | no | not verified | T2 | spec | (product spec) |
| Stable Audio Open | tool | Stability AI Community License (restricted) | no | not verified | T1 | knowledge | [link](https://huggingface.co/stabilityai/stable-audio-open-1.0) |

- **YuE**: Non-commercial use only.
- **HeartMuLa**: Licence taken from the spec, not verified.
- **DiffRhythm 2**: Licence taken from the spec, not verified.
- **Stable Audio Open**: Community licence: free commercial use only below a revenue threshold (verify the current figure).

## Speech

| Model | Role | Licence | Commercial-safe | VRAM | Tier | Checked | Source |
|---|---|---|---|---|---|---|---|
| Whisper | tool | MIT (permissive) | no | not verified | T1 | knowledge | [link](https://github.com/openai/whisper) |


## Pipeline tools

| Model | Role | Licence | Commercial-safe | VRAM | Tier | Checked | Source |
|---|---|---|---|---|---|---|---|
| Demucs | tool | MIT (permissive) | no | not verified | T1 | knowledge | [link](https://github.com/facebookresearch/demucs) |
| RIFE | tool | MIT (permissive) | no | not verified | T1 | knowledge | [link](https://github.com/hzwer/Practical-RIFE) |


## Hardware tiers

A model of tier Tn runs on every tier from Tn upward. Where a row shows no verified VRAM figure, its tier is a planning estimate, not a measurement. This matrix is for the optional self-hosted GPU worker; the hosted product reaches text, vision, images and voice through its configured engines and draws music, video and 3D previews in the app.

| Mode | T0 (CPU only) | T1 (8 to 12 GB VRAM) | T2 (16 to 24 GB) | T3 (48 GB or more / multi-GPU) |
|---|---|---|---|---|
| Reasoning (the brain) | queued, or the in-app engine | queued, or the in-app engine | Qwen3.6 | Qwen3.6, DeepSeek-V4, GLM-5.2, Kimi K2.x / K3, MiniMax M3 |
| Images | queued, or the in-app engine | queued, or the in-app engine | FLUX.2 [klein] 4B, Z-Image Turbo | Qwen-Image, FLUX.2 [klein] 4B, FLUX.2 [dev] / FLUX.1 [dev], Z-Image Turbo, HunyuanImage 3.0 |
| 3D | queued, or the in-app engine | queued, or the in-app engine | TRELLIS.2-4B, TRELLIS text-xlarge (v1) | TRELLIS.2-4B, Hunyuan3D 2.1, TRELLIS text-xlarge (v1) |
| Video | queued, or the in-app engine | queued, or the in-app engine | CogVideoX 2B, CogVideoX 5B | LTX-2.x, Wan 2.2, HunyuanVideo 1.5, CogVideoX 2B, CogVideoX 5B, Mochi 1 |
| Music | queued, or the in-app engine | ACE-Step 1.5 | ACE-Step 1.5, YuE, HeartMuLa, DiffRhythm 2 | ACE-Step 1.5, YuE, HeartMuLa, DiffRhythm 2 |
| Speech | queued, or the in-app engine | Whisper | Whisper | Whisper |
| Pipeline tools | queued, or the in-app engine | Demucs, RIFE | Demucs, RIFE | Demucs, RIFE |

## Commercial-safe mode

Set `ZEROS_COMMERCIAL_SAFE=1` (a server setting; off by default). Every configured model list (`ZEROS_A_MODELS`, `ZEROS_A_FAST_MODELS`, `ZEROS_B_MODELS`, `ZEROS_B_FAST_MODELS`, `ZEROS_A_IMAGE_MODELS`, `ZEROS_B_IMAGE_MODELS`, `ZEROS_A_VOICE_MODELS`, `ZEROS_I_MODELS`) and every model an engine reports is then filtered: a model is used only if the registry shows it as commercial-safe, or if its name contains a fragment listed in `ZEROS_COMMERCIAL_ALLOW` (comma-separated; for models whose licence you have checked or hold). **Unknown models are blocked** (the mode fails closed). When a whole list is blocked, that service stops being used and the owner health report says so.

Run `npx tsx scripts/commercial-check.mts` to see what the mode would keep and remove for the current settings.

Modes with no verified commercial-safe model in the registry yet: reasoning, image, speech, tools. For those, check the provider terms of the model you use and list it in `ZEROS_COMMERCIAL_ALLOW`.
