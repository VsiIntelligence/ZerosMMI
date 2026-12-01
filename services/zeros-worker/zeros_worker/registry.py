"""The model registry as the worker sees it: the same data file the app uses (models/registry.json) and the same Commercial-safe rules.

Parity with src/lib/models/registry.ts is tested in both directions (tests/art-direction-style cross check in the app suite).
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field

TIERS = ("T0", "T1", "T2", "T3")
TIER_LABELS = {"T0": "CPU only", "T1": "8 to 12 GB VRAM", "T2": "16 to 24 GB", "T3": "48 GB or more / multi-GPU"}


def find_registry_path(env: dict | None = None) -> str:
    env = os.environ if env is None else env
    if env.get("ZEROS_REGISTRY_PATH"):
        return env["ZEROS_REGISTRY_PATH"]
    here = os.path.dirname(os.path.abspath(__file__))
    for up in range(0, 6):
        cand = os.path.join(here, *([".."] * up), "models", "registry.json")
        if os.path.isfile(cand):
            return os.path.normpath(cand)
    raise FileNotFoundError("models/registry.json not found; set ZEROS_REGISTRY_PATH")


def commercial_safe_on(env: dict | None = None) -> bool:
    env = os.environ if env is None else env
    return re.fullmatch(r"(1|true|yes|on)", (env.get("ZEROS_COMMERCIAL_SAFE") or "").strip(), re.I) is not None


def commercial_allow(env: dict | None = None) -> list[str]:
    env = os.environ if env is None else env
    seen: list[str] = []
    for part in (env.get("ZEROS_COMMERCIAL_ALLOW") or "").split(","):
        p = part.strip().lower()
        if p and p not in seen:
            seen.append(p)
    return seen


@dataclass
class Verdict:
    name: str
    allowed: bool
    reason: str
    license_class: str
    entry: dict | None = field(default=None, repr=False)


@dataclass
class Choice:
    mode: str
    model: dict | None
    alternatives: list[dict]
    reason: str


class Registry:
    def __init__(self, data: dict):
        self.version = data.get("version")
        self.verified_on = data.get("verifiedOn")
        self.models: list[dict] = data["models"]

    @classmethod
    def load(cls, path: str | None = None, env: dict | None = None) -> "Registry":
        with open(path or find_registry_path(env), "r", encoding="utf-8") as f:
            return cls(json.load(f))

    def by_id(self, model_id: str) -> dict | None:
        return next((m for m in self.models if m["id"] == model_id), None)

    def classify(self, name: str) -> dict | None:
        """The entry a configured model name refers to; the longest matching fragment wins."""
        n = name.lower()
        best, best_len = None, 0
        for m in self.models:
            for frag in m["match"]:
                if frag and frag in n and len(frag) > best_len:
                    best, best_len = m, len(frag)
        return best

    def judge(self, name: str, env: dict | None = None) -> Verdict:
        entry = self.classify(name)
        cls = entry["licenseClass"] if entry else "unknown"
        if not commercial_safe_on(env):
            return Verdict(name, True, "Commercial-safe mode is off", cls, entry)
        n = name.lower()
        cleared = next((f for f in commercial_allow(env) if f in n), None)
        if cleared:
            return Verdict(name, True, f'cleared by the owner (ZEROS_COMMERCIAL_ALLOW "{cleared}")', cls, entry)
        if not entry:
            return Verdict(name, False, "not in the model registry, so its licence is unknown", cls, entry)
        if entry["commercial"]:
            return Verdict(name, True, f'{entry["license"]}, verified ({entry["verified"]})', cls, entry)
        if entry["licenseClass"] == "permissive":
            why = f'licence looks permissive ({entry["license"]}) but was not verified ({entry["verified"]})'
        elif entry["licenseClass"] == "unverified":
            why = "licence not verified"
        else:
            why = f'{entry["license"]}: {(entry["restrictions"] or [entry["licenseClass"]])[0]}'
        return Verdict(name, False, why, cls, entry)

    def entry_allowed(self, entry: dict, env: dict | None = None) -> Verdict:
        """Judge a registry entry itself (by id and its match fragments): allowed when the mode is off, cleared, or verified commercial-safe."""
        if not commercial_safe_on(env):
            return Verdict(entry["id"], True, "Commercial-safe mode is off", entry["licenseClass"], entry)
        hay = " ".join([entry["id"], entry["name"], *entry["match"]]).lower()
        cleared = next((f for f in commercial_allow(env) if f in hay), None)
        if cleared:
            return Verdict(entry["id"], True, f'cleared by the owner (ZEROS_COMMERCIAL_ALLOW "{cleared}")', entry["licenseClass"], entry)
        if entry["commercial"]:
            return Verdict(entry["id"], True, f'{entry["license"]}, verified ({entry["verified"]})', entry["licenseClass"], entry)
        return Verdict(entry["id"], False, "; ".join(entry["restrictions"]) or entry["licenseClass"], entry["licenseClass"], entry)

    def models_for(self, mode: str, tier: str) -> list[dict]:
        return [m for m in self.models if m["mode"] == mode and TIERS.index(m["tier"]) <= TIERS.index(tier)]

    def choose(self, mode: str, tier: str, vram_gb: float = 0.0, env: dict | None = None) -> Choice:
        """The model a machine of this tier would use for a mode: primary first, then fallbacks, filtered by VRAM and Commercial-safe mode."""
        cands = [m for m in self.models if m["mode"] == mode and m["role"] in ("primary", "fallback")]
        fits, blocked, too_big = [], [], []
        for m in cands:
            if TIERS.index(m["tier"]) > TIERS.index(tier) or (m["vramGb"] is not None and m["vramGb"] > vram_gb + 1e-9):
                too_big.append(m)
                continue
            v = self.entry_allowed(m, env)
            (fits if v.allowed else blocked).append(m)
        if fits:
            return Choice(mode, fits[0], fits[1:], f'{fits[0]["name"]} ({fits[0]["role"]}) fits tier {tier}')
        why = []
        if blocked:
            why.append("blocked by Commercial-safe mode: " + ", ".join(m["name"] for m in blocked))
        if too_big:
            need = min((m for m in too_big), key=lambda m: TIERS.index(m["tier"]))
            why.append(f'needs tier {need["tier"]} ({TIER_LABELS[need["tier"]]}) for {need["name"]}; this machine is {tier}')
        return Choice(mode, None, [], "; ".join(why) or f"no model is registered for {mode}")


def _cli() -> None:  # python -m zeros_worker.registry judge NAME...   (used by the parity test against the TypeScript registry)
    import sys
    reg = Registry.load()
    if len(sys.argv) >= 3 and sys.argv[1] == "judge":
        out = []
        for n in sys.argv[2:]:
            v = reg.judge(n)
            out.append({"name": n, "allowed": v.allowed, "reason": v.reason, "licenseClass": v.license_class, "id": v.entry["id"] if v.entry else None})
        print(json.dumps(out))


if __name__ == "__main__":
    _cli()
