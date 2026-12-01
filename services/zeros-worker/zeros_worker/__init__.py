"""Zeros worker: the optional self-hosted second backend (spec parts 3 and 7).

A VRAM-aware job scheduler, hardware tiers, an asset store, a model manager and the Song, 3D and Video pipelines. It runs on CPU for
everything that is signal processing or geometry (mastering, mesh repair, video assembly) and calls model backends (ACE-Step, TRELLIS.2,
LTX, Wan ...) only through configured runners. No paid API is required; the language-model planner reuses the engine keys the app already has.
"""
__version__ = "1.0.0"
CODE_VERSION = "zeros-worker-1"   # part of every result-cache key: bump it when a pipeline's output would change
