# Worker scoreboard

Generated 2026-11-28T15:23:48Z on x86_64 (1 CPUs), ffmpeg version 6.1.1-3ubuntu5 Copyright (c) 2000-2023 the FF.

**17 measured and passing, 0 measured and failing, 9 not measured** (not measured means the test needs a model or a service this environment does not have).

| Target | Measured | Status | Note |
|---|---|---|---|
| song: integrated loudness within 0.3 LU of -14 LUFS (ffmpeg ebur128) (target -14 +/- 0.3) | 6/6 | pass |  |
| song: true peak at or below -1 dBTP (ffmpeg ebur128) (target <= -1 dBTP) | 6/6 | pass |  |
| song: zero clipped runs (target 0) | 6/6 clean | pass |  |
| song: tempo within 2% of the plan (target 2%) | 6/6 | pass |  |
| song: key adherence of at least 0.7 (target >= 0.7) | 6/6 | pass |  |
| song: no clicks or drop-outs (target 0) | 6/6 clean | pass |  |
| song: lyric match with ASR (target >= 90%) | not measured | not measured | needs an ASR command (ZEROS_WORKER_ASR_CMD); none configured here |
| song: text-audio alignment (CLAP-class) (target reported) | not measured | not measured | needs a CLAP-class model; none installed |
| 3D: watertight and manifold on delivered meshes (target >= 95%) | 12/12 | pass |  |
| 3D: complete PBR set (albedo, normal, roughness, metallic, AO) (target 100%) | 12/12 | pass |  |
| 3D: repair corpus (defect cases made watertight, one component) (target reported) | 400/400 (100.0%) | pass | synthetic defects: holes, flips, soups, islands, fins, duplicates |
| 3D: silhouette IoU against reference pictures (target >= 0.80) | not measured | not measured | needs real concept pictures; the self-consistency check is in the test suite |
| 3D: print outputs are final only when one piece with enough wall; drafts name their failures (target all consistent) | 2/2 consistent | pass |  |
| 3D: measured gap to commercial models (target published) | not measured | not measured | no access to proprietary systems; no parity is claimed |
| video: audio-video offset under 80 ms (ffprobe) (target < 80 ms) | 3/3 | pass |  |
| video: duration matches the timeline within 0.1 s (target 0.1 s) | 3/3 | pass |  |
| video: loudness within 1 LU of -14 LUFS, true peak at or below -1 dBTP (target reported) | 3/3 loud, 3/3 peak-safe | pass |  |
| video: shot-retry rate reported (target reported) | 0.000 retries per shot | pass |  |
| video: identity drift across shots (target reported) | not measured | not measured | needs a face-embedding model |
| video: prompt adherence on sampled frames (target reported) | not measured | not measured | needs a vision-language model |
| video: lip-sync (target reported) | not measured | not measured | no dialogue or speech model |
| image: exemplar inpaint of a textured hole, against ground truth (PSNR) (target >= 30 dB) | 60.5 dB | pass | classical method on a periodic texture: not a benchmark for photographs |
| song: stem separation reconstructs the mix exactly (harmonic + percussive, centre + side) (target < 1e-6) | 4.4e-16 | pass | classical separation: the separation quality itself is not a trained model's |
| web: art-direction suite (13 directions, palettes, guard, pipeline) (target all pass) | 69 passed, 0 failed | pass |  |
| web: rendered-page check in Chromium (26 sites, four viewports, AA on pixels) (target all pass) | not measured | not measured | run `npm run test:browser:art` (about four minutes) |
| web: Lighthouse performance >= 90 and accessibility >= 95 (target >= 90 / >= 95) | not measured | not measured | Lighthouse is not installed in this environment |

No row compares Zeros with a proprietary product: the spec's capability targets were not measured against any commercial system.
