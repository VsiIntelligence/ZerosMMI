# Zeros worker

The optional self-hosted backend for Zeros: a job queue with VRAM-aware scheduling, an asset store with provenance, and four media pipelines (Song, 3D Model,
Video, Studio) plus the signal-processing and geometry they need. It runs on any machine with Python 3.12 and ffmpeg. Model backends are plugged in as
commands, so no model library is imported, no key is required, and nothing calls a paid service.

Start with the honest status below; the rest of this file is how to run it.

## What is built, and how each part is checked

| Part | Built | Checked by |
|---|---|---|
| Job queue and scheduler: priorities with aging, one heavy model resident at a time, LRU eviction, cancel and resume from checkpoints, streamed progress, result cache, queue position and time estimates | yes | `tests/test_core.py` (23 tests) |
| Hardware detection and tiers T0 to T3 (nvidia-smi, Apple Silicon, overrides) and per-tier capabilities | yes | `tests/test_core.py` |
| Model registry shared with the web app; Commercial-safe filtering | yes | `tests/test_core.py`, `tests/test_manifest.py` and the app's `tests/model-registry.mts` |
| Song: blueprint, lyric rubric, takes, ranking, quality gate, mastering to -14 LUFS and -1 dBTP, WAV 24-bit 48 kHz, MP3, stems, .lrc, provenance | yes; the built-in renderer is instrumental only | `tests/test_song.py`, `tests/test_dsp.py` (loudness cross-checked against ffmpeg's ebur128) |
| 3D Model: Modeling Brief with a plan critique, candidates, repair, decimation, UV unwrap, PBR baking, QA gate, print checks, GLB, OBJ with MTL, USDZ, STL and 3MF, edits | yes; the built-in engine makes blockouts for six families | `tests/test_threed.py`, `tests/test_geometry.py` (80 repair defect cases, all watertight) |
| Video: keyframes, camera moves, dissolves, grade LUT, burned-in subtitles, mastered audio, proxy QA with retries, MP4, WebM and GIF, timeline edits | yes; keyframes are procedural, pictures you supply, or an image command | `tests/test_video.py` |
| Studio: song, section-aligned keyframes, film, final cut as one checkpointed job | yes | `tests/test_video.py` (studio test) |
| HTTP API: bearer auth, loopback rule, rate limits, uploads, jobs, SSE, asset downloads, JSON errors | yes, on the standard library | `tests/test_server.py` |
| Evaluation with fixed prompt sets and a scoreboard | yes | `evals/worker/run_evals.py` (see `evals/worker/SCOREBOARD.md`) |
| Image repair, classical: exemplar inpaint, Telea, outpaint, PNG provenance | yes (not generative) | `tests/test_image.py` (8 tests; exemplar beats Telea on a textured hole with ground truth) |
| Stem separation, classical: harmonic/percussive and centre/side | yes (not a trained separator) | `tests/test_stems.py` (4 tests; exact reconstruction) |
| Container, compose overlay, CI workflow | written, NOT run here (no Docker or CI runner in the build environment) | to be run |

Running the whole worker suite: 135 tests, all passing (three to six minutes depending on the machine, mostly the video and song renders).

## Honest limits

- **Web framework.** The spec names FastAPI. It could not be installed in the environment this was built in, so the API uses `http.server`. The routes and error shapes are the same; porting is a small change, and it has not been done.
- **The built-in engine is not a generative model.** It builds blockouts for vase, bottle, cup, lamp, column and ring, and a placeholder sphere for anything else. It does not read pictures; a reference picture only scores the silhouette of its candidates. Its songs are instrumental. Its video animates keyframes with camera moves; it does not generate video from text.
- **Real generation needs a model command**, configured through `ZEROS_WORKER_3D_CMD`, `ZEROS_WORKER_MUSIC_CMD`, `ZEROS_WORKER_IMAGE_CMD` or `ZEROS_WORKER_ASR_CMD`. None of the model commands could be run here (no GPU, no network), so their adapters are tested with stand-in commands only.
- **VRAM loading is a stub.** The scheduler accounts VRAM, evicts least-recently-used models and keeps heavy models exclusive, and the tests prove that with a recording loader. Loading real weight files is not implemented: that needs a GPU host.
- **Meshes.** Decimation is quadric-error vertex clustering, not quad retopology. Normal maps are a nearest-face transfer (approximate). Ambient occlusion is an approximate vertex estimate. Parts that only overlap stay separate closed surfaces, because there is no boolean union; print mode refuses such models and says why. FBX is not written (it needs Blender or the Autodesk SDK). Auto-rigging is not built.
- **Quality targets not measured.** Lyric match (needs ASR), text-audio alignment (needs a CLAP-class model), silhouette IoU against real reference pictures, identity drift across video shots (needs a face model), prompt adherence (needs a vision-language model) and lip-sync (needs a speech model) are reported as not measured. The evaluation makes no parity claim with any commercial system.
- **Loudness headroom.** Measured on this machine: our true-peak meter reads up to about 0.15 dB hotter than ffmpeg's ebur128 on dense music, and AAC encoding adds about 0.5 dB. Songs and films are mastered 1 dB under the -1 dBTP limit, and the encoded or written file is what gets measured.
- **Security.** Uploads are checked by content, not by extension; commands run without a shell and placeholders cannot add arguments (tested with a hostile prompt). Generated files carry an unsigned provenance manifest, not a C2PA signature (that needs a certificate the operator must provide).
- **Storage.** The result cache and the job history are per deployment in SQLite. The web app's style ledger is per browser.

## Run it

```bash
cd services/zeros-worker
python3 -m unittest discover -s tests -t .      # the whole suite
ZEROS_WORKER_DATA=./worker-data python3 -m zeros_worker   # 127.0.0.1:8790, no token needed on loopback
```

To listen on any other address, set a token first (the server refuses otherwise):

```bash
export ZEROS_WORKER_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
ZEROS_WORKER_HOST=0.0.0.0 python3 -m zeros_worker
```

The repository root also has `make worker-test`, `make worker-run`, `make eval-worker` and `make lint-py`.

## API

Every route except `GET /health` needs `Authorization: Bearer <token>` (or a loopback caller when no token is set). Every request is rate limited per client
address (`ZEROS_WORKER_RATE_PER_MIN`, default 120 per minute). Errors are JSON: 400 for bad input with the reason, 401 for auth, 404, 413 for a body too large,
429 for the rate limit, 500 with no internal detail (the job's event log holds the traceback).

| Method and path | Purpose |
|---|---|
| `GET /health` | status, version, Commercial-safe flag and hardware tier (no paths, no model names) |
| `GET /status` | full status: hardware, backends, degraded features, job kinds, capabilities per tier |
| `POST /uploads` | raw file body with an `X-Filename` header; returns `upload_id` and its detected kind |
| `POST /jobs` | `{"kind": "...", "params": {...}, "priority": 0, "use_cache": true}`; returns the job with its queue position and time estimate |
| `GET /jobs?state=&limit=` | recent jobs |
| `GET /jobs/{id}` | one job: state, params, result, queue position, estimated wait |
| `GET /jobs/{id}/events?after=N` | progress events after sequence N |
| `GET /jobs/{id}/stream?after=N` | the same as server-sent events, ending with `event: end` |
| `POST /jobs/{id}/cancel`, `POST /jobs/{id}/resume` | cancel a queued or running job; resume a cancelled or failed one from its last finished step |
| `GET /assets/{id}` | download a file (with its content type); `GET /assets/{id}/meta` for its provenance and critic record |

### Job kinds and their parameters

- **`song`**: `prompt` (required), `genre` (pop, rock, hip-hop, lo-fi, house, edm, ballad, jazz, country, folk, r&b, metal, ambient, reggae, latin, funk, indie, trap, synthwave, gospel, other), `mood`, `language`, `tempo` (40 to 220), `key` ("A minor"), `duration_s` (5 to 480), `lyrics` (scored, never rewritten), `vocal`, `takes` (1 to 8), `max_mode`, `seed`, `structure`, `targets`.
- **`song_edit`**: `blueprint` (from a song result), `seed`, `section` (index or name), `instruction` (bigger, quieter, no drums, no bass, no lead, add strings, add a lead, add drums). It reports that the other sections are sample-identical.
- **`master`**: `upload_id`, `target_lufs` (-24 to -6), `true_peak_db`, `low_shelf_db`, `high_shelf_db`.
- **`analyze`**: `upload_id`; returns loudness, tempo, key, clipping, glitches, silence gaps and spectral balance.
- **`stems`**: `upload_id`; classical harmonic, percussive, centre and side stems, with the reconstruction error measured. These are not a trained separator, and the side stem is an approximation.
- **`image_edit`**: `upload_id`, `operation` (`inpaint` with a `mask_upload_id`, where white marks what to fill, or `outpaint` with `pad` for left, top, right and bottom up to 512 px), `method` (`exemplar` or `telea`). Classical algorithms: they copy visible texture and cannot invent scenes. Provenance is in the PNG.
- **`model3d`**: one of `prompt`, `image_upload_id` (a reference picture) or `mesh_upload_id`; `subject` (vase, bottle, cup, lamp, column, ring, blob), `use_case` (game, print, arvr, product, art), `print`, `height_mm`, `wall_mm`, `material` (glaze, matte, wood, metal, plastic), `polygon_budget` (500 to 200000), `texture` (512, 1024 or 2048), `candidates` (1 to 4), `seed`, `scale`, `dims`.
- **`model3d_edit`**: `state` (from a 3D result) and `instruction` (bigger, smaller, taller, shorter, wider, thinner, smoother, "move the handle up 10%", "make the handle red"). It reports which parts were unchanged and whether their geometry is identical.
- **`video`**: `prompt` or `shots` (each with `text`, `seconds`, `camera`, `image_upload_id`, `green_upload_id`, `background_upload_id`, `colour`, `region`), `duration_s` (2 to 120), `fps` (24 or 30), `aspect` (16:9, 9:16, 1:1), `resolution` (360p, 720p, 1080p), `music` (none, procedural, upload), `music_upload_id`, `grade` (none, warm, cool, mono, cinematic), `subtitles`, `formats` (mp4, webm, gif), `seed`.
- **`video_edit`**: `timeline` (from a video result) and `ops`: `trim`, `slow`, `extend`, `camera`, `background` (green-screen composite), `region` (inpaint a box), `grade`, `subtitles`. It reports which shots changed and whether the others kept identical keyframes.
- **`studio`**: `prompt`, `genre`, `duration_s` (8 to 120), `tempo`, `key`, `seed`, `resolution`, `aspect`, `fps`, `grade`, `subtitles`, `formats`. Stages: song, keyframes aligned to the sections, film, final cut.

Each finished job records a result, a `status` of `final` or `draft`, the failed checks by name, the critic's scores, and the assets with their provenance. A draft
says exactly which check it failed; it is never presented as final.

## Environment

| Variable | Meaning |
|---|---|
| `ZEROS_WORKER_DATA` | data directory (SQLite database, uploads, assets, work files); default `./worker-data` |
| `ZEROS_WORKER_HOST`, `ZEROS_WORKER_PORT` | bind address (default 127.0.0.1) and port (8790) |
| `ZEROS_WORKER_TOKEN` | bearer token; required for any non-loopback bind |
| `ZEROS_WORKER_RATE_PER_MIN` | requests per minute per client (120) |
| `ZEROS_WORKER_MAX_UPLOAD_MB` | upload size limit (300) |
| `ZEROS_WORKER_MUSIC_CMD`, `ZEROS_WORKER_MUSIC_MODEL` | a music model command and its registry id |
| `ZEROS_WORKER_3D_CMD`, `ZEROS_WORKER_3D_MODEL` | an image-to-3D or text-to-3D command (placeholders `{prompt}`, `{image}`, `{seed}`, `{out}`) and its registry id (default trellis-2-4b) |
| `ZEROS_WORKER_IMAGE_CMD`, `ZEROS_WORKER_IMAGE_MODEL` | a keyframe image command (`{prompt}`, `{seed}`, `{w}`, `{h}`, `{out}`) and its registry id (default qwen-image, which is not verified: refused unless cleared) |
| `ZEROS_WORKER_ASR_CMD` | a speech-to-text command (`{audio}`, `{out}`) for the lyric-match check |
| `ZEROS_WORKER_LLM_URL`, `ZEROS_WORKER_LLM_KEYS`, `ZEROS_WORKER_LLM_MODELS` | an OpenAI-compatible planner for blueprint and lyric prose. If unset, `ZEROS_B_URL`, `ZEROS_B_KEYS` and `ZEROS_B_MODELS` (the app's own settings) are used. Optional: without it the worker plans with its rules |
| `ZEROS_WORKER_BACKEND`, `ZEROS_WORKER_VRAM_GB`, `ZEROS_WORKER_GPUS`, `ZEROS_WORKER_NAME` | override hardware detection (containers, shared GPUs) |
| `ZEROS_COMMERCIAL_SAFE`, `ZEROS_COMMERCIAL_ALLOW` | the same switch as the web app: only verified-permissive models run, unless you clear one by name |

## Files

`zeros_worker/` holds `service.py` (the composition root), `server.py` and `__main__.py` (the API), `scheduler.py`, `store.py`, `hardware.py`,
`registry.py`, `llm.py`, `provenance.py`, `backends/` (procedural music and the command adapters), `dsp/` (WAV, loudness, mastering, analysis, lyrics),
`geometry/` (mesh I/O, repair, UV and rendering, texture baking) and `pipelines/` (song, threed, video, studio). `tests/` has seven modules run by
`unittest`. `requirements.txt` pins the three numerical packages; `licenses.json` lists every runtime dependency with its licence (ffmpeg is a GPL build here).
The `Dockerfile` and `docker-compose.worker.yml` are written but not built.
