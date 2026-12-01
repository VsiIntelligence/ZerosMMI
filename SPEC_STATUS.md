# Spec status (Parts 1–10)

Honest map of the Zeros spec to this codebase. "Done" = working code with tests or a measured eval. "Partial" = works, with the stated gap. "Not feasible here" = cannot run on the current hosting/keys; the reason is given. No parity with any proprietary product is claimed: none was benchmarked.

## Part 1–2 · Role, loop, honesty
| Item | Status | Where |
|---|---|---|
| Understand → plan → execute → critique → revise → deliver | Done (persona + per-mode critics) | `src/lib/zeros.ts` ZEROS_ALWAYS, critics below |
| Honesty, one clarifying question, safe refusals | Done (runtime prompt) | `src/lib/zeros.ts` |
| Drafts labelled with what failed | Done for images and websites | `imageCheckNote()` in `chat-page-impl.tsx`, `run-web-build.ts` |

## Part 3 · Modes
| Mode | Status | Notes |
|---|---|---|
| Reasoning chat | Done | engines A/B/C with fallback |
| Web search with inline citations | Done | `src/lib/web/search.server.ts`: query rewrite, 6 keyless sources, dedupe, robots.txt, paywall skip, untrusted-text fencing, dates, `guardCitations` strips any link not in the fetched set. Eval: fake-link guard 5/5 |
| Deep Research | Done (quality varies) | `src/lib/deep/*`, `/api/research`: sub-question plan, pooled fetch with per-domain gap + dedupe + cache, source tiers, atomic claims with evidence spans checked against fetched text, Verified (≥2 independent or 1 primary) / Disputed / Unverified, re-check pass (Chain-of-Verification), gap loop, report with confidence levels, contradictions, limitations, "what I could not verify", quotes ≤15 words, MD/PDF/DOCX export, live progress UI. 57 unit tests |
| Image | Done | VLM critic checklist + OCR, max 3 revision rounds, revision notes, XMP AI-provenance |
| Model registry + hardware tiers | Done (registry with download script; worker shares it) | `src/lib/models/registry.data.ts` is the source of truth; `models/registry.json` and `docs/MODEL_REGISTRY.md` are generated and checked for drift. 30 models with licence class, VRAM, tier and how well each fact was verified. The GPU worker, job queue and VRAM scheduler for open-weight 3D, video and music are **not built** (no GPU host or GPU key) |
| Code / web design | Done for the art-direction loop; open items listed below | **13 art directions** (the original 5 plus swiss, kinetic, retro, organic, stage, story, bento, webgl), each a different layout system with its own motion pattern, 3 vetted AA palettes, curated open-licence type and (for 5 of them) a signature interaction. **Three concepts per build**, scored on subject fit, any style you ask for and your own history; the best is built (ask for \"use concept B\" to build another). Uniqueness Guard v2 tracks layout, motion, palette, fonts and hue. Verified in Chromium on rendered pixels at 375/768/1280/1920 (`npm run test:browser:art`, all 26 sites, 189 checks passing): no errors, no sideways scroll, WCAG AA measured per text run in both themes, and structural accessibility checks (a subset of axe-core's rules; axe-core itself is not installed here). Not done: a UI to pick among the 3 concepts, Lighthouse and axe-core (not installed here), frame-time and VLM design critique, Lenis/GSAP, GLB heroes from 3D mode, a server-side ledger (it is per browser) |
| 3D (Meshy-class) | Partial / not feasible at that class | In-browser procedural forge with verified GLB/OBJ/PLY/STL. Open-weight image-to-3D models (e.g. TRELLIS, Hunyuan3D) need a GPU host; Vercel functions have none and no GPU key was provided |
| Video with audio (Seedance-class) | Partial / not feasible at that class | In-app cinema engine. Open video models need GPUs (same reason) |
| Music (Suno-class) | Partial / not feasible at that class | zeros-music in-app composer. Open music models need GPUs |

## Part 4 · Safety
| Item | Status |
|---|---|
| No voice/likeness cloning without consent, no copyrighted lyrics/logos | Runtime prompt + existing banned-terms filter |
| robots.txt, no paywall bypass | Done in fetcher |
| AI metadata | XMP on pictures; signed C2PA not done (no signing certificate) |

## Part 5 · Runtime prompt — Done (`src/lib/zeros.ts`)

## Part 6 · UX
| Item | Status |
|---|---|
| Mode chips Auto/Web/Image/3D/Song/Code/Video | Done ("Auto" = no chip selected) |
| Deep toggle | Done (shown with Web) |
| Progress stages | Done for Deep Research (live stages) and existing modes |
| "Show my work" drawer | Partial: existing thinking trace + Deep Research sources/claims in the report; no separate drawer |

## Part 7 · Licenses — Done (`LICENSES.md`, `licenses.json`, `npm run licenses`, `docs/MODEL_REGISTRY.md`). Commercial-safe runtime switch: **Done** (`ZEROS_COMMERCIAL_SAFE=1`; fails closed; `ZEROS_COMMERCIAL_ALLOW` lets the owner clear models; `npm run commercial` shows what it keeps and removes)

## Part 8 · Evals — Done (`evals/`, `npm run eval [web|deep|image|code]`, `evals/SCOREBOARD.md`)

## Part 9 · Delivery
| Item | Status |
|---|---|
| Working code, no stubs | Yes |
| Tests | `npm test`: 1,256 passed, 0 failed (19 TypeScript server suites with 1,085 checks, including the artifact ledger, web-safety and persistence suites, plus the `run-all` driver with 171). Worker: `make worker-test`: 135 passed, 0 failed. Evals: `make eval-worker`: 17 measured pass, 0 fail, 9 not measured |
| Run instructions | README, Makefile, Dockerfile, docker-compose.yml |
| Demo script | `DEMO.md` |

## Known limitations (measured)
- Deep Research quality varies by question: in the latest eval, 1 of 3 questions reached full coverage (9 verified claims), 1 verified nothing (17 unverified) and 1 produced no claims. Earlier runs hit engine B's rate limit (HTTP 429, 8,000 tokens/min); that is the likely cause but was not confirmed for this run. A second suspect was found in the v4 audit: every page was read through one free third-party reader with no fallback, so a rate-limited or unavailable reader meant no page text at all. Pages are now read directly when the reader fails (public addresses only). The eval has NOT been re-run since (it needs live engines), so no improvement is claimed. No new provider was added.
- The image critic caught and fixed a misspelt sign ("BO8K"), but passed a small nonsense secondary sign ("LOWS") on the final round.
- Engine A's picture quota was exhausted during testing; engine I produced the images. One engine-I model returned HTTP 402 (payment required).

## Known limitations of this upgrade (read before relying on it)
- **Licences.** Only 3 of 30 registry rows were checked against official model cards or licence files on 2026-11-19 (TRELLIS.2, Hunyuan3D 2.1, ACE-Step 1.5) and 5 more against third-party write-ups (LTX-2.x, Wan 2.2, HunyuanVideo 1.5, CogVideoX 2B and 5B). The other 22 are marked `spec` or `knowledge` and count as NOT commercial-safe until someone reads their model cards. Four rows count as commercial-safe (TRELLIS.2, ACE-Step 1.5, Wan 2.2, CogVideoX 2B); the last two rest on a third-party comparison, so read their model cards before relying on them in production. Hosted engines' model names are unknown to the registry, so Commercial-safe mode blocks them unless you list them in `ZEROS_COMMERCIAL_ALLOW`.
- **`check:clean`.** The registry names open-weight models. If one of your banned names is also in the registry (for example a hosted model from the same family), `npm run check:clean` will flag it: delete that entry or fragment.
- **Typography was not seen.** The sandbox had no network, so screenshots used fallback fonts; fonts load from Google Fonts in production. Layout, colour and contrast were checked; the exact look of each type pairing was not.
- **Not measured live.** The new archetypes were tuned on Zeros' own template pages. Model-written pages use the same vocabulary, but no live engine keys were available here, so the prompt change (13 directions listed) is untested against a real model, and no performance budget (LCP/CLS/INP) was measured.
- **Open-weight 3D, video and music** are still the in-app engines. The registry is ready for a GPU worker (models, VRAM, tiers, licences); the worker itself is not built.
- **Per-browser ledger.** The Uniqueness Guard ledger lives in the browser per account id. Server-side persistence needs a Supabase table and a migration, which could not be tested here.

## Worker (services/zeros-worker): built in this round

Built and tested here: a job scheduler with priorities, aging, one heavy model resident at a time, cancel and resume from checkpoints, streamed progress, a result cache
and time estimates; hardware tiers; a Commercial-safe filter shared with the app; Song, 3D Model, Video and Studio pipelines with quality gates and provenance; an
HTTP API with bearer auth, loopback rule, rate limits and SSE; and an evaluation harness. The worker has 135 tests (all passing) and its README lists every limit.

Measured by `make eval-worker` (`evals/worker/SCOREBOARD.md`): song loudness, true peak, clipping, tempo, key and clicks on six songs (all pass, true peak checked
with ffmpeg); 3D watertight and complete PBR on twelve models (pass), a 400-case repair corpus (all repaired), print gate correctness (pass); video A/V offset,
duration, loudness and retry rate on three films (pass). Not measured, because they need models or services this environment does not have: lyric match, text-audio
alignment, silhouette IoU against real reference pictures, identity drift, prompt adherence, lip-sync, the measured gap to commercial systems, the browser pixel check
and Lighthouse (the browser check is run separately with `npm run test:browser:art`).

Deviations and gaps, stated plainly: the API uses the standard library because FastAPI could not be installed here; VRAM accounting and eviction are tested with a
recording loader, but real weight loading is not implemented (needs a GPU host); the built-in engine is procedural, not generative; the Dockerfile, compose overlay and
CI workflow are written but were not run (no Docker or CI runner here); quad retopology, boolean union, FBX, auto-rigging and checksummed model downloads are not built;
the C2PA manifest is unsigned; the web app's concept chooser and show-my-work drawer are not built.

## Mode status (stated honestly)

Peak quality is not reached for any of the six modes. The spec's peak targets are proprietary-class systems, and parity cannot be claimed without benchmarks against them. The local work is listed per mode.

| Mode | Verdict | Local work done | Still missing for peak |
|---|---|---|---|
| Web (with the Deep toggle) | Partly | Self-hosted SearXNG source, tested against a mock instance | Embedding and cross-encoder reranking (need models); extraction of JavaScript-heavy pages; measured answer quality |
| Deep Research | Mostly; quality unmeasured | Nothing new | Benchmarked quality (the repo records "quality varies") |
| Image | Partly | Classical inpaint (exemplar-based, plus Telea) and outpaint as the `image_edit` job, with provenance in the PNG. Exemplar fill measured at 60.5 dB PSNR on a periodic texture with ground truth; that is not a photo benchmark | Generative inpaint and outpaint (need an image model); mask editing in the app's Image mode; multi-reference character consistency |
| 3D | No | Voxel union for print: touching parts merge into one closed surface. A coffee mug prints as a final result (one piece, 12.4 mm minimum wall). A table lamp stays a draft with two pieces | Quad retopology, FBX export, the browser editor, auto-rigging, and a trained image-to-3D model |
| Song | No | Classical stem job: harmonic/percussive and centre/side splits that reconstruct the mix exactly (error below 1e-6) | Vocals and Max Mode in the app; section repaint in the app; mashup; lyric match (ASR) and CLAP alignment, which are not measured; a trained separator |
| Code | Partly | Measured on all 26 sites: Largest Contentful Paint and layout shift, visible keyboard focus, and click-to-next-frame (median 33 to 103 ms, one site at a time) | Lighthouse and axe-core runs (not installed here); field INP (needs real-user data); a visual critique loop; the concept chooser |
| Video | No | Motion-compensated frame interpolation, Lanczos upscaling with sharpening, deflicker and stabilisation, all ffmpeg filters. Audio mastered 3 dB under the limit after measuring AAC overshoot of 0.5 dB and 1.2 dB | Generative video (needs a GPU model); voiceover (no speech synthesiser here); lip-sync, identity and prompt-adherence measurement |

Evaluation (`make eval-worker`): 17 measured pass, 0 fail, 9 not measured. Worker tests: 135 pass. Browser run (all 26 sites): 189 checks pass.

About the interaction measure: the browser's event-timing entries include the test harness's input delivery, which dominates in this sandbox, so they are logged but not used as INP. The earlier INP-like gate measured the harness and failed on 14 sites; it was replaced by click-to-next-frame, which measures the page. That proxy is not INP, and field INP needs real-user data.

## Part 10 · Audit v4 (2026-12-01)
Full report: `docs/AUDIT_v4.md`. In short: conversation memory of everything built (ledger, code versions, positions, persistence), a server-side fetch guard and a
reader fallback, repository hygiene (`.env` was not ignored), baseline security headers on every deployment, worker hardening and honest identity wording.
**Not done:** the worker is still not connected to the web app (nothing in `src/` calls it), so the self-hosted GPU pipelines are not reachable from the product.
