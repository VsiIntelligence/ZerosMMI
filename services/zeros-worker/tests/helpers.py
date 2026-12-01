import json
import re
import subprocess
import tempfile

import numpy as np


def ebur128(path: str) -> tuple[float, float]:
    """Integrated loudness and true peak as measured by ffmpeg's own ebur128 filter: the independent reference for everything the worker measures."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True)
    tail = r.stderr[r.stderr.rfind("Summary:"):]
    return float(re.search(r"I:\s+(-?[\d.]+) LUFS", tail).group(1)), float(re.search(r"Peak:\s+(-?[\d.]+) dBFS", tail).group(1))


def probe(path: str) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", path], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def tmpdir():
    return tempfile.TemporaryDirectory()


def tone(seconds=6, fs=48000, amp=0.3, f0=440.0, stereo=True, mod=True):
    t = np.arange(int(fs * seconds)) / fs
    x = amp * np.sin(2 * np.pi * f0 * t) * ((0.6 + 0.4 * np.sin(2 * np.pi * 0.5 * t)) if mod else 1.0)
    return np.stack([x, 0.8 * amp * np.sin(2 * np.pi * 997 * t)], axis=1) if stereo else x[:, None]
