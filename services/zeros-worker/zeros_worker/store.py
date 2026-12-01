"""SQLite store for jobs, progress events and assets (spec part 3: every asset records prompt, plan, seeds, model versions and critic scores)."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import threading
import time
import uuid

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, params TEXT NOT NULL, state TEXT NOT NULL, priority INTEGER NOT NULL DEFAULT 0,
  seed INTEGER, cache_key TEXT, created REAL NOT NULL, started REAL, finished REAL, error TEXT,
  checkpoint TEXT NOT NULL DEFAULT '{}', result TEXT, cache_hit INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS jobs_state ON jobs(state);
CREATE INDEX IF NOT EXISTS jobs_cache ON jobs(cache_key);
CREATE TABLE IF NOT EXISTS events (
  job_id TEXT NOT NULL, seq INTEGER NOT NULL, ts REAL NOT NULL, stage TEXT NOT NULL, pct REAL NOT NULL, message TEXT NOT NULL, data TEXT,
  PRIMARY KEY (job_id, seq));
CREATE TABLE IF NOT EXISTS assets (
  id TEXT PRIMARY KEY, job_id TEXT, kind TEXT NOT NULL, path TEXT NOT NULL, mime TEXT, sha256 TEXT NOT NULL, bytes INTEGER NOT NULL,
  meta TEXT NOT NULL DEFAULT '{}', created REAL NOT NULL);
CREATE INDEX IF NOT EXISTS assets_job ON assets(job_id);
"""

JOB_JSON = ("params", "checkpoint", "result")


def _row(cur, row) -> dict:
    d = {c[0]: v for c, v in zip(cur.description, row)}
    for k in JOB_JSON:
        if k in d and d[k] is not None:
            d[k] = json.loads(d[k])
    if "meta" in d:
        d["meta"] = json.loads(d["meta"])
    if "data" in d and d["data"] is not None:
        d["data"] = json.loads(d["data"])
    return d


def cache_key(kind: str, params: dict, seed: int | None, models: dict, code_version: str) -> str:
    blob = json.dumps({"kind": kind, "params": params, "seed": seed, "models": models, "v": code_version}, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode()).hexdigest()


class Store:
    def __init__(self, path: str = ":memory:", asset_dir: str | None = None):
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = _row
        self._lock = threading.RLock()
        with self._lock:
            self._db.executescript(SCHEMA)
        self.asset_dir = asset_dir or os.path.join(os.path.dirname(path) if path != ":memory:" else os.getcwd(), "assets")

    # ------------------------------------------------------------------ jobs
    def add_job(self, kind: str, params: dict, priority: int = 0, seed: int | None = None, key: str | None = None, created: float | None = None) -> str:
        jid = uuid.uuid4().hex[:16]
        with self._lock:
            self._db.execute("INSERT INTO jobs (id, kind, params, state, priority, seed, cache_key, created) VALUES (?,?,?,?,?,?,?,?)",
                             (jid, kind, json.dumps(params, default=str), "queued", priority, seed, key, time.time() if created is None else created))
            self._db.commit()
        return jid

    def get_job(self, jid: str) -> dict | None:
        with self._lock:
            return self._db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()

    def update_job(self, jid: str, **fields) -> None:
        if not fields:
            return
        for k in JOB_JSON:
            if k in fields and fields[k] is not None and not isinstance(fields[k], str):
                fields[k] = json.dumps(fields[k], default=str)
        sets = ", ".join(f"{k}=?" for k in fields)
        with self._lock:
            self._db.execute(f"UPDATE jobs SET {sets} WHERE id=?", (*fields.values(), jid))
            self._db.commit()

    def list_jobs(self, state: str | None = None, limit: int = 50) -> list[dict]:
        with self._lock:
            if state:
                return self._db.execute("SELECT * FROM jobs WHERE state=? ORDER BY created DESC LIMIT ?", (state, limit)).fetchall()
            return self._db.execute("SELECT * FROM jobs ORDER BY created DESC LIMIT ?", (limit,)).fetchall()

    def recent_durations(self, kind: str, n: int = 20) -> list[float]:
        """Run times in seconds of the last finished, non-cached jobs of a kind: the basis of the queue's time estimates."""
        with self._lock:
            rows = self._db.execute("SELECT finished - started AS d FROM jobs WHERE kind=? AND state='done' AND cache_hit=0 AND started IS NOT NULL AND finished IS NOT NULL ORDER BY finished DESC LIMIT ?", (kind, n)).fetchall()
        return [float(r["d"]) for r in rows if r["d"] is not None]

    def find_cached(self, key: str) -> dict | None:
        with self._lock:
            return self._db.execute("SELECT * FROM jobs WHERE cache_key=? AND state='done' AND cache_hit=0 ORDER BY finished DESC LIMIT 1", (key,)).fetchone()

    # ------------------------------------------------------------------ events
    def add_event(self, jid: str, stage: str, pct: float, message: str = "", data: dict | None = None) -> int:
        with self._lock:
            row = self._db.execute("SELECT COALESCE(MAX(seq),0)+1 AS n FROM events WHERE job_id=?", (jid,)).fetchone()
            seq = row["n"]
            self._db.execute("INSERT INTO events (job_id, seq, ts, stage, pct, message, data) VALUES (?,?,?,?,?,?,?)",
                             (jid, seq, time.time(), stage, round(float(pct), 1), message, json.dumps(data, default=str) if data is not None else None))
            self._db.commit()
        return seq

    def events(self, jid: str, after: int = 0) -> list[dict]:
        with self._lock:
            return self._db.execute("SELECT * FROM events WHERE job_id=? AND seq>? ORDER BY seq", (jid, after)).fetchall()

    # ------------------------------------------------------------------ assets
    def put_asset(self, src_path: str, kind: str, job_id: str | None = None, mime: str | None = None, meta: dict | None = None, move: bool = False) -> dict:
        """Copy (or move) a file into the asset store and record its provenance: prompt, plan, seeds, model versions, critic scores."""
        aid = uuid.uuid4().hex[:16]
        folder = os.path.join(self.asset_dir, aid)
        os.makedirs(folder, exist_ok=True)
        dst = os.path.join(folder, os.path.basename(src_path))
        (shutil.move if move else shutil.copy2)(src_path, dst)
        h = hashlib.sha256()
        with open(dst, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        rec = {"id": aid, "job_id": job_id, "kind": kind, "path": dst, "mime": mime, "sha256": h.hexdigest(), "bytes": os.path.getsize(dst), "meta": meta or {}, "created": time.time()}
        with self._lock:
            self._db.execute("INSERT INTO assets (id, job_id, kind, path, mime, sha256, bytes, meta, created) VALUES (?,?,?,?,?,?,?,?,?)",
                             (aid, job_id, kind, dst, mime, rec["sha256"], rec["bytes"], json.dumps(rec["meta"], default=str), rec["created"]))
            self._db.commit()
        return rec

    def get_asset(self, aid: str) -> dict | None:
        with self._lock:
            return self._db.execute("SELECT * FROM assets WHERE id=?", (aid,)).fetchone()

    def assets_for(self, jid: str) -> list[dict]:
        with self._lock:
            return self._db.execute("SELECT * FROM assets WHERE job_id=? ORDER BY created", (jid,)).fetchall()

    def close(self) -> None:
        with self._lock:
            self._db.close()
