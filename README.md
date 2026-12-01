# Zeros AI Studio

ZerosX2.0 by VsiStudio: chat, web search, images, 3D models, songs, websites and videos, with memory, connected apps and a wallpaper that all follow each person's Google account.

## Development

Prefer working locally? You need Node.js and npm — [install with nvm](https://github.com/nvm-sh/nvm#installing-and-updating).

```sh
git clone <this-repository-url>
cd <repository-name>
npm i
npm run dev
```

## Plans

| Plan | Price | Allowance |
|---|---|---|
| Bronze | $25 / month | 100 requests every 24 hours |
| Gold | $50 / month | 500 requests every 24 hours, plus Complex reasoning |

Plans renew every month through PayPal until cancelled. Nothing is free except accounts that redeem the promo code, which are unlimited.

## Before you launch

1. Set the server settings listed in [ENVIRONMENT.md](./ENVIRONMENT.md): engines, PayPal, Supabase and `PROMO_CODE`.
2. Run the database migrations in `supabase/migrations/`, in the order given in ENVIRONMENT.md.
3. Create the two monthly PayPal plans with `npm run paypal:plans`, first in sandbox (`PAYPAL_ENV=sandbox`), then live.
4. Add the PayPal webhook that points at `/api/billing/webhook` and set `PAYPAL_WEBHOOK_ID`.
5. Test a purchase, a cancellation and a promo code end to end in sandbox before you take payments.
6. Run `npm run build`, then check the build output with `ZEROS_BANNED_TERMS=... node scripts/check-clean.mjs --dist-only`.

## Remembering what was built

Zeros keeps a **ledger of everything it builds in a conversation**: every picture, 3D model, website, song, film, research report and piece of code
(`src/lib/artifact-ledger.ts`). Each item has an id (`song-2`, `code-1-v2`), a position, and what is needed to work on it again. A rewrite of earlier code
is version 2 of it, not a stranger. Every request to the model carries the inventory, however long the chat, and the full content of whatever the request
points at ("the first song", "the dragon", "that script", "put the Neon Rain lyrics on a website"). Pictures that never reached storage are listed as
unavailable instead of pretending. See `docs/AUDIT_v4.md` for what changed and why.

## Working on Zeros

- `npm run dev` / `npm run build`: run or build the app.
- `npm run typecheck`: type-check the project.
- `npm test`: run every test suite. No browser, keys or network are needed. It covers billing, promo codes, access on every route, the engines, the identity filter, per-account settings, apps, songs, video and website generation.
- `npm run check:clean`: scan the repository for names that must never appear.
- [CHANGELOG.md](./CHANGELOG.md) lists what changed in each version.
- [ENVIRONMENT.md](./ENVIRONMENT.md) lists every server setting and explains how plans, promo codes and connected apps work.

## Self-hosting and checks

```
make setup        # npm ci
make dev          # local dev server (needs the same variables as Vercel in .env)
make test         # 1,256 unit/integration tests (19 server suites + the run-all driver)
make build        # Vercel build (VERCEL=1)
make build-node   # plain Node server in .output/ (NITRO_PRESET=node-server)
make docker       # docker compose up --build, reads .env
make eval         # live evals -> evals/SCOREBOARD.md
make licenses     # fail on non-commercial-safe dependencies
make browser-art  # render the 13 art directions in Chromium: errors, overflow, AA contrast on real pixels, interactions
make models       # regenerate models/registry.json and docs/MODEL_REGISTRY.md
make commercial   # what would Commercial-safe mode keep and remove for this environment?
```

See `SPEC_STATUS.md`, `MODELS.md`, `LICENSES.md`, `DEMO.md`.


## Worker

An optional self-hosted backend with a job queue, asset provenance, and Song, 3D Model, Video and Studio pipelines. See
[services/zeros-worker/README.md](services/zeros-worker/README.md) for what is built, what is not, the API, and the environment. The demo script is in
[services/zeros-worker/DEMO.md](services/zeros-worker/DEMO.md).

```bash
make worker-test     # 135 tests
make worker-run      # the HTTP API on 127.0.0.1:8790
make eval-worker     # the measured scoreboard (about two minutes)
make lint-py         # the AST lint for the Python code
```
