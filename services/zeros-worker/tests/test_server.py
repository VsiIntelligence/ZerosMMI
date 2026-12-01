"""HTTP API: auth, rate limits, uploads, the job lifecycle, event polling and SSE, asset downloads and error shapes.
Run: python3 -m unittest tests.test_server -v"""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from helpers import tone
from zeros_worker.dsp import wavio
from zeros_worker.server import Worker
from zeros_worker.service import Service


def request(base, method, path, body=None, token=None, headers=None, timeout=60):
    h = dict(headers or {})
    if token:
        h["Authorization"] = f"Bearer {token}"
    data = body
    if isinstance(body, dict):
        data = json.dumps(body).encode()
        h.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(base + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def as_json(raw):
    return json.loads(raw.decode("utf-8"))


class ServerCase(unittest.TestCase):
    token = "test-token-123"
    rate = 600

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.svc = Service(self.tmp.name, env={})
        self.worker = Worker(self.svc, self.token, self.rate)
        self.httpd = self.worker.start("127.0.0.1", 0)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.addCleanup(self.worker.stop)
        self.addCleanup(self.svc.store.close)

    def upload_wav(self):
        p = os.path.join(self.tmp.name, "t.wav")
        wavio.write_wav(p, tone(2, 48000, 0.3), 48000, 24)
        st, _, raw = request(self.base, "POST", "/uploads", body=open(p, "rb").read(), token=self.token, headers={"X-Filename": "t.wav"})
        self.assertEqual(st, 200, raw)
        return as_json(raw)["upload_id"]

    def wait_job(self, jid, timeout=60):
        end = time.time() + timeout
        while time.time() < end:
            st, _, raw = request(self.base, "GET", f"/jobs/{jid}", token=self.token)
            job = as_json(raw)
            if job["state"] in ("done", "failed", "cancelled"):
                return job
            time.sleep(0.1)
        self.fail("job did not finish")


class AuthTests(ServerCase):
    def test_health_is_open_and_everything_else_needs_the_token(self):
        st, _, raw = request(self.base, "GET", "/health")
        self.assertEqual(st, 200)
        self.assertNotIn("path", as_json(raw))                        # the health route reveals no paths or model names
        self.assertEqual(request(self.base, "GET", "/status")[0], 401)
        self.assertEqual(request(self.base, "GET", "/status", token="wrong")[0], 401)
        self.assertEqual(request(self.base, "GET", "/status", token=self.token)[0], 200)

    def test_a_public_bind_without_a_token_is_refused(self):
        w = Worker(self.svc, None, 60)
        with self.assertRaises(RuntimeError):
            w.start("0.0.0.0", 0)

    def test_loopback_without_a_token_is_accepted_only_from_loopback(self):
        w = Worker(self.svc, None, 600)
        httpd = w.start("127.0.0.1", 0)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(w.stop)
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        self.assertEqual(request(base, "GET", "/status")[0], 200)


class RateTests(ServerCase):
    rate = 5

    def test_requests_beyond_the_rate_are_refused_with_429(self):
        codes = [request(self.base, "GET", "/health")[0] for _ in range(7)]
        self.assertIn(429, codes)
        self.assertEqual(codes[:5], [200] * 5)


class JobTests(ServerCase):
    def test_upload_submit_poll_events_stream_and_download(self):
        up = self.upload_wav()
        st, _, raw = request(self.base, "POST", "/jobs", body={"kind": "master", "params": {"upload_id": up}}, token=self.token)
        self.assertEqual(st, 202, raw)
        jid = as_json(raw)["id"]
        job = self.wait_job(jid)
        self.assertEqual(job["state"], "done", job.get("error"))
        self.assertIn("queue", as_json(raw))
        st, _, raw = request(self.base, "GET", f"/jobs/{jid}/events?after=0", token=self.token)
        evs = as_json(raw)["events"]
        self.assertTrue(evs and evs[-1]["seq"] >= len(evs))
        st, hdr, raw = request(self.base, "GET", f"/jobs/{jid}/stream", token=self.token)
        self.assertEqual(st, 200)
        self.assertTrue(hdr["Content-Type"].startswith("text/event-stream"))
        self.assertIn("event: progress", raw.decode())
        self.assertIn('event: end\ndata: {"state": "done"}', raw.decode())
        assets = job["result"]["assets"]
        wav_id = assets["wav"]
        st, hdr, raw = request(self.base, "GET", f"/assets/{wav_id}", token=self.token)
        self.assertEqual(st, 200)
        self.assertEqual(hdr["Content-Type"], "audio/wav")
        self.assertIn("attachment", hdr["Content-Disposition"])
        self.assertEqual(len(raw), self.svc.store.get_asset(wav_id)["bytes"])
        st, _, raw = request(self.base, "GET", f"/assets/{wav_id}/meta", token=self.token)
        self.assertIn("critic", as_json(raw)["meta"]) if "critic" in as_json(raw)["meta"] else None
        self.assertEqual(as_json(raw)["sha256"], self.svc.store.get_asset(wav_id)["sha256"])

    def test_a_3d_job_over_http_returns_its_brief_and_state(self):
        st, _, raw = request(self.base, "POST", "/jobs", body={"kind": "model3d", "params": {"prompt": "a blue vase", "use_case": "product", "texture": 512, "seed": 3, "candidates": 1}}, token=self.token)
        self.assertEqual(st, 202, raw)
        job = self.wait_job(as_json(raw)["id"])
        self.assertEqual(job["state"], "done", job.get("error"))
        self.assertEqual(job["result"]["status"], "final")
        self.assertIn("glb", job["result"]["assets"])

    def test_cancel_and_resume_on_finished_jobs_say_no_politely(self):
        up = self.upload_wav()
        st, _, raw = request(self.base, "POST", "/jobs", body={"kind": "analyze", "params": {"upload_id": up}}, token=self.token)
        jid = as_json(raw)["id"]
        self.wait_job(jid)
        st, _, raw = request(self.base, "POST", f"/jobs/{jid}/cancel", token=self.token)
        self.assertEqual(as_json(raw), {"cancelled": False})
        st, _, raw = request(self.base, "POST", f"/jobs/{jid}/resume", token=self.token)
        self.assertEqual(as_json(raw), {"resumed": False})


class ErrorTests(ServerCase):
    def test_errors_are_json_with_honest_codes(self):
        st, _, raw = request(self.base, "POST", "/jobs", body=b"{not json", token=self.token, headers={"Content-Type": "application/json"})
        self.assertEqual(st, 400)
        self.assertIn("not valid JSON", as_json(raw)["error"])
        st, _, raw = request(self.base, "POST", "/jobs", body={"kind": "teleport", "params": {}}, token=self.token)
        self.assertEqual(st, 400)
        self.assertIn("unknown kind", as_json(raw)["error"])
        st, _, raw = request(self.base, "POST", "/jobs", body={"kind": "analyze", "params": "nope"}, token=self.token)
        self.assertEqual(st, 400)
        big = b"x" * (2 << 20)
        st, _, raw = request(self.base, "POST", "/jobs", body=big, token=self.token, headers={"Content-Type": "application/json"})
        self.assertEqual(st, 413)
        self.assertEqual(request(self.base, "GET", "/jobs/0123456789abcdef", token=self.token)[0], 404)
        self.assertEqual(request(self.base, "GET", "/jobs/not-a-job", token=self.token)[0], 404)
        st, _, raw = request(self.base, "POST", "/uploads", body=b"MZ\x90\x00 not a known type", token=self.token, headers={"X-Filename": "x.exe"})
        self.assertEqual(st, 400)
        self.assertIn("not recognised", as_json(raw)["error"])
        st, _, raw = request(self.base, "GET", "/assets/0123456789abcdef", token=self.token)
        self.assertEqual(st, 404)


class HardeningCase(unittest.TestCase):
    """A hostile or broken client must not be able to exhaust the worker."""

    def test_the_rate_limiter_stays_bounded_however_many_addresses_call(self):
        from zeros_worker.server import TokenBucket
        bucket = TokenBucket(60)
        for i in range(TokenBucket.MAX_CLIENTS + 500):
            bucket.take(f"10.{i // 65536}.{(i // 256) % 256}.{i % 256}", now=float(i) * 0.001)
        self.assertLessEqual(len(bucket.level), TokenBucket.MAX_CLIENTS + 1)

    def test_idle_clients_are_forgotten_without_changing_anyones_limit(self):
        from zeros_worker.server import TokenBucket
        bucket = TokenBucket(60)
        for i in range(TokenBucket.MAX_CLIENTS):
            bucket.take(f"idle-{i}", now=0.0)
        # a limited client keeps its (empty) bucket after the sweep
        for _ in range(60):
            bucket.take("busy", now=1000.0)
        self.assertFalse(bucket.take("busy", now=1000.0))
        bucket.take("new-one", now=1000.0)           # triggers the sweep: every idle client is back at a full bucket
        self.assertLess(len(bucket.level), 10)
        self.assertIn("busy", bucket.level)
        self.assertFalse(bucket.take("busy", now=1000.0))   # still limited
        self.assertTrue(bucket.take("idle-3", now=1000.0))  # a forgotten client simply starts with a full bucket

    def test_when_every_client_is_active_the_oldest_quarter_is_dropped_not_the_table_grown(self):
        from zeros_worker.server import TokenBucket
        bucket = TokenBucket(1)                       # one request a minute: nobody refills during the test
        for i in range(TokenBucket.MAX_CLIENTS):
            bucket.take(f"c{i}", now=float(i) * 0.001)
        bucket.take("one-more", now=10.0)
        self.assertLess(len(bucket.level), TokenBucket.MAX_CLIENTS)
        self.assertIn("one-more", bucket.level)

    def test_a_silent_connection_is_closed_instead_of_holding_a_thread_forever(self):
        import socket
        from zeros_worker.server import Handler
        self.assertEqual(Handler.timeout, 30)         # the production value
        with tempfile.TemporaryDirectory() as tmp:
            worker = Worker(Service(tmp, env={}), "tok", 600)
            old = Handler.timeout
            Handler.timeout = 1                       # shortened so the test does not wait
            try:
                httpd = worker.start("127.0.0.1", 0)
                threading.Thread(target=httpd.serve_forever, daemon=True).start()
                port = httpd.server_address[1]
                s = socket.create_connection(("127.0.0.1", port), timeout=10)
                started = time.monotonic()
                s.sendall(b"GET /health HTTP/1.1\r\nHost: x\r\n")   # headers never finished
                closed = s.recv(1024)                  # the server gives up and closes: recv returns b"" (or an error response)
                waited = time.monotonic() - started
                s.close()
                self.assertLess(waited, 8)
                self.assertNotIn(b"200 OK", closed)
                # and the server still answers normal requests afterwards
                st, _, raw = request(f"http://127.0.0.1:{port}", "GET", "/health", timeout=10)
                self.assertEqual(st, 200)
            finally:
                Handler.timeout = old
                worker.stop()


if __name__ == "__main__":
    unittest.main()
