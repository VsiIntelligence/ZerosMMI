# Licenses

Machine-readable manifest: `licenses.json` (regenerate with `node scripts/licenses.mjs`; `npm run licenses` fails the build if a production dependency is not commercial-safe).

## Code dependencies (production, 533 packages, measured 2026-11-18)

| License | Packages |
|---|---|
| MIT | 417 |
| Apache-2.0 | 55 |
| ISC | 25 |
| BSD-3-Clause | 15 |
| MPL-2.0 | 12 (file-level copyleft; we do not modify them) |
| 0BSD, Python-2.0, CC-BY-4.0, BlueOak-1.0.0, Unlicense, MIT AND Zlib, MIT AND ISC | 1–2 each |
| (MIT OR GPL-3.0-or-later) — jszip | 1, used under MIT |

No GPL/AGPL/SSPL/non-commercial license is in the production tree.

## Fonts

All 39 web-design fonts in `src/lib/web/fonts.ts` are SIL Open Font License 1.1 families served from Google Fonts (each checked to return HTTP 200). OFL allows commercial use and embedding; the fonts are linked, not redistributed.

## Services (no new providers were added)

| Service | Used for | Terms |
|---|---|---|
| Engine A (ZEROS_A_*) | reasoning, critics, vision, pictures, voice | provider ToS for your plan |
| Engine B (ZEROS_B_*) | reasoning fallback, transcription | provider ToS |
| Engine C (ZEROS_C_*) | agent for Medium and Complex requests | provider ToS |
| Engine I (ZEROS_I_*) | pictures | per-model terms; some image models are non-commercial — check before selling outputs |
| Keyless public search (DuckDuckGo HTML, Bing RSS, Google News RSS, Wikipedia REST, arXiv API, r.jina.ai reader) | web search, page reading | robots.txt respected; paywalls never bypassed; Wikipedia text CC BY-SA, attributed by citation |
| Supabase, Firebase Auth, PayPal, Composio | data, sign-in, billing, connected apps | commercial SaaS |

## Commercial-safe mode

Set `ZEROS_COMMERCIAL_SAFE=1` (server setting, off by default) and Zeros uses only models that `docs/MODEL_REGISTRY.md` shows as verified permissive, plus any whose name contains a fragment you list in `ZEROS_COMMERCIAL_ALLOW` (for models whose licence you hold or have checked). Unknown models are blocked, so a hosted model the registry has never heard of needs an allow entry. It applies to every configured model list and to models an engine reports. `npm run commercial` prints what the current settings keep and remove; the owner health report carries the same summary. The registry is data, not legal advice: rows checked against a model card say so (`model-card`), the rest are `secondary`, `spec` or `knowledge` and are treated as unverified. Also available: the dependency gate above (`npm run licenses`) and the OFL-only font list.

## AI provenance

Generated pictures carry an XMP packet (`Iptc4xmpExt:DigitalSourceType = trainedAlgorithmicMedia`, creator tool "Zeros") and an `X-Zeros-Provenance` response header. This is not a signed C2PA manifest: signing needs a certificate the project does not have.


## Worker dependencies

The worker's runtime dependencies are pinned in `services/zeros-worker/requirements.txt` and listed with their licences in `services/zeros-worker/licenses.json`,
which `tests/test_manifest.py` checks against the pins. numpy and scipy are BSD-3-Clause. opencv-python-headless is Apache-2.0 for OpenCV, and its wheel bundles
third-party libraries under their own licences (including LGPL), listed in the wheel.

**ffmpeg is a GPL build in the environment used for testing (`--enable-gpl`, it includes libx264).** Distributing that binary is subject to the GPL. An LGPL-only build
without libx264 avoids it. Decide this before shipping a binary; the Dockerfile installs the distribution's ffmpeg, which has the same question.

Models are not Python dependencies. They are listed in `models/registry.json` with their licence class and verification level. `scripts/download-models.sh` fetches the
primary models; it does not yet record checksums. Commercial-safe mode uses the registry to refuse any model that is not verified permissive.
