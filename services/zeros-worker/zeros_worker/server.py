"""The worker's HTTP API. Standard library only (ThreadingHTTPServer): the spec names FastAPI, which could not be installed in the environment this was
built in. Routes, auth, rate limits and error shapes are the same whichever framework serves them.

Security: a bearer token (ZEROS_WORKER_TOKEN) is required for every route except /health, and a non-loopback bind refuses to start without one. Every request,
including /health, is rate limited per client address (ZEROS_WORKER_RATE_PER_MIN). Request bodies are size limited. Errors are JSON; tracebacks stay in the
job's event log, never in a response. Mutations run on the asyncio loop thread; reads go straight to the thread-safe store.
"""
from __future__ import annotations

import asyncio
import hmac
import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .pipelines.base import BadParams
from .scheduler import TERMINAL
from .service import MAX_UPLOAD, Service

MAX_JSON = 1 << 20
LOOPBACK = ("127.0.0.1", "::1", "localhost")


class TokenBucket:
    def __init__(self, per_min: int):
        self.cap = float(per_min)
        self.rate = per_min / 60.0
        self.level: dict[str, tuple[float, float]] = {}
        self.lock = threading.Lock()

    MAX_CLIENTS = 4096

    def take(self, who: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        with self.lock:
            if len(self.level) >= self.MAX_CLIENTS:
                self._forget_idle(now)
            tokens, last = self.level.get(who, (self.cap, now))
            tokens = min(self.cap, tokens + (now - last) * self.rate)
            if tokens < 1.0:
                self.level[who] = (tokens, now)
                return False
            self.level[who] = (tokens - 1.0, now)
            return True

    def _forget_idle(self, now: float) -> None:
        """Drops every client whose bucket would be full again: forgetting it changes nothing for them, and the table stays bounded.
        If every client is active, the oldest quarter is dropped (they are the least likely to still be limited)."""
        full = [w for w, (tokens, last) in self.level.items() if tokens + (now - last) * self.rate >= self.cap]
        for w in full:
            del self.level[w]
        if len(self.level) >= self.MAX_CLIENTS:
            for w, _ in sorted(self.level.items(), key=lambda kv: kv[1][1])[: self.MAX_CLIENTS // 4]:
                del self.level[w]


class Worker:
    """Owns the service, the asyncio loop that runs the scheduler, and the HTTP server."""

    def __init__(self, service: Service, token: str | None = None, rate_per_min: int = 120):
        self.service = service
        self.token = token
        self.bucket = TokenBucket(rate_per_min)
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, name="zeros-loop", daemon=True)
        self.httpd: ThreadingHTTPServer | None = None

    def start(self, host: str = "127.0.0.1", port: int = 8790) -> ThreadingHTTPServer:
        if host not in LOOPBACK and not self.token:
            raise RuntimeError("refusing to listen on a non-loopback address without ZEROS_WORKER_TOKEN")
        self.thread.start()
        handler = type("Bound", (Handler,), {"worker": self})
        self.httpd = ThreadingHTTPServer((host, port), handler)
        self.httpd.daemon_threads = True
        return self.httpd

    def call(self, fn, *args, **kwargs):
        async def _run():
            return fn(*args, **kwargs)
        return asyncio.run_coroutine_threadsafe(_run(), self.loop).result(timeout=20)

    def stop(self) -> None:
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
        self.loop.call_soon_threadsafe(self.loop.stop)


class Handler(BaseHTTPRequestHandler):
    worker: Worker = None
    server_version = "ZerosWorker/1"
    sys_version = ""
    # Without a timeout a client that connects and sends nothing (or a byte a minute) held its thread for ever; ThreadingHTTPServer starts a
    # thread per connection, so a handful of idle sockets could exhaust the process. The timeout applies to each read and write, so a
    # slow but live upload or an event stream that keeps sending is not affected.
    timeout = 30

    def log_message(self, fmt, *args):  # quiet: the job event log is the record
        return

    # ----------------------------------------------------------------- helpers
    def _send(self, code: int, body: bytes, ctype: str = "application/json; charset=utf-8", extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj) -> None:
        self._send(code, json.dumps(obj, default=str).encode("utf-8"))

    def _error(self, code: int, msg: str) -> None:
        self._json(code, {"error": msg})

    def _authorised(self) -> bool:
        if self.worker.token:
            auth = self.headers.get("Authorization", "")
            got = auth[7:] if auth.startswith("Bearer ") else ""
            return hmac.compare_digest(got.encode(), self.worker.token.encode())
        return self.client_address[0] in LOOPBACK

    def _body(self, limit: int) -> bytes:
        n = self.headers.get("Content-Length")
        if n is None:
            raise BadParams("Content-Length is required")
        try:
            size = int(n)
        except ValueError:
            raise BadParams("Content-Length must be a number") from None
        if size > limit:
            # drain what the client is sending (up to a cap) before answering, so the client reads the 413 instead of a reset socket
            left = min(size, 64 << 20)
            while left > 0:
                chunk = self.rfile.read(min(1 << 16, left))
                if not chunk:
                    break
                left -= len(chunk)
            raise OverflowError(f"the body is larger than {limit} bytes")
        return self.rfile.read(size) if size else b""

    def _json_body(self) -> dict:
        raw = self._body(MAX_JSON)
        try:
            obj = json.loads(raw.decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise BadParams("the body is not valid JSON") from None
        if not isinstance(obj, dict):
            raise BadParams("the body must be a JSON object")
        return obj

    def _job_view(self, jid: str) -> dict | None:
        sc = self.worker.service.scheduler
        job = sc.store.get_job(jid)
        if job is None:
            return None
        view = {k: job[k] for k in ("id", "kind", "state", "priority", "seed", "created", "started", "finished", "error", "cache_hit") if k in job}
        view["params"] = job["params"]
        view["result"] = job["result"]
        view["events"] = len(sc.store.events(jid, 0))
        view["queue"] = sc.queue_info(jid)
        return view

    # ----------------------------------------------------------------- routing
    def _dispatch(self, method: str) -> None:
        if not self.worker.bucket.take(self.client_address[0]):
            self._error(429, "too many requests: slow down and retry after a few seconds")
            return
        url = urlparse(self.path)
        path, q = url.path.rstrip("/") or "/", parse_qs(url.query)
        try:
            if method == "GET" and path == "/health":
                st = self.worker.service.status()
                self._json(200, {"ok": True, "version": st["version"], "commercial_safe": st["commercial_safe"], "tier": st["hardware"]["tier"]})
                return
            if not self._authorised():
                self._error(401, "not authorised: send Authorization: Bearer <token>")
                return
            if method == "GET" and path == "/status":
                self._json(200, self.worker.service.status())
            elif method == "POST" and path == "/uploads":
                body = self._body(MAX_UPLOAD)
                name = self.headers.get("X-Filename", "upload.bin")
                self._json(200, self.worker.service.save_upload(body, name))
            elif method == "POST" and path == "/jobs":
                b = self._json_body()
                kind = b.get("kind")
                if kind not in self.worker.service.scheduler.runners:
                    raise BadParams("unknown kind; known: " + ", ".join(sorted(self.worker.service.scheduler.runners)))
                params = b.get("params", {})
                if not isinstance(params, dict):
                    raise BadParams("params must be an object")
                job = self.worker.call(self.worker.service.scheduler.submit, kind, params, int(b.get("priority", 0)) if str(b.get("priority", 0)).lstrip("-").isdigit() else 0, None, bool(b.get("use_cache", True)))
                self._json(202, self._job_view(job["id"]))
            elif method == "GET" and path == "/jobs":
                state = (q.get("state") or [None])[0]
                limit = min(200, max(1, int((q.get("limit") or ["50"])[0])))
                rows = self.worker.service.scheduler.store.list_jobs(state, limit)
                self._json(200, {"jobs": [{k: r[k] for k in ("id", "kind", "state", "created", "finished", "cache_hit")} for r in rows]})
            elif (m := re.fullmatch(r"/jobs/([0-9a-f]{16})(/events|/stream|/cancel|/resume)?", path)):
                jid, action = m.group(1), m.group(2)
                if action is None and method == "GET":
                    view = self._job_view(jid)
                    self._json(200, view) if view else self._error(404, "no such job")
                elif action == "/events" and method == "GET":
                    if not self.worker.service.scheduler.store.get_job(jid):
                        return self._error(404, "no such job")
                    after = int((q.get("after") or ["0"])[0])
                    evs = self.worker.service.scheduler.store.events(jid, after)
                    self._json(200, {"events": [{"seq": e["seq"], "ts": e["ts"], "stage": e["stage"], "pct": e["pct"], "message": e["message"], "data": e["data"]} for e in evs]})
                elif action == "/stream" and method == "GET":
                    self._stream(jid, int((q.get("after") or ["0"])[0]))
                elif action == "/cancel" and method == "POST":
                    self._json(200, {"cancelled": self.worker.call(self.worker.service.scheduler.cancel, jid)})
                elif action == "/resume" and method == "POST":
                    self._json(200, {"resumed": self.worker.call(self.worker.service.scheduler.resume, jid)})
                else:
                    self._error(405, "method not allowed")
            elif (m := re.fullmatch(r"/assets/([0-9a-f]{16})(/meta)?", path)) and method == "GET":
                a = self.worker.service.scheduler.store.get_asset(m.group(1))
                if a is None or not os.path.isfile(a["path"]):
                    self._error(404, "no such asset")
                elif m.group(2):
                    self._json(200, {k: a[k] for k in ("id", "job_id", "kind", "mime", "sha256", "bytes", "created")} | {"meta": a["meta"]})
                else:
                    self._file(a)
            else:
                self._error(404, "no such route")
        except OverflowError as e:
            self._error(413, str(e))
        except (BadParams, ValueError) as e:
            self._error(400, str(e))
        except Exception:  # noqa: BLE001  never leak internals to a client
            self._error(500, "the worker hit an internal error; the job log has the detail when there is a job")

    def _file(self, a: dict) -> None:
        size = os.path.getsize(a["path"])
        self.send_response(200)
        self.send_header("Content-Type", a["mime"] or "application/octet-stream")
        self.send_header("Content-Length", str(size))
        self.send_header("Content-Disposition", f'attachment; filename="{os.path.basename(a["path"])}"')
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        with open(a["path"], "rb") as f:
            while True:
                chunk = f.read(1 << 20)
                if not chunk:
                    break
                self.wfile.write(chunk)

    def _stream(self, jid: str, after: int) -> None:
        store = self.worker.service.scheduler.store
        if store.get_job(jid) is None:
            return self._error(404, "no such job")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        deadline = time.monotonic() + 900
        try:
            while time.monotonic() < deadline:
                for e in store.events(jid, after):
                    after = e["seq"]
                    payload = json.dumps({"seq": e["seq"], "stage": e["stage"], "pct": e["pct"], "message": e["message"]}, default=str)
                    self.wfile.write(f"id: {e['seq']}\nevent: progress\ndata: {payload}\n\n".encode("utf-8"))
                job = store.get_job(jid)
                self.wfile.flush()
                if job is None or job["state"] in TERMINAL:
                    self.wfile.write(f"event: end\ndata: {json.dumps({'state': job['state'] if job else 'missing'})}\n\n".encode("utf-8"))
                    self.wfile.flush()
                    return
                time.sleep(0.25)
        except (BrokenPipeError, ConnectionResetError):
            return

    def do_GET(self):  # noqa: N802
        self._dispatch("GET")

    def do_POST(self):  # noqa: N802
        self._dispatch("POST")


def serve_forever(service: Service, host: str, port: int, token: str | None, rate_per_min: int) -> None:
    w = Worker(service, token, rate_per_min)
    httpd = w.start(host, port)
    print(f"zeros worker listening on http://{host}:{httpd.server_address[1]} (auth {'token' if token else 'loopback only'}, {rate_per_min} req/min)", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        w.stop()
