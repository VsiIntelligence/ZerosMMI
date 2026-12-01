# Changelog

## v4: audit and fixes (2026-12-01)

Memory of what was built (one conversation):
- New artifact ledger (`src/lib/artifact-ledger.ts`): every picture, 3D model, website, song, film, research report and code block of a chat, in order, with stable ids,
  versions for rewritten code, and flags for items that can no longer be opened. The inventory is sent with every model call (the browser builds it, `api/chat.ts` fences
  and caps it, the system prompt carries the rules for using it); the full content of what a request points at is added. Before, the model saw only the last 14 messages as
  plain text, never an attachment, and edited long code from a copy cut at 8,000 characters.
- Requests are resolved by position and meaning: "the first song", "the 3rd picture", "the previous model", "the original script", "all the pictures", a word of the title,
  and across kinds ("put the Neon Rain lyrics on a website"). Edit-target selection uses the same rules; "build it again but in blue" is an edit, not a new subject.
- A picture's browser-only `blob:` link is no longer saved as if it would survive a reload; uploads to storage are retried (they were silently optional and lost the picture);
  a picture that did not make it is listed as unavailable and shown with a note. Very long chats are loaded in pages (a single request stopped at 1,000 rows and dropped the newest messages).

Safety and reliability:
- Server-side fetches: private, loopback, link-local and metadata addresses are refused in every spelling, redirects are followed by hand and re-checked, names are resolved and
  checked. robots.txt matching no longer builds a regular expression from the site's own file (a hostile file could stall the server) and its rule count is capped.
- Pages are read directly when the free reader service fails or is rate-limited (it was the only path); optional `JINA_API_KEY`; HTML-to-text in one linear pass.
- Chat route: bodies over 1.5 MB are refused (413); a body that is `null`, a number or a list is a 400, not a crash.
- Baseline security headers (nosniff, frame, referrer, permissions, HSTS over https, no-store for `/api`) on every response of the app's own server; before, only hosts that read `public/_headers` sent them.
- Offline chat and picture cache is cleared on sign-out.
- Worker: per-connection socket timeout (an idle connection held a thread for ever) and a bounded rate-limit table.
- Repository: `.env` is git-ignored (it was not), `.dockerignore` added (the build copied `.env` and the host's `node_modules`), `.env.example` added, Python and worker data ignored, container runs as `node` with a health check.
- Persona: the length rule no longer contradicts itself, and the identity text no longer claims that no other company is involved.
- The crawler's User-Agent contact link is now `ZEROS_BOT_URL` instead of a domain not shown to be ours.

Tests: 1,256 in `npm test` (was 987); worker 135 (was 131).

## Unreleased: local upgrades without a GPU

- 3D: print mode merges touching closed parts with a voxel union (surface nets). The grid is tied to the wall thickness, and the union is retried at a finer grid when the result is not watertight. A mug prints as one piece; a lamp stays a draft with two pieces.
- Image: classical inpaint (exemplar-based and Telea) and outpaint as the `image_edit` job, with provenance written into the PNG tEXt chunk.
- Song: classical stem separation (harmonic/percussive and centre/side) as the `stems` job, reconstructing the input exactly.
- Video: motion-compensated frame interpolation (48 or 60 fps), Lanczos upscaling to 720 or 1080 with sharpening, deflicker and stabilisation. Audio is mastered 3 dB under the limit after measuring AAC overshoot.
- Evaluation: a rounding bug made every NumPy-boolean result show as "not measured"; fixed. Image and stem rows added. 3D uses one candidate in the evaluation to keep the run within the time limit.
- Browser: the timed interaction moved to a sequential pass. The earlier event-timing gate measured the test harness rather than the page and was replaced by a click-to-next-frame proxy (median of five clicks, one site at a time), which is not INP.

- Web: optional self-hosted SearXNG source (`ZEROS_SEARXNG_URL`), tested against a mock instance.
- Code: Largest Contentful Paint and layout shift measured on all 26 sites at every width, within budget on local files.
- SPEC_STATUS now has a per-mode table that states which modes are not at peak and what is still missing.

## Worker (services/zeros-worker)

- New optional backend: job scheduler with VRAM accounting, cancel and resume, streamed progress, result cache, queue time estimates; standard-library HTTP API with
  bearer auth, loopback rule, rate limits, uploads, SSE and asset downloads.
- Song pipeline mastered 1 dB under the limit (measured: our meter and ffmpeg's differ by up to 0.15 dB on music, AAC adds about 0.5 dB).
- 3D Model pipeline: Modeling Brief and plan critique, candidates, repair, decimation, UV unwrap, PBR baking, QA gate, print checks, GLB/OBJ/USDZ/STL/3MF, edits.
- Video pipeline and Studio chain: procedural and supplied keyframes, camera moves, dissolves, grade, subtitles, mastered audio, MP4/WebM/GIF, timeline edits.
- Evaluation harness (`evals/worker`) with fixed prompt sets; the scoreboard states what was not measured.
- A key-shaped fixture in tests/engines-v6.mts was replaced with an obviously fake value.
- Model registry gained a download command per entry and a generated download script.
: art-directed sites, one layout system per direction, model registry, Commercial-safe mode

### Websites (Code mode)
- 13 art directions instead of 5 tokens-deep ones: the original editorial, tech, luxe, bold, soft plus swiss, kinetic, retro, organic, stage, story, bento and webgl. Each restyles the whole page (header, hero, grids, cards, footer), has its own motion pattern and nav/hero variants, 3 vetted AA palettes and curated open-licence type. Five have a signature interaction (kinetic scroll-skew, 3D stage tilt, story progress rail, swiss grid key, a live WebGL shader field that stays still under reduced motion).
- Three concepts per build, scored against the subject, any look you ask for ("make it brutalist", "use concept B") and your own history; the best is built and the notes say what was considered.
- Uniqueness Guard v2 also tracks layout system, motion pattern and palette, switches a repeated layout or motion, and falls back to the least recently used font instead of the most recent one.
- Brand and alternate-theme colours are now readable as TEXT (4.5:1) on the page, sections and cards, not only 3:1 on the page; call-to-action bands use one ink that reads across their gradient.
- New rendered-page check (`npm run test:browser:art`): 26 sites in Chromium at four widths, WCAG AA measured on real pixels in both themes, and each signature interaction exercised.

### Licences
- Model registry (`src/lib/models/registry.data.ts`, generated `models/registry.json` and `docs/MODEL_REGISTRY.md`): licence class, VRAM, hardware tier and how well each fact was verified, for 30 models.
- Commercial-safe mode (`ZEROS_COMMERCIAL_SAFE`, `ZEROS_COMMERCIAL_ALLOW`): fails closed, covers every configured model list and engine-reported models, `npm run commercial` shows what it keeps and removes.

### Tests
- 987 unit/integration tests (874 existing, 69 art direction, 35 model registry, 9 SearXNG). No new dependencies, keys or providers.

## Unreleased: Deep Research, checked citations, image critic, unique open-font sites

- Web answers cite only pages that were actually read (robots.txt respected, paywalls skipped, fetched text treated as untrusted).
- Deep Research (Web + Deep): planned sub-questions, verified claims with evidence, contradictions, limitations, MD/PDF/DOCX export, live progress.
- Pictures are checked by a vision critic with OCR and revised up to 3 times; drafts say what failed. AI provenance is embedded as XMP.
- Websites use open-licence fonts and avoid repeating a person's recent fonts and colours.
- Licence manifest and check, evals with a scoreboard, Docker/Node self-hosting. No new API keys or providers.

## Unreleased: apps that work, reliable pictures and 3D, edits that remember, runnable code

### Apps
- Connected apps are checked, not assumed. "Test all connected apps" and "Test this app" make a live, read-only call through each app and say what to fix: reconnect, switch on for chat, or a permission that is missing. Expired sign-ins are renewed automatically when the service allows it.
- The action for a request is found by matching the request against the app's full action list, with synonyms, a search the assistant can use when the first list misses, and arguments converted to each action's own types before anything is sent. Large answers are trimmed to whole items.
- Changes are refused unless the person asked for one and "Allow changes" is on. Deleting, cancelling and refunding need explicit words. Requests that only read never change anything.
- Every app can reach its own web API as a last resort, so anything the person's account can do is reachable. GitHub can be authorized directly, without the connector service.
- Signing in finishes before an app is switched on, so an app shows as connected only when it really works.

### Pictures
- A picture no longer fails with "no picture models are set". Picture models are found by asking the engine what it offers, a second engine's picture endpoint is tried, and as a last resort a drawn illustration is returned, marked as drawn. The request is charged once.
- "Make it night" changes the previous picture, using the prompt it was made from and the picture itself when it can be read.

### 3D models
- A busy or briefly unavailable engine is asked again (rate limits, server errors, dropped connections). Models the engine no longer offers are skipped and remembered for five minutes.
- A 3D request falls back to the agent when every text engine is down. Failed requests are not charged.
- A new model gets its planning step; an edit reuses the previous model's code. The reviewer is asked again before a review is given up.
- The downloadable GLB, OBJ, PLY and STL files are checked by reading them back: vertex and face counts match the measured mesh, every edge is shared by two faces, normals are unit length.

### Songs and films
- A length the person asks for is honoured. "A 30 second song" renders as a 30-second track: the lyric is shortened to a verse excerpt and the hook. Songs of 45 seconds and up keep their arrangement.
- Songs and films revise the previous one when a request changes it. The earlier artifact is chosen by what the request mentions.
- The built-in film template keeps its 45-second layout and says so when another length was asked for.

### Code
- Code blocks in replies can be copied. JavaScript can be run: it executes in a sandbox with no page, storage or network access, its output is shown, and a run that goes past its time limit is stopped. HTML can be previewed in a frame with no network access. Other languages are shown as code only.

### Owner diagnostics and tests
- A diagnostics address reports what is configured and the recent engine failures, with no keys shown (see ENVIRONMENT.md).
- New suites: artifact memory, length rules, code runner, the app checks, engine behaviour and 3D delivery.
- Browser checks (`npm run test:browser`, see tests/browser/README.md) run the code runner, code blocks, the Apps panel, a song, the 3D viewer and full build, a website and its host, and a film in Chromium.

## v5: monthly plans, promo access, one account = one set of data, a private engine room

### Billing
- **Bronze ($25) and Gold ($50) are monthly subscriptions**, billed by PayPal every month until cancelled. The old one-time purchase (which unlocked a plan forever) is gone.
- A plan works for the month that was paid for. When the next payment does not arrive, access ends (2-day grace while PayPal retries). The server re-reads PayPal near the end of each month, and PayPal webhooks (renewals, cancellations, refunds) are applied at once.
- Zeros checks the PayPal plan before every checkout (monthly, USD, no end, no trial, exact price) and each payment after it (exact amount, right account, active). Nothing unlocks from what the browser says.
- Upgrading Bronze to Gold starts Gold and cancels Bronze so nobody is charged twice. Gold cannot be bought down to Bronze on top of itself. Cancelling stops future payments and keeps the paid month. Settings, Account shows the renewal date and a Cancel button.
- Plans bought under the old one-time model (which had no end date) keep access for a 30-day transition counted from the day the migration runs, then must subscribe monthly. The length is one line in the migration.

### Promo code
- Setting `PROMO_CODE` on the server lets anyone who types that exact value use Zeros free and unlimited, on their own account. The value is compared in constant time on the server and is never sent to the browser. Guessing is rate-limited per account and per address. Changing or removing the variable ends access for everyone who used the old code.

### No plan, no access
- Image generation, narration, memory, the 3D and website reviews had **no sign-in and no plan check**; anyone on the internet could spend the engines. All of them now require a signed-in account with a plan or a promo, and every one counts against the 24-hour allowance (Bronze 100, Gold 500). The public GET form of image generation is removed.
- One shared access check is used by every route that costs money, with refunds when the work could not be done.

### Data belongs to the Google account
- The wallpaper (including an uploaded image), the reasoning level and the memory switch were stored once per browser and shared by every account on it. They are now saved with the account (any device) and cached under the account's id; signing out or switching accounts clears the previous account's cache. Guests are never stored.
- The plan status in the page is reset whenever the signed-in account changes.

### A private engine room
- Engine addresses, key header names, model names and voice names are now server-side settings (see ENVIRONMENT.md); none is written in the code.
- Responses no longer carry the provider and model headers. Errors shown to people are plain and name nothing. An output filter replaces any name the assistant uses to describe itself with "Zeros" (`ZEROS_HIDE_TERMS`).
- Browser code, tests, docs and configuration contain no engine or tool names. `npm run check:clean` proves it.

## Earlier versions
Songs, 3D, voice, websites, video, the settings window, the apps directory and the plan sheet were built in versions 1 to 4.
