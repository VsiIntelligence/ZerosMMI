"""The composition root: store, scheduler, backends, uploads and job kinds, built from the environment. The HTTP server and the tests both start from here."""
from __future__ import annotations

import os
import re
import uuid

from . import __version__
from .backends.command import CommandAsr, CommandMusic, ModelBlocked
from .hardware import Hardware, capabilities, detect
from .llm import LLM
from .pipelines import audio_tools
from .pipelines import image as imagejob
from .pipelines import song, studio, threed, video
from .registry import Registry, commercial_allow, commercial_safe_on
from .scheduler import ModelNeed, RunnerSpec, Scheduler
from .store import Store

UPLOAD_MAGIC = [(b"RIFF", "wav"), (b"ID3", "mp3"), (b"\xff\xfb", "mp3"), (b"\xff\xf3", "mp3"), (b"\xff\xf2", "mp3"), (b"fLaC", "flac"), (b"OggS", "ogg"),
                (b"\x00\x00\x00", "mp4"), (b"glTF", "glb"), (b"\x89PNG", "png"), (b"\xff\xd8\xff", "jpg"), (b"ply\n", "ply"), (b"ply\r", "ply"), (b"PK", "zip")]
OBJ_KEYWORDS = {"v", "vt", "vn", "vp", "f", "o", "g", "s", "l", "p", "usemtl", "mtllib"}


def looks_like_obj(data: bytes) -> bool:
    """A Wavefront OBJ is text: every line in the first 4 KB is blank, a comment or an OBJ statement, and at least one vertex line is present."""
    try:
        text = data[:4096].decode("utf-8")
    except UnicodeDecodeError:
        return False
    lines = text.splitlines()[:-1] if len(data) > 4096 else text.splitlines()
    saw_vertex = False
    for line in lines:
        t = line.strip()
        if not t or t.startswith("#"):
            continue
        kw = t.split()[0]
        if kw not in OBJ_KEYWORDS:
            return False
        saw_vertex |= kw == "v"
    return saw_vertex


def looks_like_ascii_stl(data: bytes) -> bool:
    head = data[:1024].lstrip().lower()
    return head.startswith(b"solid") and b"facet" in head
MAX_UPLOAD = int(os.environ.get("ZEROS_WORKER_MAX_UPLOAD_MB", "300")) * 1024 * 1024


class Service:
    def __init__(self, data_dir: str, env: dict | None = None, hardware: Hardware | None = None, registry: Registry | None = None, extras: dict | None = None, **sched_kw):
        self.env = dict(os.environ if env is None else env)
        os.makedirs(data_dir, exist_ok=True)
        self.data_dir = data_dir
        self.upload_dir = os.path.join(data_dir, "uploads")
        os.makedirs(self.upload_dir, exist_ok=True)
        self.registry = registry or Registry.load(env=self.env)
        self.hardware = hardware or detect(self.env)
        self.store = Store(os.path.join(data_dir, "worker.db"), asset_dir=os.path.join(data_dir, "assets"))
        self.llm = LLM.from_env(self.env, self.registry)
        self.degraded: list[str] = []
        self.music = self._music_backend()
        tmpl = self.env.get("ZEROS_WORKER_ASR_CMD")
        self.asr = CommandAsr(tmpl) if tmpl else None
        self.forge3d = self._forge_3d()
        self.image_forge = self._image_forge()
        ex = {"llm": self.llm, "music": self.music, "asr": self.asr, "forge3d": self.forge3d, "image_forge": self.image_forge, "resolve_upload": self.resolve_upload, "registry": self.registry, "env": self.env, **(extras or {})}
        self.scheduler = Scheduler(self.store, self.hardware, extras=ex, workroot=os.path.join(data_dir, "work"), **sched_kw)
        self._register()

    # ------------------------------------------------------------------ backends
    def _music_backend(self):
        tmpl = self.env.get("ZEROS_WORKER_MUSIC_CMD")
        if not tmpl:
            return song.ProceduralMusic()
        model = self.env.get("ZEROS_WORKER_MUSIC_MODEL", "ace-step-1.5")
        try:
            return CommandMusic(tmpl, model, self.registry, self.env)
        except ModelBlocked as e:
            self.degraded.append(f"music: {e}; using the procedural instrumental draft engine instead")
            return song.ProceduralMusic()

    def _forge_3d(self):
        tmpl = self.env.get("ZEROS_WORKER_3D_CMD")
        if not tmpl:
            return None
        model = self.env.get("ZEROS_WORKER_3D_MODEL", "trellis-2-4b")
        try:
            return threed.CommandForge(tmpl, model, self.registry, self.env)
        except ModelBlocked as e:
            self.degraded.append(f"3d: {e}; using the built-in blockout engine instead")
            return None

    def _image_forge(self):
        tmpl = self.env.get("ZEROS_WORKER_IMAGE_CMD")
        if not tmpl:
            return None
        model = self.env.get("ZEROS_WORKER_IMAGE_MODEL", "qwen-image")
        try:
            return video.CommandImage(tmpl, model, self.registry, self.env)
        except ModelBlocked as e:
            self.degraded.append(f"keyframes: {e}; using procedural keyframes instead")
            return None

    def _music_needs(self, params: dict) -> list[ModelNeed]:
        mid = getattr(self.music, "model_id", None)
        entry = self.registry.by_id(mid) if mid else None
        return [ModelNeed(mid, float(entry["vramGb"]) if entry and entry["vramGb"] else 8.0)] if mid else []

    def _register(self) -> None:
        s = self.scheduler
        s.register("song", RunnerSpec(song.song_runner, self._music_needs, lambda p: {"backend": self.music.name, "llm": bool(self.llm)}))
        s.register("song_edit", RunnerSpec(song.song_edit_runner))
        s.register("master", RunnerSpec(song.master_runner))
        s.register("analyze", RunnerSpec(song.analyze_runner))
        s.register("model3d", RunnerSpec(threed.model3d_runner, lambda p: [], lambda p: {"forge": self.forge3d.name if self.forge3d else "procedural-blockout"}))
        s.register("model3d_edit", RunnerSpec(threed.model3d_edit_runner))
        s.register("video", RunnerSpec(video.video_runner, lambda p: [], lambda p: {"keyframes": self.image_forge.name if self.image_forge else "procedural"}))
        s.register("video_edit", RunnerSpec(video.video_edit_runner))
        s.register("image_edit", RunnerSpec(imagejob.image_runner))
        s.register("stems", RunnerSpec(audio_tools.stems_runner))
        s.register("studio", RunnerSpec(studio.studio_runner, lambda p: [], lambda p: {"stages": ["song", "keyframes", "video", "final cut"]}))

    # ------------------------------------------------------------------ uploads
    def resolve_upload(self, upload_id: str) -> str:
        if not re.fullmatch(r"[0-9a-f]{16}", upload_id or ""):
            raise ValueError("upload_id is not valid")
        d = os.path.join(self.upload_dir, upload_id)
        files = os.listdir(d) if os.path.isdir(d) else []
        if not files:
            raise ValueError("no such upload")
        return os.path.join(d, files[0])

    def save_upload(self, data: bytes, filename: str = "upload.bin") -> dict:
        if len(data) == 0:
            raise ValueError("the upload is empty")
        if len(data) > MAX_UPLOAD:
            raise ValueError(f"the upload is larger than {MAX_UPLOAD // 1024 // 1024} MB")
        kind = next((k for m, k in UPLOAD_MAGIC if data.startswith(m)), None)
        if kind is None and data[4:8] == b"ftyp":
            kind = "mp4"
        if kind is None and looks_like_obj(data):
            kind = "obj"
        if kind is None and looks_like_ascii_stl(data):
            kind = "stl"
        if kind is None and len(data) > 84 and len(data) == 84 + 50 * int.from_bytes(data[80:84], "little"):
            kind = "stl"                                  # binary STL: the header's triangle count must match the file size exactly
        if kind is None:
            raise ValueError("the file type is not recognised (audio, video, image or mesh files only)")
        uid = uuid.uuid4().hex[:16]
        os.makedirs(os.path.join(self.upload_dir, uid))
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.basename(filename))[:80] or f"upload.{kind}"
        if "." not in safe:
            safe += "." + kind
        with open(os.path.join(self.upload_dir, uid, safe), "wb") as f:
            f.write(data)
        return {"upload_id": uid, "kind": kind, "bytes": len(data), "filename": safe}

    # ------------------------------------------------------------------ reports
    def status(self) -> dict:
        return {"ok": True, "version": __version__, "hardware": self.hardware.to_dict(), "commercial_safe": commercial_safe_on(self.env), "commercial_allow": commercial_allow(self.env),
                "backends": {"music": self.music.name, "3d": self.forge3d.name if self.forge3d else "procedural-blockout", "keyframes": self.image_forge.name if self.image_forge else "procedural", "llm": bool(self.llm), "asr": bool(self.asr)}, "degraded": self.degraded, "job_kinds": sorted(self.scheduler.runners),
                "capabilities": capabilities(self.hardware, self.registry, self.env)}
