"""The job queue and GPU scheduler (spec part 3).

 - VRAM-aware load and unload: a model is resident while a job uses it; idle models are evicted least-recently-used when something else needs the room.
 - One heavy model resident at a time (a model of `heavy_gb` or more is exclusive); small models can share the GPU when the budget allows.
 - Priorities with aging, so a low-priority job is not starved forever.
 - Cancel and resume: runners checkpoint after each step (`ctx.step`), so a cancelled or failed job resumes where it stopped.
 - Streamed progress: every event is stored and replayable (`stream(job_id, after=n)`), then live.
 - Result caching: an identical job (same kind, parameters, seed, model versions and code version) returns the earlier result at once.
"""
from __future__ import annotations

import asyncio
import os
import tempfile
import time
import traceback
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Optional

from . import CODE_VERSION
from .hardware import Hardware
from .store import Store, cache_key

STAGES = ("Understanding", "Planning", "Generating", "Checking", "Polishing")
TERMINAL = ("done", "failed", "cancelled")


class Cancelled(Exception):
    pass


@dataclass(frozen=True)
class ModelNeed:
    id: str
    vram_gb: float


@dataclass
class RunnerSpec:
    fn: Callable[["JobContext", dict], Awaitable[dict]]
    needs: Callable[[dict], list[ModelNeed]] = lambda params: []
    versions: Callable[[dict], dict] = lambda params: {}     # model versions that belong in the cache key


class NullLoader:
    """Loads nothing and counts: the default, and what the tests use. Real backends plug in a loader that moves weights to and from VRAM."""
    def __init__(self) -> None:
        self.loaded: list[str] = []
        self.unloaded: list[str] = []

    async def load(self, model_id: str) -> object:
        self.loaded.append(model_id)
        return {"model": model_id}

    async def unload(self, model_id: str, handle: object) -> None:
        self.unloaded.append(model_id)


@dataclass
class Resident:
    id: str
    vram: float
    heavy: bool
    refs: int = 0
    last_used: float = 0.0
    handle: object = None
    ready: asyncio.Event = field(default_factory=asyncio.Event)


class JobContext:
    def __init__(self, sched: "Scheduler", job: dict, workdir: str):
        self.sched, self.job, self.id, self.params, self.seed = sched, job, job["id"], job["params"], job["seed"]
        self.workdir = workdir
        self.store: Store = sched.store
        self.hardware: Hardware = sched.hardware
        self.checkpoint: dict = job.get("checkpoint") or {}
        self.checkpoint.setdefault("done", [])
        self.checkpoint.setdefault("results", {})
        self.cancel_event = asyncio.Event()
        self.extras: dict[str, Any] = sched.extras          # llm client, registry, ... (injected by the service)

    def emit(self, stage: str, pct: float, message: str = "", data: dict | None = None) -> None:
        self.sched._emit(self.id, stage, pct, message, data)

    def check(self) -> None:
        if self.cancel_event.is_set():
            raise Cancelled()

    async def step(self, name: str, fn: Callable[..., Any], *args, blocking: bool = False, **kw) -> Any:
        """Run one resumable step. A step that finished in an earlier attempt returns its stored result without running again."""
        if name in self.checkpoint["done"]:
            return self.checkpoint["results"].get(name)
        self.check()
        res = await asyncio.to_thread(fn, *args, **kw) if blocking else fn(*args, **kw)
        if asyncio.iscoroutine(res):
            res = await res
        self.check()
        self.checkpoint["done"].append(name)
        self.checkpoint["results"][name] = res
        self.store.update_job(self.id, checkpoint=self.checkpoint)
        return res

    def asset(self, path: str, kind: str, mime: str | None = None, meta: dict | None = None, move: bool = False) -> dict:
        m = {"job_id": self.id, "job_kind": self.job["kind"], "seed": self.seed, "params": self.params, **(meta or {})}
        return self.store.put_asset(path, kind, self.id, mime, m, move=move)


class Scheduler:
    def __init__(self, store: Store, hardware: Hardware, runners: dict[str, RunnerSpec] | None = None, loader: Any = None, vram_budget_gb: float | None = None,
                 heavy_gb: float = 8.0, max_parallel: int = 2, aging_per_min: float = 1.0, cancel_grace_s: float = 5.0, clock: Callable[[], float] = time.time,
                 extras: dict | None = None, workroot: str | None = None):
        self.store, self.hardware = store, hardware
        self.runners: dict[str, RunnerSpec] = runners or {}
        self.loader = loader or NullLoader()
        self.budget = hardware.vram_gb if vram_budget_gb is None else vram_budget_gb
        self.heavy_gb, self.max_parallel, self.aging, self.grace, self.clock = heavy_gb, max_parallel, aging_per_min, cancel_grace_s, clock
        self.extras = extras or {}
        self.workroot = workroot or tempfile.mkdtemp(prefix="zeros-work-")
        self.resident: dict[str, Resident] = {}
        self.running: dict[str, tuple[asyncio.Task, JobContext]] = {}
        self._conds: dict[str, asyncio.Condition] = {}
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._pumping = False
        self.pump_errors: list[str] = []

    # ------------------------------------------------------------------ public
    def register(self, kind: str, spec: RunnerSpec) -> None:
        self.runners[kind] = spec

    def submit(self, kind: str, params: dict, priority: int = 0, seed: int | None = None, use_cache: bool = True) -> dict:
        self._loop = asyncio.get_running_loop()
        spec = self.runners.get(kind)
        if spec is None:
            raise ValueError(f"unknown job kind {kind!r}; known: {sorted(self.runners)}")
        key = cache_key(kind, params, seed, spec.versions(params), CODE_VERSION)
        if use_cache:
            hit = self.store.find_cached(key)
            if hit and self._assets_present(hit["id"]):
                jid = self.store.add_job(kind, params, priority, seed, key, self.clock())
                self.store.update_job(jid, state="done", started=self.clock(), finished=self.clock(), result=hit["result"], cache_hit=1)
                self.store.add_event(jid, "Polishing", 100, "served from the result cache", {"cache_hit": True, "from_job": hit["id"]})
                for a in self.store.assets_for(hit["id"]):   # the same files, listed under the new job
                    self.store.put_asset(a["path"], a["kind"], jid, a["mime"], a["meta"])
                return self.store.get_job(jid)
        jid = self.store.add_job(kind, params, priority, seed, key, self.clock())
        self._emit(jid, STAGES[0], 0, "queued")
        self._schedule_pump()
        return self.store.get_job(jid)

    def queue_info(self, jid: str) -> dict | None:
        """Queue position and an estimated wait. The estimate is the median run time of recent jobs of the same kind, times the places ahead (one slot each)."""
        import statistics
        job = self.store.get_job(jid)
        if job is None:
            return None
        if job["state"] != "queued":
            return {"position": 0, "estimated_wait_s": None, "basis": f"state is {job['state']}"}
        queued = sorted(self.store.list_jobs("queued", 500), key=lambda j: (-self.effective_priority(j), j["created"]))
        pos = next((i for i, j in enumerate(queued) if j["id"] == jid), len(queued))
        runs = self.store.recent_durations(job["kind"], 20)
        if not runs:
            return {"position": pos + 1, "estimated_wait_s": None, "basis": "no run history for this kind yet"}
        med = statistics.median(runs)
        return {"position": pos + 1, "estimated_wait_s": round((pos + 1) * med, 1), "basis": f"median of {len(runs)} recent {job['kind']} runs ({med:.1f} s each), one slot per place ahead"}

    def cancel(self, jid: str) -> bool:
        job = self.store.get_job(jid)
        if not job or job["state"] in TERMINAL:
            return False
        if job["state"] == "queued":
            self.store.update_job(jid, state="cancelled", finished=self.clock())
            self._emit(jid, "Understanding", 0, "cancelled before it started")
            return True
        run = self.running.get(jid)
        if run:
            task, ctx = run
            ctx.cancel_event.set()
            self._emit(jid, "Generating", -1, "cancel requested")
            if self._loop:
                self._loop.call_later(self.grace, lambda: task.cancel() if not task.done() else None)
        return True

    def resume(self, jid: str) -> bool:
        job = self.store.get_job(jid)
        if not job or job["state"] not in ("cancelled", "failed"):
            return False
        self.store.update_job(jid, state="queued", error=None, finished=None)
        self._emit(jid, "Understanding", 0, f'resumed after {len(job["checkpoint"].get("done", []))} finished step(s)')
        self._schedule_pump()
        return True

    async def wait(self, jid: str, timeout: float | None = None) -> dict:
        async def _w() -> dict:
            async for _ in self.stream(jid):
                pass
            return self.store.get_job(jid)
        return await asyncio.wait_for(_w(), timeout)

    async def stream(self, jid: str, after: int = 0):
        """Replay stored events after `after`, then live events, until the job reaches a terminal state."""
        cond = self._conds.setdefault(jid, asyncio.Condition())
        seq = after
        while True:
            for ev in self.store.events(jid, seq):
                seq = ev["seq"]
                yield ev
            job = self.store.get_job(jid)
            if job is None or job["state"] in TERMINAL:
                for ev in self.store.events(jid, seq):
                    seq = ev["seq"]
                    yield ev
                return
            async with cond:
                try:
                    await asyncio.wait_for(cond.wait(), 0.25)
                except asyncio.TimeoutError:
                    pass

    # ------------------------------------------------------------------ internals
    def _emit(self, jid: str, stage: str, pct: float, message: str = "", data: dict | None = None) -> None:
        self.store.add_event(jid, stage, pct, message, data)
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._notify, jid)

    def _notify(self, jid: str) -> None:
        cond = self._conds.get(jid)
        if cond:
            asyncio.ensure_future(self._notify_async(cond))

    @staticmethod
    async def _notify_async(cond: asyncio.Condition) -> None:
        async with cond:
            cond.notify_all()

    def _assets_present(self, jid: str) -> bool:
        import os
        return all(os.path.exists(a["path"]) for a in self.store.assets_for(jid))

    def _schedule_pump(self) -> None:
        if self._loop and not self._pumping:
            self._loop.call_soon(lambda: asyncio.ensure_future(self._pump_safe()))

    async def _pump_safe(self) -> None:
        try:
            await self._pump()
        except Exception as e:  # noqa: BLE001  a closed store or a bad row must not crash the loop; it is recorded instead
            self.pump_errors.append(f"{type(e).__name__}: {e}")

    def effective_priority(self, job: dict) -> float:
        return job["priority"] + self.aging * max(0.0, self.clock() - job["created"]) / 60.0

    def _needs(self, job: dict) -> list[ModelNeed]:
        return self.runners[job["kind"]].needs(job["params"])

    def _plan(self, needs: list[ModelNeed]) -> Optional[list[str]]:
        """The idle models to evict so `needs` can be resident, or None when running jobs block it. Heavy models are exclusive."""
        keep = {n.id for n in needs}
        busy_heavy = {r.id for r in self.resident.values() if r.refs > 0 and r.heavy}
        for n in needs:
            if n.vram_gb >= self.heavy_gb and (busy_heavy - {n.id}):
                return None
        used = sum(r.vram for r in self.resident.values())
        required = sum(n.vram_gb for n in needs if n.id not in self.resident)
        idle = sorted((r for r in self.resident.values() if r.refs == 0 and r.id not in keep), key=lambda r: r.last_used)
        evict: list[str] = []
        if any(n.vram_gb >= self.heavy_gb and n.id not in self.resident for n in needs):          # a heavy newcomer: no other heavy model stays
            evict = [r.id for r in idle if r.heavy]
            used -= sum(self.resident[i].vram for i in evict)
        for r in idle:
            if used + required <= self.budget + 1e-9:
                break
            if r.id not in evict:
                evict.append(r.id)
                used -= r.vram
        return evict if used + required <= self.budget + 1e-9 else None

    async def _pump(self) -> None:
        if self._pumping:
            return
        self._pumping = True
        try:
            while len(self.running) < self.max_parallel:
                queued = sorted(self.store.list_jobs("queued", 500), key=lambda j: (-self.effective_priority(j), j["created"]))
                started, top_blocked = False, False
                for job in queued:
                    needs = self._needs(job)
                    if sum(n.vram_gb for n in needs) > self.budget + 1e-9:
                        self.store.update_job(job["id"], state="failed", error=f'needs {sum(n.vram_gb for n in needs):.1f} GB of VRAM; this machine has {self.budget:.1f} GB (tier {self.hardware.tier})', finished=self.clock())
                        self._emit(job["id"], "Understanding", 0, "cannot run on this machine")
                        continue
                    plan = self._plan(needs) if needs else []
                    if plan is None:
                        top_blocked = True
                        continue
                    if top_blocked and any(n.id not in self.resident for n in needs):
                        continue          # a lower-priority job must not load a model ahead of the blocked one
                    await self._start(job, needs, plan)
                    started = True
                    break
                if not started:
                    break
        finally:
            self._pumping = False

    async def _start(self, job: dict, needs: list[ModelNeed], evict: list[str]) -> None:
        for mid in evict:
            r = self.resident.pop(mid)
            await self.loader.unload(mid, r.handle)
            self._emit(job["id"], "Understanding", 0, f"unloaded {mid} to free VRAM")
        for n in needs:
            r = self.resident.get(n.id)
            if r is None:
                r = Resident(n.id, n.vram_gb, n.vram_gb >= self.heavy_gb)
                self.resident[n.id] = r
                r.refs = 1
                r.last_used = self.clock()
                asyncio.ensure_future(self._load(job["id"], r))
            else:
                r.refs += 1
                r.last_used = self.clock()
        self.store.update_job(job["id"], state="running", started=self.clock())
        workdir = os.path.join(self.workroot, job["id"])
        os.makedirs(workdir, exist_ok=True)
        ctx = JobContext(self, job, workdir)
        task = asyncio.ensure_future(self._run(job, ctx, needs))
        self.running[job["id"]] = (task, ctx)

    async def _load(self, jid: str, r: Resident) -> None:
        try:
            self._emit(jid, "Understanding", 0, f"loading {r.id} ({r.vram} GB)")
            r.handle = await self.loader.load(r.id)
        finally:
            r.ready.set()

    async def _run(self, job: dict, ctx: JobContext, needs: list[ModelNeed]) -> None:
        jid = job["id"]
        try:
            for n in needs:
                await self.resident[n.id].ready.wait()
            ctx.emit("Understanding", 1, "started")
            result = await self.runners[job["kind"]].fn(ctx, job["params"])
            self.store.update_job(jid, state="done", result=result if isinstance(result, dict) else {"value": result}, finished=self.clock())
            ctx.emit("Polishing", 100, "done")
        except (Cancelled, asyncio.CancelledError):
            self.store.update_job(jid, state="cancelled", finished=self.clock(), checkpoint=ctx.checkpoint)
            ctx.emit("Generating", -1, "cancelled")
        except Exception as e:  # noqa: BLE001  a runner may raise anything; the job records it and the worker lives on
            self.store.update_job(jid, state="failed", error=f"{type(e).__name__}: {e}", finished=self.clock(), checkpoint=ctx.checkpoint)
            ctx.emit("Generating", -1, f"failed: {e}", {"trace": traceback.format_exc()[-1500:]})
        finally:
            for n in needs:
                r = self.resident.get(n.id)
                if r:
                    r.refs = max(0, r.refs - 1)
                    r.last_used = self.clock()
            self.running.pop(jid, None)
            self._notify(jid)
            self._schedule_pump()
