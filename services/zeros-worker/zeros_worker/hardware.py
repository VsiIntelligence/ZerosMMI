"""Hardware detection and tiers (spec part 3): T0 CPU only, T1 8 to 12 GB, T2 16 to 24 GB, T3 48 GB or more or several GPUs.

The spec's ranges leave gaps, so the mapping used here is explicit: under 4 GB or no GPU = T0; 4 to under 16 GB = T1; 16 to under 40 GB = T2;
40 GB or more, or two or more GPUs = T3. Apple Silicon is T1 to T3 by unified memory (60% of RAM is treated as usable). Detection never needs torch:
nvidia-smi first, torch only if it is already installed.
"""
from __future__ import annotations

import os
import platform
import subprocess
from dataclasses import asdict, dataclass, field

from .registry import TIER_LABELS, Registry


@dataclass(frozen=True)
class Hardware:
    backend: str            # cuda | mps | cpu
    name: str
    vram_gb: float
    gpus: int
    ram_gb: float
    cpu_count: int
    tier: str
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["tier_label"] = TIER_LABELS[self.tier]
        return d


def tier_for(vram_gb: float, gpus: int = 1) -> str:
    if vram_gb < 4:
        return "T0"
    if gpus >= 2 or vram_gb >= 40:
        return "T3"
    if vram_gb >= 16:
        return "T2"
    return "T1"


def _ram_gb() -> float:
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return round(int(line.split()[1]) / 1024 / 1024, 1)
    except OSError:
        pass
    try:
        import resource  # noqa: F401
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024**3, 1)
    except (ValueError, OSError, AttributeError):
        return 0.0


def _nvidia_smi(runner=subprocess.run) -> list[tuple[str, float]]:
    try:
        r = runner(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=8)
    except (OSError, subprocess.SubprocessError):
        return []
    if getattr(r, "returncode", 1) != 0:
        return []
    out = []
    for line in (r.stdout or "").strip().splitlines():
        parts = [p.strip() for p in line.rsplit(",", 1)]
        if len(parts) == 2:
            try:
                out.append((parts[0], round(float(parts[1]) / 1024, 1)))
            except ValueError:
                continue
    return out


def detect(env: dict | None = None, runner=subprocess.run, system: str | None = None, machine: str | None = None) -> Hardware:
    """ZEROS_WORKER_BACKEND / ZEROS_WORKER_VRAM_GB / ZEROS_WORKER_GPUS override detection (containers, tests, shared GPUs)."""
    env = os.environ if env is None else env
    ram, cpus, notes = _ram_gb(), os.cpu_count() or 1, []
    if env.get("ZEROS_WORKER_BACKEND"):
        backend = env["ZEROS_WORKER_BACKEND"].lower()
        vram = float(env.get("ZEROS_WORKER_VRAM_GB") or 0)
        gpus = int(env.get("ZEROS_WORKER_GPUS") or (1 if backend != "cpu" else 0))
        notes.append("hardware set by ZEROS_WORKER_* settings")
        return Hardware(backend, env.get("ZEROS_WORKER_NAME", backend), vram, gpus, ram, cpus, tier_for(vram, max(gpus, 1)) if backend != "cpu" else "T0", notes)
    gpus_found = _nvidia_smi(runner)
    if gpus_found:
        vram = min(v for _, v in gpus_found) if len(gpus_found) > 1 else gpus_found[0][1]
        total = sum(v for _, v in gpus_found)
        if len(gpus_found) > 1:
            notes.append(f"{len(gpus_found)} GPUs; the smallest ({vram} GB) limits a single model, the pool is {round(total, 1)} GB")
        return Hardware("cuda", gpus_found[0][0], vram, len(gpus_found), ram, cpus, tier_for(vram, len(gpus_found)), notes)
    sysname, mach = system or platform.system(), machine or platform.machine()
    if sysname == "Darwin" and mach == "arm64":
        usable = round(ram * 0.6, 1)
        notes.append("Apple Silicon: unified memory, 60% treated as usable; run models through MLX or PyTorch MPS")
        return Hardware("mps", "Apple Silicon", usable, 1, ram, cpus, tier_for(usable), notes)
    notes.append("no GPU found: signal processing and geometry run here; model backends are queued until a GPU host is configured")
    return Hardware("cpu", platform.processor() or "cpu", 0.0, 0, ram, cpus, "T0", notes)


def capabilities(hw: Hardware, reg: Registry, env: dict | None = None, in_app: dict | None = None) -> dict:
    """What this machine can do per mode (the 'show users what their tier can do' screen). `in_app` names modes the main app still serves itself."""
    in_app = in_app or {"music": "the in-app composer", "video": "the in-app cinema engine", "3d": "the in-app procedural forge"}
    out = {}
    for mode in ("reasoning", "image", "3d", "video", "music"):
        c = reg.choose(mode, hw.tier, hw.vram_gb, env)
        if c.model:
            out[mode] = {"how": "gpu-model", "model": c.model["name"], "model_id": c.model["id"], "alternatives": [m["name"] for m in c.alternatives], "reason": c.reason}
        elif mode in in_app:
            out[mode] = {"how": "in-app", "model": None, "reason": f'{in_app[mode]} serves this; {c.reason}'}
        else:
            out[mode] = {"how": "queued", "model": None, "reason": c.reason}
    out["signal-processing"] = {"how": "cpu", "model": None, "reason": "mastering, mesh repair, video assembly and metrics run on any machine"}
    return out
