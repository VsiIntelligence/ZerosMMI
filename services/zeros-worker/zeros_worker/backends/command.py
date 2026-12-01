"""Model backends by configured command: the worker never imports a model library. You give it the command from the model's own README, with placeholders,
and it runs that command with an argument list (no shell, so nothing a client sends can be interpreted as shell syntax), checks the output file and reports.

    ZEROS_WORKER_MUSIC_CMD='python -m acestep.cli --prompt {prompt} --lyrics-file {lyrics_file} --seconds {seconds} --seed {seed} --out {out}'
    ZEROS_WORKER_MUSIC_MODEL=ace-step-1.5        # the registry id: Commercial-safe mode refuses a blocked model before anything runs

None of the model commands could be run in the environment this was written in (no GPU, no network): the adapter is tested against stand-in commands,
and the real command line for a model must be taken from that model's documentation.
"""
from __future__ import annotations

import os
import re
import shlex
import subprocess
import tempfile

from ..registry import Registry


class ModelBlocked(RuntimeError):
    pass


class BackendError(RuntimeError):
    pass


def fill(template: str, values: dict[str, str]) -> list[str]:
    """shlex-split the template first, then substitute placeholders inside each argument: a value can never add or split arguments."""
    argv = shlex.split(template)
    return [re.sub(r"\{(\w+)\}", lambda m: str(values.get(m.group(1), m.group(0))), part) for part in argv]


def run(template: str, values: dict[str, str], timeout: float = 3600.0, cwd: str | None = None) -> subprocess.CompletedProcess:
    argv = fill(template, values)
    if not argv:
        raise BackendError("the command is empty")
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout, cwd=cwd, check=True)
    except FileNotFoundError as e:
        raise BackendError(f"cannot start {argv[0]!r}: is it installed on this machine? ({e})") from e
    except subprocess.TimeoutExpired as e:
        raise BackendError(f"{argv[0]} took longer than {timeout:.0f} s") from e
    except subprocess.CalledProcessError as e:
        raise BackendError(f"{argv[0]} failed with exit code {e.returncode}: {(e.stderr or e.stdout or '').strip()[-400:]}") from e


def ensure_allowed(model_id: str | None, registry: Registry, env: dict | None = None) -> None:
    if not model_id:
        return
    entry = registry.by_id(model_id)
    v = registry.entry_allowed(entry, env) if entry else registry.judge(model_id, env)
    if not v.allowed:
        raise ModelBlocked(f"{model_id} is blocked by Commercial-safe mode: {v.reason}")


class CommandMusic:
    """Runs a configured text-to-music command. Returns the same dict shape as the procedural renderer, with the mix read from the output file."""
    vocals = True

    def __init__(self, template: str, model_id: str | None, registry: Registry, env: dict | None = None, timeout: float = 3600.0):
        ensure_allowed(model_id, registry, env)
        self.template, self.model_id, self.timeout, self.name = template, model_id, timeout, f"command:{model_id or 'unlabelled'}"

    def render(self, blueprint: dict, seed: int, lyrics: str = "", prompt: str = "", workdir: str | None = None) -> dict:
        from ..dsp import wavio
        d = workdir or tempfile.mkdtemp(prefix="zeros-music-")
        out, lf = os.path.join(d, f"take-{seed}.wav"), os.path.join(d, f"lyrics-{seed}.txt")
        with open(lf, "w", encoding="utf-8") as f:
            f.write(lyrics)
        seconds = sum(s["bars"] for s in blueprint["sections"]) * 240.0 / blueprint["tempo"]
        run(self.template, {"prompt": prompt or blueprint.get("prompt", ""), "lyrics_file": lf, "seconds": f"{seconds:.1f}", "seed": str(seed), "out": out, "tempo": str(blueprint["tempo"]), "key": blueprint["key"]}, self.timeout, d)
        if not os.path.exists(out) or os.path.getsize(out) < 1000:
            raise BackendError("the command ran but produced no audio file at the output path")
        x, fs = wavio.read_any(out)
        if x.shape[0] / fs < 0.5 * seconds:
            raise BackendError(f"the command produced {x.shape[0] / fs:.1f} s of audio for a {seconds:.1f} s request")
        return {"mix": x, "stems": {}, "sections": blueprint["sections"], "fs": fs, "vocal_windows": [], "seconds": x.shape[0] / fs, "backend": self.name}


class CommandAsr:
    """A configured speech-recognition command (for the lyric-match check): ZEROS_WORKER_ASR_CMD='whisper-cli {audio} {out}' writing the transcript to {out}."""

    def __init__(self, template: str, timeout: float = 900.0):
        self.template, self.timeout = template, timeout

    def transcribe(self, audio_path: str) -> str:
        out = audio_path + ".txt"
        r = run(self.template, {"audio": audio_path, "out": out}, self.timeout)
        if os.path.exists(out):
            with open(out, encoding="utf-8", errors="replace") as f:
                return f.read()
        return r.stdout
