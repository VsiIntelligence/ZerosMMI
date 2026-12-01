# Engines and models

Zeros never hard-codes providers or model names: every address, key header and model list comes from the environment variables already set in Vercel (see `ENVIRONMENT.md`). This upgrade added **no new keys or providers**.

| Engine | Variables | Used for | Order |
|---|---|---|---|
| A | ZEROS_A_URL, ZEROS_A_KEYS, ZEROS_A_KEY_HEADER, ZEROS_A_MODELS, ZEROS_A_FAST_MODELS, ZEROS_A_IMAGE_MODELS, ZEROS_A_VOICE_* | chat, planning, Deep Research claim extraction and verification, image critic (vision), pictures, voice | best list for "best" calls, fast list otherwise; models the engine reports as missing are skipped for 5 min |
| B | ZEROS_B_URL, ZEROS_B_KEYS, ZEROS_B_MODELS, ZEROS_B_FAST_MODELS | fallback for every text call, transcription | after A |
| C | ZEROS_C_URL, ZEROS_C_KEYS, ZEROS_C_KEY_HEADER, ZEROS_C_PROFILE | slower agent used first by Medium and Complex requests | before A for those levels |
| I | ZEROS_I_URL, ZEROS_I_KEY, ZEROS_I_MODEL(S), ZEROS_I_QUERY | pictures | first picture engine; A's image models are tried when I fails |

Multiple keys per engine (comma-separated) are tried in turn when one fails. Models whose names suggest non-text use (embedding, TTS, image, live, deep-research, translate…) are kept out of text calls.

3D, video and music run in-app: procedural 3D forge (GLB/OBJ/PLY/STL, mesh checks), the cinema engine, and zeros-music. They are not open-weight GPU models — those cannot run inside Vercel functions; see `SPEC_STATUS.md`.
