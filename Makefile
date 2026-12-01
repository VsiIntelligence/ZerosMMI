.PHONY: setup dev test typecheck build build-node eval licenses docker models commercial browser-art
setup:
	npm ci
dev:
	npm run dev
test:
	npm test
typecheck:
	npx tsc --noEmit
build:
	VERCEL=1 npm run build
build-node:
	NITRO_PRESET=node-server npm run build
eval:
	npx tsx evals/run.mts
licenses:
	node scripts/licenses.mjs --check
docker:
	docker compose up --build

# Regenerate models/registry.json and docs/MODEL_REGISTRY.md from src/lib/models/registry.data.ts
models:
	npm run models

# What would Commercial-safe mode keep and remove for the current environment?
commercial:
	npm run commercial

# Rendered-page checks for the 13 art directions (needs Chromium for Playwright)
browser-art:
	npm run test:browser:art

# ---- worker (services/zeros-worker): see services/zeros-worker/README.md
worker-test:
	cd services/zeros-worker && python3 -m unittest discover -s tests -t .

worker-run:
	cd services/zeros-worker && python3 -m zeros_worker

eval-worker:
	python3 evals/worker/run_evals.py

lint-py:
	python3 scripts/lint_py.py
