"""Image repair job (spec 4.3): inpaint a masked region, or outpaint the canvas. Classical algorithms; provenance is written into the PNG."""
from __future__ import annotations

import asyncio
import os

import cv2
import numpy as np

from .. import provenance
from ..image import inpaint as IP
from .base import BadParams, need_str, num, one_of

MAX_SIDE = 1024
MAX_PAD = 512


def _read(path: str) -> np.ndarray:
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None:
        raise BadParams("the picture could not be read")
    if max(img.shape[:2]) > MAX_SIDE:
        raise BadParams(f"the picture is larger than {MAX_SIDE} px on a side")
    return img


async def image_runner(ctx, raw: dict) -> dict:
    up = need_str(raw, "upload_id", 32)
    op = one_of(raw, "operation", ("inpaint", "outpaint"), "inpaint")
    method = one_of(raw, "method", ("exemplar", "telea"), "exemplar")
    img = _read(ctx.extras["resolve_upload"](up))
    prov = provenance.manifest(ctx.id, "image_edit", f"classical-{method}", [], {"operation": op, "method": method})
    comment = provenance.comment(prov)
    if op == "inpaint":
        m = cv2.imread(ctx.extras["resolve_upload"](need_str(raw, "mask_upload_id", 32)), cv2.IMREAD_GRAYSCALE)
        if m is None or m.shape[:2] != img.shape[:2]:
            raise BadParams("the mask must be a picture of the same size as the image (white marks what to fill)")
        mask = (m > 127).astype(np.uint8)
        if not mask.any():
            raise BadParams("the mask marks nothing to fill (white marks what to fill)")

        def work():
            if method == "telea":
                return IP.telea(img, mask), {"iterations": 0, "remaining": 0}
            return IP.exemplar(img, mask)
    else:
        pad = raw.get("pad") or {}
        sides = {k: int(num({"v": pad.get(k, 0)}, "v", 0, MAX_PAD)) for k in ("left", "top", "right", "bottom")}
        if not any(sides.values()):
            raise BadParams("outpaint needs at least one of left, top, right or bottom above 0")

        def work():
            return IP.outpaint(img, sides["left"], sides["top"], sides["right"], sides["bottom"], method)
    out, info = await asyncio.to_thread(work)
    png = IP.png_add_text(cv2.imencode(".png", out)[1].tobytes(), "Comment", comment)
    path = os.path.join(ctx.workdir, "image-edit.png")
    with open(path, "wb") as f:
        f.write(png)
    status = "final" if info.get("remaining", 0) == 0 else "draft"
    report = {"operation": op, "method": method, "size_in": list(img.shape[:2]), "size_out": list(out.shape[:2]), **info, "status": status,
              "limits": "classical fill: copies visible texture, cannot invent scenes; generative inpainting needs an image model"}
    asset = ctx.asset(path, "image", "image/png", {"models": [], "backend": f"classical-{method}", "provenance": prov, "report": report})
    notes = [report["limits"]]
    if status == "draft":
        notes.append(f"{info['remaining']} pixels were not filled before the iteration cap ({info['iterations']} iterations)")
    return {"status": status, "assets": {"png": asset["id"]}, "report": report, "notes": notes}
