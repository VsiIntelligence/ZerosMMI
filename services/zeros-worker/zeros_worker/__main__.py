"""python -m zeros_worker: starts the HTTP API.

Environment: ZEROS_WORKER_HOST (default 127.0.0.1), ZEROS_WORKER_PORT (8790), ZEROS_WORKER_DATA (./worker-data), ZEROS_WORKER_TOKEN (required unless the
host is loopback), ZEROS_WORKER_RATE_PER_MIN (120). Every other ZEROS_* setting is documented in docs/WORKER.md.
"""
import os

from .server import serve_forever
from .service import Service


def main() -> None:
    env = dict(os.environ)
    service = Service(env.get("ZEROS_WORKER_DATA", "./worker-data"), env=env)
    serve_forever(service, env.get("ZEROS_WORKER_HOST", "127.0.0.1"), int(env.get("ZEROS_WORKER_PORT", "8790")), env.get("ZEROS_WORKER_TOKEN") or None,
                  int(env.get("ZEROS_WORKER_RATE_PER_MIN", "120")))


if __name__ == "__main__":
    main()
