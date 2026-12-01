# Zeros upgrade plan (spec Phase 0, written against the code that exists)

Date of this plan: 2026-11-20. Facts about models were checked on 2026-11-19; how well is recorded per row in [`MODEL_REGISTRY.md`](MODEL_REGISTRY.md).

## 1. The decision that shapes everything

The spec describes a FastAPI + Next.js + GPU-worker system with open-weight models. The code base this plan applies to is a different, working product: a TanStack Start app on Cloudflare or Node, Supabase, Firebase sign-in, PayPal plans, and **keyed engines** (A, B, C for text and agents, I for pictures) with in-app engines for music, video and 3D. It has 874 passing tests.

The added instruction, "Zeros can use AI API keys that are already there", settles the main question: **extend this product, do not rewrite it.** Text, vision, pictures and voice keep going through the existing engines. No new keys or providers were added. The self-hosted GPU path from the spec stays an optional second backend, prepared by the model registry, not a dependency.

## 2. Assumptions (nine)

1. Production runs the existing hosting (Cloudflare/Vercel or the Node image); there is no GPU host today.
2. No key exists for 3D, video or music generation, so those modes stay the in-app engines until a GPU worker exists.
3. Model names behind the keyed engines are private and unknown to the registry; they are treated as unknown (blocked) in Commercial-safe mode unless the owner clears them.
4. Nothing may be called a parity claim without a benchmark. None was run against any proprietary product.
5. Code mode output is static HTML/CSS/JS (14 files, no build step), so effects use CSS, the Web Animations/IntersectionObserver APIs and a small WebGL shader, not libraries that need bundling.
6. The Uniqueness ledger stays per browser and account id until a server table is approved.
7. Fonts load from Google Fonts (all 39 are OFL); screenshots in the sandbox used fallback fonts.
8. The test sandbox has Chromium but no network, GPU or live engine keys.
9. Linux with one 24 GB NVIDIA GPU is the planning target for the optional GPU worker (the spec's own default).

## 3. Where each part of the spec stands now

| Part | Status after this upgrade | Next |
|---|---|---|
| 1 Brain and reasoning loop | Done through engines A/B/C and the runtime prompt | Self-hosted brain (needs GPU, registry lists candidates) |
| 3 Modes: Web, Deep Research, Image | Done (existing) | Re-measure Deep Research quality; it varies |
| 3 Model registry, hardware tiers | **Done as data and docs** (30 models) | GPU worker, queue, VRAM scheduler |
| 4.6 Code mode | **13 art directions, 3 concepts, Guard v2, rendered-pixel checks** | Concept picker UI, Lighthouse/axe/frame-time loop, VLM design critique, server ledger |
| 4.4 / 4.5 / 4.7 3D, Song, Video | In-app engines only | Open-weight pipelines on a GPU worker |
| 6 UX | Chips, Deep toggle, stages done; Show-my-work drawer partial | Drawer, concept chooser |
| 7 Licences | **Commercial-safe runtime switch done** | Verify the 22 unverified registry rows |
| 8 Evals | Existing scoreboard; new rendered-page suite for Code mode | Fold the browser suite into `evals/` |
| C2PA | XMP only | Needs a signing certificate |

## 4. Hardware tiers

The tier matrix (T0 CPU, T1 8 to 12 GB, T2 16 to 24 GB, T3 48 GB and up) is generated in [`MODEL_REGISTRY.md`](MODEL_REGISTRY.md). Where a model has no verified VRAM figure its tier is a planning estimate. It applies to the optional GPU worker only.

## 5. Milestones that remain

1. **GPU worker** (FastAPI): reads `models/registry.json`, loads one heavy model at a time, VRAM-aware queue with cancel/resume and progress. Smallest first step: ACE-Step 1.5 (about 4 GB).
2. **Song pipeline** on ACE-Step 1.5: blueprint, lyrics critic, 4 to 8 takes, ASR lyric match, mastering chain.
3. **3D pipeline** on TRELLIS.2-4B (24 GB): concept views, 2 to 4 candidates, repair, retopology, UV/PBR, turntable QA.
4. **Video** by shot chaining on a permissive model first (Wan 2.2), then LTX-2.x only for operators under its revenue threshold.
5. **Code mode follow-ups:** concept picker, axe and Lighthouse in the loop, model-written page evaluation with live keys, server-side ledger.
6. **Verification pass:** read the model cards behind the 22 unverified registry rows and update the registry.

## 6. Questions that would change the plan (only these three)

1. Is there a GPU host, and which (VRAM, OS)? Without one, milestones 1 to 4 stay unbuilt.
2. Should Commercial-safe mode be a deployment-wide setting (now) or a per-account setting (needs a Supabase column and migration)?
3. Which hosted model names should be cleared in `ZEROS_COMMERCIAL_ALLOW`? Only the owner knows them.


## Status update: the worker milestones

Done in this round, with tests and measurements in the worker README and `evals/worker/SCOREBOARD.md`: the GPU-worker control plane (scheduler with VRAM accounting,
cancel and resume, queue estimates), the Song pipeline with its quality gate, the 3D Model pipeline (brief, repair, UV, bake, QA, print checks, exports, edits), the
Video pipeline and the Studio chain, the HTTP API, the evaluation harness, the licence manifest and the download script.

Still open, in order of value: real weight loading behind the scheduler's VRAM accounting (needs a GPU host); a measured lyric match and text-audio alignment (needs ASR and a
CLAP-class model); silhouette IoU against real reference pictures; identity drift, prompt adherence and lip-sync for video (need face, vision-language and speech models);
quad retopology, boolean union for multi-part models, FBX and auto-rigging; running the Dockerfile, compose overlay and CI workflow; checksummed model downloads; and the
web app's concept chooser and show-my-work drawer.
