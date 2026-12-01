# Zeros audit v4: findings, fixes and what is still open

Scope: `ZerosMMI-complete-v3.zip` (454 files: the TanStack Start web app, the Supabase schema, and the Python worker in `services/zeros-worker`).
Date: 2026-12-01. Every claim below was checked against the code or measured; where something could not be checked it says so.

## 1. Verdict

1. **Zeros now remembers everything it builds in one conversation**: pictures, 3D models, websites, songs, films, research reports and code, in order, with versions, however long the chat gets. Before, it did not: see A1 to A6.
2. **Zeros was two products that had never been connected.** The web app is a thin client over hosted engines. The Python worker (music, 3D, image, video pipelines, scheduler, API) is well tested but **nothing in `src/` calls it**. That is the largest open gap (section 5, O1). It is not fixed here, on purpose.
3. **Nobody can honestly promise that Zeros beats Claude, ChatGPT and Kimi** from a code review, including this one. Raw answer quality comes from the engines Zeros runs on, and no head-to-head benchmark could be run offline. Section 6 says what Zeros can credibly own.

## 2. How this was audited

- Read the docs, build files, CI, every config file, the chat route, the persona, the history window, the memory modules, the attachment and persistence path, the search and page-reading path, the worker's HTTP server, the migrations (RLS), the service worker and the offline cache.
- Ran every test suite that exists: 14 TypeScript server suites (816 checks), the `run-all` driver (171), the worker suite (131 tests), and the repository's own checks (names scan, licence manifest, model-registry drift, commercial check, Python lint). **All passed before any change.**
- Ran a project-wide `tsc` (see limits below). It found one real bug in code written during this audit, which was fixed (see section 7).
- Wrote fixes with tests first where the behaviour could be tested offline.

Limits of this audit (so nothing is taken on trust):
- The sandbox has no network and no `node_modules`, so the app could not be built or run. Five suites needed `esbuild` and `jszip`; they were run through a temporary link to preinstalled copies, which is not part of the archive.
- `tsc` runs without the third-party type packages (React, Supabase, TanStack...), so it prints about 2,300 "implicit any / cannot find module" errors that are not real. I filtered those out and read what was left. No genuine type error remains in the files that were changed. UI code (`chat-page-impl.tsx`) was syntax- and type-checked, **not rendered**.
- No GPU model, browser (Playwright) or live engine was available. Nothing here measures answer quality.

## 3. Findings and fixes

Severity: **High** can lose data, leak secrets or defeat the stated requirement; **Medium** is a real defect with limited reach; **Low** is hygiene.

### A. Remembering what was built (your requirement)

| # | Sev | What was wrong (evidence) | Fix | Where |
|---|---|---|---|---|
| A1 | High | The chat model saw only plain text: at most the last 14 messages (client) and 18 (server). An attachment (picture, model, song, film, site) is not text, so Zeros could not list what it had built. Older turns were squeezed to 8 lines of 140 characters. | A conversation **ledger**: every artifact, oldest first, with stable ids (`song-2`), sent with every model call, never dropped by windowing (old items shrink to short lines, then to id ranges, but stay counted). The server accepts it only in the ledger's own format, strips control characters, caps its size and fences it; the system prompt carries the rules for using it. | `src/lib/artifact-ledger.ts`, `artifact-context.ts`, `api/chat.ts`, `ai-client.ts`, `chat-page-impl.tsx` |
| A2 | High | **Code was not remembered at all** as an artifact, and the code in earlier replies was cut to 8,000 characters (client) or 12,000 (server) in history, so "change that function" worked from a truncated copy. | Fenced code blocks are first-class ledger items, with file name hints, a signature line, and **versions**: a rewrite of earlier code is `code-1-v2` (same file name, or most lines surviving). The full code of what a request points at is supplied. Boilerplate lines (`<body>`, `}`) do not count as similarity, so two different sites with an `index.html` stay separate. | same |
| A3 | Medium | "The first song", "the second picture", "the previous model", "the original" were not understood: edit-target selection picked the newest item unless words overlapped. | One resolver for the ledger and for edit targets: ids, "first/2nd/last/previous/original" next to a kind word, "song 2", "all the pictures", words of a title ("the dragon"), a kind alone ("change the song" = newest song), and across kinds ("make a website for the rain song", "put the Neon Rain lyrics on a website"). "The second verse" and "page 2 of the site" are parts of an artifact, not the second song or site. Numbering is the same in both. | `artifact-ledger.ts` (`positionOf`, `resolveReferences`), `artifact-memory.ts` |
| A4 | Medium | "Build it again but in blue", "generate the same site with a dark theme", "make another version of the song" started a NEW artifact, because creation verbs always meant a new subject. | A creation verb that points straight back ("it", "the same", "another version of the song") is an edit. "Build this app for my bakery" stays new. | `artifact-memory.ts` |
| A5 | High | A picture's `src` is a browser-only `blob:` link and was saved into the message row. After a reload it points at nothing. Storage upload was "optional": on failure the picture was lost for good, yet still counted as remembered and editable. | The dead link is not saved. Uploads are retried three times (a retry after a lost reply finds the file already there and counts as success). A picture that did not make it is listed by the ledger as unavailable with its prompt, and the chat shows a note instead of a blank. | `attachment-persist.ts`, `retry.ts`, `chat-assets.ts`, `chat-page-impl.tsx` |
| A6 | Medium | A conversation was loaded in one request. The database returns at most 1,000 rows by default, so in a very long chat the **newest** messages were silently missing after a reload. | Messages are read in pages of 500, ordered by time then id. | `paginate.ts`, `load-conversations.ts` |

### B. Security

| # | Sev | What was wrong (evidence) | Fix |
|---|---|---|---|
| B1 | High | `.gitignore` did not ignore `.env`, while `docker-compose.yml` tells you to create one with the PayPal secret, the Supabase service-role key and the engine keys. | `.env` and `.env.*` ignored (`.env.example` allowed), plus Python caches, worker data, local databases and key files. New `.env.example` lists every setting. |
| B2 | Medium | No root `.dockerignore`: `COPY . .` copied `.env` into the build stage and overwrote the clean `npm ci` result with the host's `node_modules` (wrong-platform binaries). | `.dockerignore` added. |
| B3 | Medium | The server fetched `/robots.txt` of **every** origin found in search results with no address check, following redirects. A hostile page could point it at an internal address or the cloud metadata endpoint (a blind request, but still a request). | `src/lib/web/url-guard.ts`: http(s) only, no credentials, public hosts only (loopback, private, link-local, carrier NAT, multicast, documentation, and the IPv6 forms, including `::ffff:127.0.0.1`, NAT64 and 6to4; numeric spellings like `2130706433` and `0x7f000001` are caught after the URL parser normalises them). Names are resolved and every address checked. Redirects are followed by hand, at most four hops, each checked again. |
| B4 | High | A site's own `robots.txt` was turned into a regular expression per rule. A rule with several `*` makes that regex super-linear: in a quick check of the old construction (3 to 5 wildcards against 150 to 600 character paths) the command did not finish within the 5-minute limit. Any site that appears in search results could stall the server. | A two-pointer matcher (`O(rule x path)`), rules over 300 characters ignored, at most 1,000 rules per group. |
| B5 | Low | `api/chat` read the whole body with no limit, and a JSON body of `null`, a number or a list crashed the handler (TypeError, HTTP 500). | 1.5 MB cap (413, before anything is charged); a body that is not an object is a 400. |
| B6 | Medium | Security headers lived only in `public/_headers`, which Cloudflare Pages and Netlify read. Vercel, Docker and `node .output/server/index.mjs` sent none, and `/api` answers were not marked uncacheable. | `withSecurityHeaders` on every response of the app's own server: nosniff, frame, referrer and permissions policy, HSTS over https, `no-store` for `/api`. Headers a route set itself are never overridden. **A Content-Security-Policy is deliberately not included**: it must be written and tested against the running app. |
| B7 | Medium | The offline cache (whole chats and picture bytes in IndexedDB) stayed in the browser after sign-out. | Cleared on sign-out; never blocks it. |
| B8 | Low | Container ran as root; no health check. | `USER node`, `HEALTHCHECK`. |
| B9 | Medium | Worker HTTP server: no per-connection timeout (one idle connection held a thread for ever; a thread is started per connection) and an unbounded per-address rate-limit table. | 30 s socket timeout per read or write (live uploads and event streams are unaffected); the table is swept of clients whose bucket is full again and capped at 4,096. |
| B10 | Low | The crawler User-Agent told site owners to read `https://zeros.ai/bot`, a domain that is not shown to be VsiStudio's. | Contact URL comes from `ZEROS_BOT_URL`; none is sent if unset. |

Checked and found sound (no change): the PayPal webhook is verified with PayPal's signature endpoint; promo-code comparison is constant-time, normalised and rate-limited per address label; the GitHub OAuth state is HMAC-signed and compared in constant time; tokens at rest are encrypted; billing and usage tables are server-write-only under RLS and the other tables are scoped to the Firebase `sub`; migrations are re-runnable; the worker compares its token in constant time, refuses non-loopback binds without a token, and caps body sizes; generated sites run in sandboxed frames without `allow-same-origin`.

### C. Reliability and honesty

| # | Sev | What was wrong | Fix |
|---|---|---|---|
| C1 | High | Every page was read through one free third-party reader (`r.jina.ai`) with **no fallback**. When it is slow, down or rate-limited, Search and Deep Research get no page text. This is a plausible second cause of the documented "Deep Research sometimes verifies nothing" (the first suspect was engine B's rate limit). It is a hypothesis: the eval was not re-run. | The reader is tried first; if it fails or returns nothing, the page is read directly with the new guard (public addresses, readable content types, 1.5 MB cap, redirects re-checked). Optional `JINA_API_KEY`. HTML to text is one linear pass (a regex per tag is quadratic on a page of unclosed tags). Robots rules and paywall refusal still apply. |
| C2 | Medium | The persona told the model two things about length ("default to LONG, 300 to 700 words" and "short and sharp for quick ones"), so replies to quick questions were padded unpredictably. | One rule: match depth to the question. |
| C3 | Medium | The persona said "You are not made by any other company" and also "never confirm or deny", and called Zeros "an AI model created by VsiStudio". If the engines are third-party models, the first is a false statement a user can be told. | Zeros is "the AI studio and assistant created by VsiStudio"; providers stay confidential; the model must not claim that no other models are involved. **Open product decision:** `redact.server.ts`, when `ZEROS_HIDE_TERMS` is set, rewrites the model's own truthful self-description into "Zeros". That is a design choice of yours with consumer-protection and provider-terms exposure; ask counsel before relying on it. |

### D. Documentation

- README said 116 worker tests and SPEC_STATUS 131: the worker suite is 135 now. `npm test` is 1,256 (was 987). All docs updated.
- `ENVIRONMENT.md` gained the two new settings. The Deep Research limitation now names the second suspect without claiming an improvement.

## 4. The ledger in one picture

```
messages (text + attachments)
        |
        v   buildLedger()                      what exists, oldest first
   image-1 · code-1 · song-1 · model-1 · code-1-v2 · image-2 · song-2 ...
        |
        +--> renderLedgerNote()   inventory, always complete, budgeted (3,000 chars)
        +--> resolveReferences()  "the first song" / "that script" / "the dragon"
                 --> renderReferenced()  full working content of just those items (10,000 chars)
        |
        v   setArtifactContext() -> streamChat() -> POST /api/chat { artifacts }
   server: ledgerSystemBlock()  accepted only in ledger format, capped (14,000; 5,000 for long code/JSON jobs), fenced, rules attached
```

Properties that are tested: the inventory lists every item at any length (80 songs in 1,500 characters; the totals and id ranges survive); a forged closing tag or a non-ledger text is refused; code containing backtick fences cannot break out of its fence; an unavailable picture is listed, flagged and never offered for editing; a ledger failure cannot block sending a message.

Known boundaries: the ledger covers one conversation (as asked), not all your chats. Picture generation (`/api/generate-image`) does not carry it; the chat, search, song, 3D shape-program, website and film calls do (long code or JSON jobs get the smaller cap). An item's edit history is kept for code (versions) but not for pictures, models, songs and films, which are separate entries.

## 5. Still open, ranked

| # | Gap | Why it matters | Suggested next step |
|---|---|---|---|
| O1 | **The worker is not connected to the app.** No file in `src/` references it. The self-hosted, GPU-free-to-GPU pipelines (song, 3D, image, video, ASR) are unreachable from the product. | It is the core of the "self-hostable all-in-one" claim and of the commercial-safe story. | Phase 7: a server route that forwards authenticated, charged jobs to `ZEROS_WORKER_URL` with the bearer token and relays progress; a new attachment kind `asset` (GLB, WAV, MP4, PNG with `storagePath`, job id and prompt) so the ledger, persistence and editing treat worker output like any other artifact; mode routing that prefers the worker when configured and falls back to the browser engines; tests against the worker's own fake. Not done here: it needs UI wiring and models that could not be run in this environment, and an unexercised path would add attack surface for no benefit. |
| O2 | No Content-Security-Policy. | Defence in depth for a product that renders generated HTML. | Write one against the running app, ship it first as `Content-Security-Policy-Report-Only`. |
| O3 | Deep Research quality is unmeasured after C1. | The headline claim of the research mode. | Re-run `npm run eval deep` with live engines and record it in `evals/SCOREBOARD.md`. |
| O4 | Spec deviations: stdlib `http.server` instead of FastAPI, TanStack Start instead of Next.js, TypeScript registry instead of YAML. | Not defects, but the spec and the code disagree. | Decide whether to document them as the design or to migrate. |
| O5 | Firebase web API key is in `src/lib/firebase.ts`. | Normal for Firebase (it identifies the project), but it must be restricted. | In Google Cloud, restrict it by HTTP referrer and to the Identity Toolkit and Token Service APIs. |
| O6 | The service worker's asset cache is never pruned (hashed files from every deploy accumulate); no per-user separation of cached HTML. | Storage growth; low privacy risk if the HTML shell is generic. | Cap the cache at about 200 entries; confirm no user data is server-rendered into the shell. |
| O7 | The model-licence column: only 3 of 30 registry rows were verified against official licence files. | Commercial-safe mode is only as good as that column (the repo already says so). | Verify the remaining rows before selling a self-hosted build. |

## 6. Against Claude, ChatGPT and Kimi: what is honest to say

- **Do not claim to be better.** Reasoning, coding and writing quality come from whichever engines Zeros calls, and the rival products run their own, larger, continuously tuned systems. No comparison was run and none could be.
- **Where Zeros can credibly own a lead**, because it is a structural property of this product rather than of a model:
  1. **One conversation, five kinds of creation, one memory.** Pictures, 3D, songs, films, websites and code are built in one place and remembered as one inventory, with positions, versions and cross-use ("a website for the rain song"). That is now implemented and tested.
  2. **Self-hosting and a commercial-safe mode** with a licence manifest. Real once O1 is done.
  3. **Verified research** with a refusal to work around paywalls and a robots.txt policy.
  4. **Price and plans** you control.
- **Do not repeat a competitor's feature list from memory** in marketing. Their products change monthly; check them on the day you publish.

## 7. Verification record

| Check | Result |
|---|---|
| TypeScript server suites (19) | 1,085 checks pass: zeros-v5 180, account-settings 37, apps-v4 100, apps-everything 97, engines-v6 40, model-delivery 97, artifact-memory 86, length-rules 18, code-run 14, github-oauth 9, deep-research 57, art-direction 69, model-registry 35, searxng 9, **artifact-ledger 81, artifact-route 18, persistence 21, web-safety 102, security-headers 15** (the last five are new; artifact-memory grew from 54) |
| `tests/run-all.mts` | 171 pass |
| Worker (`unittest discover`) | 135 pass (131 before; 4 new hardening tests) |
| Repository checks | names scan, licence manifest, registry drift, commercial check, Python lint: all pass |
| `tsc` over `src/` (types of third-party packages missing) | no genuine error in changed files. It caught one real bug in new code (`.map(settle)` passed the array index into an optional flag, so a code family would have answered with its first version in "all the scripts"); fixed and covered by a regression test |
| Not run | app build, browser tests, GPU models, live engines, evals |

Reproduce: `npm ci && npm test`, `make worker-test`.

## 8. Before you deploy v4

1. Set `ZEROS_BOT_URL` to a page about your crawler; optionally `JINA_API_KEY`.
2. Restrict the Firebase web key (O5). Decide on `ZEROS_HIDE_TERMS` with counsel (C3).
3. Deploy to a staging URL first: the baseline headers apply to every response, and the chat page changed (ledger, image note).
4. Rebuild images with the new `.dockerignore`; the container now runs as `node`, so mounted volumes must be writable by uid 1000.
