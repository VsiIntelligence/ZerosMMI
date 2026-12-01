"""Classical image repair for Image mode (spec 4.3, P0: mask, inpaint, outpaint). No generative model: these run on any CPU.

telea        OpenCV's fast-marching inpainting (Telea 2004): smooth fills, good for small holes.
exemplar     Criminisi-style exemplar-based inpainting (2004): the hole is filled from its boundary inwards, in priority
             order (confidence x data term), copying the best-matching fully known patch. Texture and repeated structure
             survive. The iteration cap is reported when it binds, so a draft is never passed off as complete.
outpaint     extends the canvas with a reflected border and fills the new border exemplar-style.
png_add_text stores the provenance comment in a PNG tEXt chunk: the AI-generation label the spec asks for.

What this cannot do: invent content that is not visible somewhere in the picture. Generative inpainting needs an image model.
"""
from __future__ import annotations

import struct
import zlib

import cv2
import numpy as np


def telea(img: np.ndarray, mask: np.ndarray, radius: int = 5) -> np.ndarray:
    return cv2.inpaint(img, (np.asarray(mask) > 0).astype(np.uint8) * 255, radius, cv2.INPAINT_TELEA)


def exemplar(img: np.ndarray, mask: np.ndarray, patch: int = 9, max_iter: int = 6000) -> tuple[np.ndarray, dict]:
    """Returns (repaired image, info). info['remaining'] counts hole pixels still unfilled (0 when complete)."""
    h = patch // 2
    pad = h + 1
    I = cv2.copyMakeBorder(img.astype(np.float32), pad, pad, pad, pad, cv2.BORDER_REFLECT_101)
    F = cv2.copyMakeBorder((np.asarray(mask) > 0).astype(np.uint8), pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0).astype(bool)
    C = (~F).astype(np.float32)                                # confidence: 1 known, 0 unknown
    it = 0
    kernel = np.ones((3, 3), np.uint8)
    while F.any() and it < max_iter:
        it += 1
        known = (~F).astype(np.uint8)
        front = F & (cv2.dilate(known, kernel) > 0)
        if not front.any():
            break
        Cp = cv2.boxFilter(C, -1, (patch, patch), normalize=True)
        gray = cv2.cvtColor(np.clip(I, 0, 255).astype(np.uint8), cv2.COLOR_BGR2GRAY).astype(np.float32)
        ix, iy = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
        Ff = F.astype(np.float32)
        nx, ny = cv2.Sobel(Ff, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(Ff, cv2.CV_32F, 0, 1, ksize=3)
        nmag = np.hypot(nx, ny) + 1e-9
        D = np.abs(-iy * (nx / nmag) + ix * (ny / nmag)) / 255.0    # |isophote . front normal|
        P = np.where(front, Cp * (D + 1e-3), -1.0)
        y, x = np.unravel_index(int(np.argmax(P)), P.shape)
        y0, y1, x0, x1 = y - h, y + h + 1, x - h, x + h + 1
        tgt = I[y0:y1, x0:x1]
        tmask = (C[y0:y1, x0:x1] > 0).astype(np.uint8) * 255
        ys, xs = np.nonzero(F)
        ry0, ry1 = max(0, ys.min() - 3 * patch), min(I.shape[0], ys.max() + 3 * patch)
        rx0, rx1 = max(0, xs.min() - 3 * patch), min(I.shape[1], xs.max() + 3 * patch)
        search = I[ry0:ry1, rx0:rx1]
        ssd = cv2.matchTemplate(search, tgt, cv2.TM_SQDIFF, mask=tmask)
        unknown = cv2.matchTemplate(F[ry0:ry1, rx0:rx1].astype(np.float32), np.ones((patch, patch), np.float32), cv2.TM_CCORR)
        ssd = np.where(unknown > 0.5, np.inf, ssd)                # sources must be fully known
        sy, sx = np.unravel_index(int(np.argmin(ssd)), ssd.shape)
        src = I[ry0 + sy:ry0 + sy + patch, rx0 + sx:rx0 + sx + patch]
        fill = F[y0:y1, x0:x1]
        I[y0:y1, x0:x1][fill] = src[fill]
        C[y0:y1, x0:x1][fill] = Cp[y, x]
        F[y0:y1, x0:x1][fill] = False
    out = I[pad:-pad, pad:-pad]
    remaining = int(F[pad:-pad, pad:-pad].sum())
    return np.clip(out, 0, 255).astype(np.uint8), {"iterations": it, "remaining": remaining, "iteration_cap_reached": bool(remaining and it >= max_iter)}


def outpaint(img: np.ndarray, left: int, top: int, right: int, bottom: int, method: str = "exemplar", patch: int = 9) -> tuple[np.ndarray, dict]:
    h, w = img.shape[:2]
    canvas = cv2.copyMakeBorder(img, top, bottom, left, right, cv2.BORDER_REFLECT_101)
    mask = np.zeros(canvas.shape[:2], np.uint8)
    mask[:top, :] = 1
    mask[top + h:, :] = 1
    mask[:, :left] = 1
    mask[:, left + w:] = 1
    if method == "telea":
        return telea(canvas, mask), {"iterations": 0, "remaining": 0}
    return exemplar(canvas, mask, patch)


def png_add_text(png: bytes, key: str, value: str) -> bytes:
    """Inserts a tEXt chunk right after IHDR. The CRC covers the chunk type and data, as the PNG format requires."""
    if png[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    out = [png[:8]]
    pos = 8
    done = False
    while pos < len(png):
        (length,) = struct.unpack(">I", png[pos:pos + 4])
        ctype = png[pos + 4:pos + 8]
        out.append(png[pos:pos + 12 + length])
        pos += 12 + length
        if ctype == b"IHDR" and not done:
            data = key.encode("latin-1", "replace") + b"\x00" + value.encode("latin-1", "replace")
            chunk = b"tEXt" + data
            out.append(struct.pack(">I", len(data)) + chunk + struct.pack(">I", zlib.crc32(chunk) & 0xFFFFFFFF))
            done = True
    return b"".join(out)


def png_text(png: bytes) -> dict[str, str]:
    """The tEXt chunks of a PNG, for checking that provenance was written."""
    out, pos = {}, 8
    while pos < len(png):
        (length,) = struct.unpack(">I", png[pos:pos + 4])
        ctype = png[pos + 4:pos + 8]
        if ctype == b"tEXt":
            k, _, v = png[pos + 8:pos + 8 + length].partition(b"\x00")
            out[k.decode("latin-1")] = v.decode("latin-1")
        pos += 12 + length
    return out
