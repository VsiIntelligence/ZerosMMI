# Worker demo script

Everything below runs on a laptop CPU with no network and no keys. Each step says what you should see. Replace `<id>` with the ids the previous step printed.

## 1. Check the environment (about 1 minute)

```bash
cd services/zeros-worker
python3 -m unittest discover -s tests -t . 2>&1 | tail -3
```
Expected: `Ran 131 tests ... OK`.

## 2. Start the API

```bash
ZEROS_WORKER_DATA=/tmp/zeros-demo python3 -m zeros_worker &
curl -s localhost:8790/health
```
Expected: `{"ok": true, "version": "1.0.0", "commercial_safe": false, "tier": "T0"}` on a machine without a GPU. The address is loopback, so no token is needed.

## 3. A product 3D model (a second or two)

```bash
curl -s -X POST localhost:8790/jobs -H 'Content-Type: application/json' \
  -d '{"kind":"model3d","params":{"prompt":"a blue ceramic vase","use_case":"product","texture":512,"seed":3,"candidates":1}}'
```
Expected: a job with `"state": "queued"` or `"running"`. Watch it: `curl -N localhost:8790/jobs/<id>/stream`. It ends with `event: end` and `"state": "done"`.
Then `curl -s localhost:8790/jobs/<id>` shows `"status": "final"`, the failed-check list (empty), the critic scores, and the asset ids for the GLB, OBJ zip, USDZ, the QA contact sheet and the turntable.
Download the GLB with `curl -OJ localhost:8790/assets/<glb-id>` and open it in any glTF viewer. Its `asset.extras` says `ai_generated: true`.

## 4. A print that is refused, and why (a few seconds)

```bash
curl -s -X POST localhost:8790/jobs -H 'Content-Type: application/json' \
  -d '{"kind":"model3d","params":{"prompt":"a coffee mug","use_case":"print","height_mm":100,"texture":512,"candidates":1}}'
```
Expected: `"status": "draft"` with `"failed_checks": ["print_single_piece"]`. The handle is a separate closed surface, so it would print detached; the gate says so rather than shipping a broken file.

## 5. Edit a part (no re-modelling; the rest of the model is untouched)

Take the `state` object from step 3's result and submit:

```bash
curl -s -X POST localhost:8790/jobs -H 'Content-Type: application/json' \
  -d '{"kind":"model3d_edit","params":{"state": <state-from-step-3>, "instruction": "make it taller"}}'
```
Expected: `"status": "final"` and an `edit` block listing `unchanged_parts` and `unchanged_geometry_identical`.

## 6. A song, measured by ffmpeg (about 5 seconds)

```bash
curl -s -X POST localhost:8790/jobs -H 'Content-Type: application/json' \
  -d '{"kind":"song","params":{"prompt":"a calm piano ballad","genre":"ballad","tempo":70,"key":"C major","duration_s":24,"takes":2,"seed":1,"vocal":"none"}}'
```
Expected: `"status": "final"`. The WAV in its assets is -14 LUFS and at or below -1 dBTP when `ffmpeg -i <file> -af ebur128=peak=true -f null -` measures it.

## 7. A short film with subtitles and a GIF (about 10 seconds)

```bash
curl -s -X POST localhost:8790/jobs -H 'Content-Type: application/json' \
  -d '{"kind":"video","params":{"prompt":"Dawn over a calm lake. Mist lifts from the water.","duration_s":6,"resolution":"360p","aspect":"9:16","grade":"warm","formats":["mp4","gif"],"seed":11}}'
```
Expected: `"status": "final"`, a measured duration within 0.1 s of the timeline, an audio-video offset of 0 ms, and an SRT asset with the sentences as cues.

## 8. A music video (about 10 seconds)

```bash
curl -s -X POST localhost:8790/jobs -H 'Content-Type: application/json' \
  -d '{"kind":"studio","params":{"prompt":"a night drive through neon rain","genre":"synthwave","duration_s":12,"resolution":"360p","seed":21}}'
```
Expected: `"status": "final"`, sections listed (intro, verse, chorus, outro), and a film about 10.6 seconds long. The film is shorter than the request by the dissolve overlaps, and the result says so.

## 9. The scoreboard

```bash
make eval-worker   # or: python3 evals/worker/run_evals.py
```
Expected: about three to four minutes, then `17 pass, 0 fail, 9 not measured`. Open `evals/worker/SCOREBOARD.md`: the not-measured rows are the targets that need a model this machine does not have.

## Stop

```bash
kill %1
```
