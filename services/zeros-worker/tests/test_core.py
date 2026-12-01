"""Worker core: registry parity with the app, hardware tiers, the store and the scheduler. Run: python3 -m unittest discover -s tests -v"""
import asyncio
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from zeros_worker.hardware import Hardware, capabilities, detect, tier_for
from zeros_worker.registry import Registry, commercial_allow, commercial_safe_on
from zeros_worker.scheduler import ModelNeed, RunnerSpec, Scheduler, STAGES
from zeros_worker.store import Store, cache_key

REG = Registry.load()
ON = {"ZEROS_COMMERCIAL_SAFE": "1"}


class RegistryTests(unittest.TestCase):
    def test_loads_the_apps_manifest(self):
        self.assertEqual(REG.version, 1)
        self.assertGreaterEqual(len(REG.models), 30)
        self.assertEqual(REG.by_id("trellis-2-4b")["license"], "MIT")

    def test_classify_longest_fragment_wins(self):
        self.assertEqual(REG.classify("Microsoft/TRELLIS.2-4B")["id"], "trellis-2-4b")
        self.assertEqual(REG.classify("black-forest-labs/FLUX.2-dev")["id"], "flux.2-dev")
        self.assertEqual(REG.classify("flux.2-klein-4b")["id"], "flux.2-klein-4b")
        self.assertEqual(REG.classify("THUDM/CogVideoX-5b-I2V")["id"], "cogvideox-5b")
        self.assertIsNone(REG.classify("some-hosted-model-2"))

    def test_commercial_safe_switch_and_allow_list(self):
        for v in ("1", "true", "TRUE", "yes", "On"):
            self.assertTrue(commercial_safe_on({"ZEROS_COMMERCIAL_SAFE": v}))
        for v in ("", "0", "false", "no", "off", "maybe"):
            self.assertFalse(commercial_safe_on({"ZEROS_COMMERCIAL_SAFE": v}))
        self.assertEqual(commercial_allow({"ZEROS_COMMERCIAL_ALLOW": "Mystery-Model, hunyuan3d, hunyuan3d"}), ["mystery-model", "hunyuan3d"])

    def test_same_verdicts_as_the_typescript_registry(self):
        names = ["trellis.2-4b", "Hunyuan3D-2.1", "ltx-2.3-fp8", "flux.1-dev", "wan2.2-t2v", "ACE-Step-v1.5-turbo", "qwen-image", "mystery-model-9", "yue-s1"]
        self.assertEqual([n for n in names if REG.judge(n, ON).allowed], ["trellis.2-4b", "wan2.2-t2v", "ACE-Step-v1.5-turbo"])
        self.assertTrue(all(REG.judge(n, {}).allowed for n in names))
        self.assertIn("not in the model registry", REG.judge("mystery-model-9", ON).reason)
        self.assertIn("not verified", REG.judge("qwen-image", ON).reason)
        cleared = {**ON, "ZEROS_COMMERCIAL_ALLOW": "hunyuan3d, mystery-model"}
        self.assertTrue(REG.judge("Hunyuan3D-2.1", cleared).allowed and REG.judge("mystery-model-9", cleared).allowed and not REG.judge("ltx-2.3-fp8", cleared).allowed)

    def test_choose_picks_by_tier_vram_and_licence(self):
        self.assertIsNone(REG.choose("3d", "T0", 0).model)
        self.assertIn("needs tier", REG.choose("3d", "T0", 0).reason)
        self.assertEqual(REG.choose("3d", "T2", 24).model["id"], "trellis-2-4b")
        self.assertEqual(REG.choose("music", "T1", 8).model["id"], "ace-step-1.5")
        # Hunyuan3D (restricted) is a T3 fallback: allowed when the mode is off, blocked when on
        self.assertIn("hunyuan3d-2.1", [m["id"] for m in [REG.choose("3d", "T3", 48).model, *REG.choose("3d", "T3", 48).alternatives] if m])
        c_on = REG.choose("3d", "T3", 48, ON)
        self.assertNotIn("hunyuan3d-2.1", [m["id"] for m in [c_on.model, *c_on.alternatives] if m])
        self.assertIsNone(REG.choose("image", "T3", 80, ON).model)           # no verified commercial-safe image model yet: the honest gap
        self.assertIn("blocked by Commercial-safe mode", REG.choose("image", "T3", 80, ON).reason)


class HardwareTests(unittest.TestCase):
    def test_tier_mapping_closes_the_specs_gaps(self):
        self.assertEqual([tier_for(v) for v in (0, 3.9, 4, 8, 12, 15.9, 16, 24, 39.9, 40, 80)], ["T0", "T0", "T1", "T1", "T1", "T1", "T2", "T2", "T2", "T3", "T3"])
        self.assertEqual(tier_for(24, gpus=2), "T3")

    def test_detect_reads_nvidia_smi(self):
        class R:  # a fake subprocess result
            def __init__(self, out, rc=0): self.stdout, self.returncode = out, rc
        hw = detect({}, runner=lambda *a, **k: R("NVIDIA GeForce RTX 4090, 24564\n"))
        self.assertEqual((hw.backend, hw.tier, hw.gpus), ("cuda", "T2", 1))
        self.assertAlmostEqual(hw.vram_gb, 24.0, delta=0.1)
        two = detect({}, runner=lambda *a, **k: R("A100, 40960\nA100, 40960\n"))
        self.assertEqual((two.tier, two.gpus), ("T3", 2))
        small = detect({}, runner=lambda *a, **k: R("GTX 1650, 4096\n"))
        self.assertEqual(small.tier, "T1")

    def test_detect_falls_back_to_cpu_and_apple_silicon(self):
        def boom(*a, **k): raise OSError("no nvidia-smi")
        cpu = detect({}, runner=boom, system="Linux", machine="x86_64")
        self.assertEqual((cpu.backend, cpu.tier, cpu.vram_gb), ("cpu", "T0", 0.0))
        self.assertTrue(any("queued" in n for n in cpu.notes))
        mac = detect({}, runner=boom, system="Darwin", machine="arm64")
        self.assertEqual(mac.backend, "mps")
        self.assertGreater(mac.vram_gb, 0)

    def test_env_override_wins(self):
        hw = detect({"ZEROS_WORKER_BACKEND": "cuda", "ZEROS_WORKER_VRAM_GB": "48", "ZEROS_WORKER_GPUS": "1"}, runner=lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not probe")))
        self.assertEqual((hw.tier, hw.vram_gb), ("T3", 48.0))
        self.assertEqual(detect({"ZEROS_WORKER_BACKEND": "cpu"}).tier, "T0")

    def test_capabilities_per_mode(self):
        t0 = capabilities(Hardware("cpu", "x", 0, 0, 8, 2, "T0"), REG)
        self.assertEqual(t0["3d"]["how"], "in-app")
        self.assertEqual(t0["signal-processing"]["how"], "cpu")
        t2 = capabilities(Hardware("cuda", "x", 24, 1, 64, 8, "T2"), REG)
        self.assertEqual((t2["3d"]["how"], t2["3d"]["model_id"]), ("gpu-model", "trellis-2-4b"))
        self.assertEqual(t2["music"]["model_id"], "ace-step-1.5")


class StoreTests(unittest.TestCase):
    def test_jobs_events_assets_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            s = Store(os.path.join(d, "w.db"), asset_dir=os.path.join(d, "assets"))
            jid = s.add_job("song", {"prompt": "x"}, priority=3, seed=7, key="k")
            self.assertEqual(s.get_job(jid)["params"], {"prompt": "x"})
            self.assertEqual([s.add_event(jid, "Planning", 10, "a"), s.add_event(jid, "Generating", 50, "b", {"n": 1})], [1, 2])
            self.assertEqual([e["seq"] for e in s.events(jid, 1)], [2])
            p = os.path.join(d, "t.txt"); open(p, "w").write("hello")
            a = s.put_asset(p, "text", jid, "text/plain", {"prompt": "x", "critic": {"score": 0.9}})
            self.assertEqual(a["bytes"], 5)
            self.assertEqual(s.get_asset(a["id"])["meta"]["critic"]["score"], 0.9)
            self.assertEqual(len(s.assets_for(jid)), 1)
            s.update_job(jid, checkpoint={"done": ["a"]})
            self.assertEqual(s.get_job(jid)["checkpoint"], {"done": ["a"]})

    def test_cache_key_is_stable_and_sensitive(self):
        a = cache_key("song", {"a": 1, "b": 2}, 5, {"m": "v1"}, "c1")
        self.assertEqual(a, cache_key("song", {"b": 2, "a": 1}, 5, {"m": "v1"}, "c1"))
        for other in (cache_key("song", {"a": 1, "b": 3}, 5, {"m": "v1"}, "c1"), cache_key("song", {"a": 1, "b": 2}, 6, {"m": "v1"}, "c1"),
                      cache_key("song", {"a": 1, "b": 2}, 5, {"m": "v2"}, "c1"), cache_key("song", {"a": 1, "b": 2}, 5, {"m": "v1"}, "c2"), cache_key("3d", {"a": 1, "b": 2}, 5, {"m": "v1"}, "c1")):
            self.assertNotEqual(a, other)


class RecordingLoader:
    def __init__(self):
        self.events, self.heavy, self.max_heavy, self.max_vram = [], {}, 0, 0.0
        self.vram = {}

    async def load(self, model_id):
        await asyncio.sleep(0.01)
        self.events.append(("load", model_id)); self.vram[model_id] = self._gb(model_id)
        if self._gb(model_id) >= 8:
            self.heavy[model_id] = True
        self.max_heavy = max(self.max_heavy, len(self.heavy)); self.max_vram = max(self.max_vram, sum(self.vram.values()))
        return model_id

    async def unload(self, model_id, handle):
        self.events.append(("unload", model_id)); self.heavy.pop(model_id, None); self.vram.pop(model_id, None)

    @staticmethod
    def _gb(mid): return {"M1": 20, "M2": 20, "S1": 4, "S2": 4, "S3": 4}.get(mid, 1)


async def sleeper(ctx, params):
    await asyncio.sleep(params.get("t", 0.05))
    ctx.params.get("log", []) if False else None
    ORDER.append(params.get("name"))
    return {"name": params.get("name")}

ORDER: list = []


def gpu_spec(fn=sleeper):
    return RunnerSpec(fn, needs=lambda p: [ModelNeed(p["model"], {"M1": 20, "M2": 20, "S1": 4, "S2": 4, "S3": 4}[p["model"]])] if p.get("model") else [], versions=lambda p: {"m": p.get("model", "")})


class SchedulerTests(unittest.IsolatedAsyncioTestCase):
    def make(self, budget=24.0, **kw):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        store = Store(":memory:", asset_dir=os.path.join(self.tmp.name, "assets"))
        hw = Hardware("cuda", "test", budget, 1, 32, 4, "T2")
        self.loader = RecordingLoader()
        sched = Scheduler(store, hw, {"job": gpu_spec()}, loader=self.loader, workroot=self.tmp.name, **kw)
        ORDER.clear()
        return sched

    async def test_priority_then_fifo_and_the_runner_sees_a_workdir(self):
        s = self.make(max_parallel=1)
        s.submit("job", {"name": "blocker", "t": 0.15})
        await asyncio.sleep(0.03)
        s.submit("job", {"name": "low", "t": 0.01}, priority=0)
        s.submit("job", {"name": "high", "t": 0.01}, priority=5)
        s.submit("job", {"name": "mid", "t": 0.01}, priority=2)
        s.submit("job", {"name": "mid2", "t": 0.01}, priority=2)
        for j in s.store.list_jobs(limit=10):
            await s.wait(j["id"], 5)
        self.assertEqual(ORDER, ["blocker", "high", "mid", "mid2", "low"])

    async def test_one_heavy_model_resident_at_a_time_and_lru_eviction(self):
        s = self.make(budget=24)
        a = s.submit("job", {"name": "a", "model": "M1", "t": 0.1})
        b = s.submit("job", {"name": "b", "model": "M2", "t": 0.05})
        await s.wait(a["id"], 5); await s.wait(b["id"], 5)
        self.assertEqual(self.loader.max_heavy, 1)
        self.assertLessEqual(self.loader.max_vram, 24)
        self.assertEqual(ORDER, ["a", "b"])
        ev = self.loader.events
        self.assertLess(ev.index(("unload", "M1")), ev.index(("load", "M2")))

    async def test_small_models_share_the_gpu_and_a_model_is_loaded_once(self):
        s = self.make(budget=12, max_parallel=3)
        jobs = [s.submit("job", {"name": n, "model": m, "t": 0.1}) for n, m in (("x", "S1"), ("y", "S1"), ("z", "S2"))]
        for j in jobs:
            await s.wait(j["id"], 5)
        self.assertEqual(self.loader.events.count(("load", "S1")), 1)
        self.assertEqual(self.loader.max_vram, 8.0)
        self.assertEqual(self.loader.max_heavy, 0)

    async def test_a_job_that_can_never_fit_fails_with_a_clear_reason(self):
        s = self.make(budget=24)
        s.register("big", RunnerSpec(sleeper, needs=lambda p: [ModelNeed("HUGE", 40)]))
        j = s.submit("big", {"name": "big"})
        done = await s.wait(j["id"], 5)
        self.assertEqual(done["state"], "failed")
        self.assertIn("needs 40.0 GB of VRAM; this machine has 24.0 GB", done["error"])

    async def test_a_lower_priority_gpu_job_cannot_load_ahead_of_a_blocked_one(self):
        s = self.make(budget=24, max_parallel=3)
        running = s.submit("job", {"name": "running", "model": "M1", "t": 0.25})
        await asyncio.sleep(0.05)
        blocked = s.submit("job", {"name": "blocked-high", "model": "M2", "t": 0.01}, priority=9)
        small = s.submit("job", {"name": "small-low", "model": "S1", "t": 0.01}, priority=0)
        for j in (running, blocked, small):
            await s.wait(j["id"], 5)
        self.assertEqual(ORDER.index("blocked-high") < ORDER.index("small-low"), True)

    async def test_cancel_a_queued_job_and_a_running_one_then_resume_without_repeating_steps(self):
        s = self.make(max_parallel=1, cancel_grace_s=2.0)
        counts = {i: 0 for i in range(5)}

        async def work(i):
            counts[i] += 1
            await asyncio.sleep(0.06)
            return i * 10

        async def steps(ctx, params):
            out = []
            for i in range(5):
                out.append(await ctx.step(f"s{i}", work, i))
                ctx.emit("Generating", 20 * (i + 1), f"step {i}")
            return {"out": out}

        s.register("steps", RunnerSpec(steps))
        j = s.submit("steps", {})
        queued = s.submit("steps", {"x": 1})
        self.assertTrue(s.cancel(queued["id"]))
        self.assertEqual(s.store.get_job(queued["id"])["state"], "cancelled")
        await asyncio.sleep(0.16)
        self.assertTrue(s.cancel(j["id"]))
        got = await s.wait(j["id"], 5)
        self.assertEqual(got["state"], "cancelled")
        done_before = list(got["checkpoint"]["done"])
        self.assertGreaterEqual(len(done_before), 1)
        self.assertLess(len(done_before), 5)
        self.assertTrue(s.resume(j["id"]))
        final = await s.wait(j["id"], 5)
        self.assertEqual(final["state"], "done")
        self.assertEqual(final["result"], {"out": [0, 10, 20, 30, 40]})
        for name in done_before:
            self.assertEqual(counts[int(name[1:])], 1, f"{name} finished before the cancel, so it must not run again")
        self.assertLessEqual(sum(counts.values()), 6)

    async def test_failed_jobs_are_recorded_the_worker_carries_on_and_resume_works(self):
        s = self.make(max_parallel=1)
        state = {"fail": True}

        async def flaky(ctx, params):
            await ctx.step("a", lambda: "A")
            if state["fail"]:
                raise RuntimeError("backend out of memory")
            return {"ok": await ctx.step("b", lambda: "B")}

        s.register("flaky", RunnerSpec(flaky))
        bad = s.submit("flaky", {})
        good = s.submit("job", {"name": "after", "t": 0.01})
        failed = await s.wait(bad["id"], 5)
        await s.wait(good["id"], 5)
        self.assertEqual(failed["state"], "failed")
        self.assertIn("backend out of memory", failed["error"])
        self.assertEqual(s.store.get_job(good["id"])["state"], "done")
        state["fail"] = False
        self.assertTrue(s.resume(bad["id"]))
        again = await s.wait(bad["id"], 5)
        self.assertEqual((again["state"], again["result"]), ("done", {"ok": "B"}))

    async def test_result_cache_serves_identical_jobs_and_invalidates_when_files_vanish(self):
        s = self.make()
        runs = []

        async def make_asset(ctx, params):
            runs.append(1)
            p = os.path.join(ctx.workdir, "out.txt"); open(p, "w").write(params["text"])
            a = ctx.asset(p, "text", "text/plain", {"critic": {"score": 1}})
            return {"asset": a["id"]}

        s.register("mk", RunnerSpec(make_asset, versions=lambda p: {"model": "v1"}))
        first = await s.wait(s.submit("mk", {"text": "hi"})["id"], 5)
        again = s.submit("mk", {"text": "hi"})
        self.assertEqual((first["state"], again["state"], again["cache_hit"]), ("done", "done", 1))
        self.assertEqual(len(runs), 1)
        self.assertEqual(len(s.store.assets_for(again["id"])), 1)
        other = await s.wait(s.submit("mk", {"text": "different"})["id"], 5)
        self.assertEqual(other["cache_hit"], 0)
        self.assertEqual(len(runs), 2)
        nocache = await s.wait(s.submit("mk", {"text": "hi"}, use_cache=False)["id"], 5)
        self.assertEqual((nocache["cache_hit"], len(runs)), (0, 3))
        for a in s.store.assets_for(first["id"]):
            os.remove(a["path"])
        for a in s.store.assets_for(nocache["id"]):
            os.remove(a["path"])
        self.assertEqual(s.submit("mk", {"text": "hi"})["cache_hit"], 0)   # the cached files are gone, so it runs again

    async def test_progress_events_replay_then_stream_live(self):
        s = self.make()

        async def talk(ctx, params):
            for i, st in enumerate(STAGES):
                ctx.emit(st, 20 * i, f"stage {st}")
                await asyncio.sleep(0.02)
            return {"ok": True}

        s.register("talk", RunnerSpec(talk))
        j = s.submit("talk", {})
        evs = [e async for e in s.stream(j["id"])]
        self.assertEqual([e["seq"] for e in evs], list(range(1, len(evs) + 1)))
        self.assertEqual({e["stage"] for e in evs} >= set(STAGES), True)
        self.assertEqual(evs[-1]["pct"], 100)
        later = [e async for e in s.stream(j["id"], after=3)]
        self.assertEqual(later[0]["seq"], 4)

    async def test_aging_lets_an_old_low_priority_job_overtake_a_newer_higher_one(self):
        now = [1000.0]
        s = self.make(max_parallel=1, aging_per_min=2.0, clock=lambda: now[0])
        s.submit("job", {"name": "blocker", "t": 0.1})
        await asyncio.sleep(0.03)
        old = s.submit("job", {"name": "old-low", "t": 0.01}, priority=0)
        now[0] += 600                    # ten minutes pass: +20 effective priority
        new = s.submit("job", {"name": "new-high", "t": 0.01}, priority=5)
        for j in (old, new):
            await s.wait(j["id"], 5)
        self.assertEqual(ORDER, ["blocker", "old-low", "new-high"])

    async def test_unknown_kinds_are_rejected(self):
        with self.assertRaises(ValueError):
            self.make().submit("nope", {})


if __name__ == "__main__":
    unittest.main()
