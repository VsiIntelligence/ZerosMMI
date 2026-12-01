"""Triangle meshes: the data type, measurements, parametric primitives, and readers and writers for OBJ, STL, PLY, GLB, 3MF and USDZ.

Only numpy is needed. glTF output carries the full PBR set (base colour, normal, metallic-roughness, occlusion, optional emissive) as embedded PNGs and the
provenance manifest in asset.extras. FBX is not written: it needs a proprietary SDK or Blender; use GLB or OBJ.
"""
from __future__ import annotations

import io
import json
import math
import os
import re
import struct
import zipfile
from dataclasses import dataclass, field

import numpy as np


@dataclass
class Mesh:
    v: np.ndarray                       # (n, 3) float64
    f: np.ndarray                       # (m, 3) int64
    colors: np.ndarray | None = None    # (n, 3) uint8 per vertex
    uv: np.ndarray | None = None        # (n, 2) per vertex (vertices are split along UV seams)
    name: str = "mesh"
    meta: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.v = np.asarray(self.v, dtype=np.float64).reshape(-1, 3)
        self.f = np.asarray(self.f, dtype=np.int64).reshape(-1, 3)

    def copy(self) -> "Mesh":
        return Mesh(self.v.copy(), self.f.copy(), None if self.colors is None else self.colors.copy(), None if self.uv is None else self.uv.copy(), self.name, dict(self.meta))

    # ------------------------------------------------------------------ measures
    def face_normals(self, unit: bool = True) -> np.ndarray:
        a, b, c = self.v[self.f[:, 0]], self.v[self.f[:, 1]], self.v[self.f[:, 2]]
        n = np.cross(b - a, c - a)
        if unit:
            ln = np.linalg.norm(n, axis=1, keepdims=True)
            n = n / np.maximum(ln, 1e-300)
        return n

    def face_areas(self) -> np.ndarray:
        return 0.5 * np.linalg.norm(self.face_normals(unit=False), axis=1)

    def area(self) -> float:
        return float(self.face_areas().sum())

    def volume(self) -> float:
        """Signed volume (positive when the faces wind outward)."""
        a, b, c = self.v[self.f[:, 0]], self.v[self.f[:, 1]], self.v[self.f[:, 2]]
        return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)

    def vertex_normals(self) -> np.ndarray:
        fn = self.face_normals(unit=False)
        vn = np.zeros_like(self.v)
        for k in range(3):
            np.add.at(vn, self.f[:, k], fn)
        return vn / np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-300)

    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        return self.v.min(axis=0), self.v.max(axis=0)

    def extent(self) -> np.ndarray:
        lo, hi = self.bounds()
        return hi - lo

    def drop_unused(self) -> "Mesh":
        used = np.unique(self.f)
        remap = -np.ones(len(self.v), dtype=np.int64)
        remap[used] = np.arange(len(used))
        return Mesh(self.v[used], remap[self.f], None if self.colors is None else self.colors[used], None if self.uv is None else self.uv[used], self.name, dict(self.meta))


# ---------------------------------------------------------------------------------------------------------- primitives
def uv_sphere(r: float = 1.0, nu: int = 32, nv: int = 16, name: str = "sphere") -> Mesh:
    th = np.linspace(0, np.pi, nv + 1)[1:-1]
    ph = np.linspace(0, 2 * np.pi, nu, endpoint=False)
    verts = [[0, 0, r]] + [[r * math.sin(t) * math.cos(p), r * math.sin(t) * math.sin(p), r * math.cos(t)] for t in th for p in ph] + [[0, 0, -r]]
    faces = []
    for j in range(nu):
        faces.append([0, 1 + j, 1 + (j + 1) % nu])
    for i in range(nv - 2):
        for j in range(nu):
            a, b = 1 + i * nu + j, 1 + i * nu + (j + 1) % nu
            faces += [[a, a + nu, b], [b, a + nu, b + nu]]
    last, base = len(verts) - 1, 1 + (nv - 2) * nu
    for j in range(nu):
        faces.append([last, base + (j + 1) % nu, base + j])
    return Mesh(np.array(verts), np.array(faces), name=name)


def box(size=(1.0, 1.0, 1.0), div: int = 1, name: str = "box") -> Mesh:
    sx, sy, sz = [s / 2 for s in size]
    g = np.linspace(-1, 1, div + 1)
    verts, faces = [], []
    for axis, sign in ((0, 1), (0, -1), (1, 1), (1, -1), (2, 1), (2, -1)):
        base = len(verts)
        u_ax, v_ax = [a for a in range(3) if a != axis]
        for a in g:
            for b in g:
                p = [0.0, 0.0, 0.0]
                p[axis], p[u_ax], p[v_ax] = sign, a, b
                verts.append([p[0] * sx, p[1] * sy, p[2] * sz])
        n = div + 1
        for i in range(div):
            for j in range(div):
                a, b, c, d = base + i * n + j, base + i * n + j + 1, base + (i + 1) * n + j, base + (i + 1) * n + j + 1
                tri = [[a, b, d], [a, d, c]]
                nrm = np.cross(np.array(verts[b]) - np.array(verts[a]), np.array(verts[d]) - np.array(verts[a]))
                out = np.zeros(3)
                out[axis] = sign
                faces += tri if float(np.dot(nrm, out)) > 0 else [[t[0], t[2], t[1]] for t in tri]
    from .repair import weld
    return weld(Mesh(np.array(verts), np.array(faces), name=name))


def torus(R: float = 1.0, r: float = 0.35, nu: int = 40, nv: int = 20, name: str = "torus") -> Mesh:
    u = np.linspace(0, 2 * np.pi, nu, endpoint=False)
    v = np.linspace(0, 2 * np.pi, nv, endpoint=False)
    uu, vv = np.meshgrid(u, v, indexing="ij")
    P = np.stack([(R + r * np.cos(vv)) * np.cos(uu), (R + r * np.cos(vv)) * np.sin(uu), r * np.sin(vv)], axis=-1).reshape(-1, 3)
    faces = []
    for i in range(nu):
        for j in range(nv):
            a, b = i * nv + j, i * nv + (j + 1) % nv
            c, d = ((i + 1) % nu) * nv + j, ((i + 1) % nu) * nv + (j + 1) % nv
            faces += [[a, c, b], [b, c, d]]
    return Mesh(P, np.array(faces), name=name)


def lathe(profile: list[tuple[float, float]], segments: int = 36, name: str = "lathe") -> Mesh:
    """Surface of revolution about Z from (radius, height) points, closed at both ends (a vase, a cup, a column)."""
    prof = [(max(r, 0.0), z) for r, z in profile]
    ph = np.linspace(0, 2 * np.pi, segments, endpoint=False)
    verts, rings = [], []
    for r, z in prof:
        if r <= 1e-9:
            rings.append([len(verts)])
            verts.append([0, 0, z])
        else:
            rings.append(list(range(len(verts), len(verts) + segments)))
            verts += [[r * math.cos(p), r * math.sin(p), z] for p in ph]
    faces = []
    for a, b in zip(rings[:-1], rings[1:]):
        for j in range(segments):
            j2 = (j + 1) % segments
            if len(a) == 1 and len(b) > 1:
                faces.append([a[0], b[j2], b[j]])
            elif len(b) == 1 and len(a) > 1:
                faces.append([b[0], a[j], a[j2]])
            elif len(a) > 1 and len(b) > 1:
                faces += [[a[j], b[j2], b[j]], [a[j], a[j2], b[j2]]]
    m = Mesh(np.array(verts), np.array(faces), name=name)
    if m.volume() < 0:
        m.f = m.f[:, ::-1].copy()
    return m


def cylinder(r: float = 0.5, h: float = 1.0, segments: int = 36, name: str = "cylinder") -> Mesh:
    return lathe([(0, -h / 2), (r, -h / 2), (r, h / 2), (0, h / 2)], segments, name)


def cone(r: float = 0.5, h: float = 1.0, segments: int = 36, name: str = "cone") -> Mesh:
    return lathe([(0, -h / 2), (r, -h / 2), (0, h / 2)], segments, name)


def vase(h: float = 1.4, r: float = 0.5, segments: int = 48, name: str = "vase") -> Mesh:
    zs = np.linspace(0, 1, 18)
    prof = [(0, 0)] + [(r * (0.45 + 0.55 * math.sin(math.pi * (0.15 + 0.85 * z) ** 0.9) - 0.25 * z * z), h * z) for z in zs[1:-1]] + [(r * 0.38, h * 0.97), (r * 0.42, h)]
    prof += [(0, h)]
    return lathe(prof, segments, name)


def capsule(r: float = 0.4, h: float = 1.0, segments: int = 32, name: str = "capsule") -> Mesh:
    prof = [(0, -h / 2 - r)] + [(r * math.sin(a), -h / 2 - r * math.cos(a)) for a in np.linspace(0.15, np.pi / 2, 7)] + [(r * math.sin(a), h / 2 - r * math.cos(a)) for a in np.linspace(np.pi / 2, np.pi - 0.15, 7)] + [(0, h / 2 + r)]
    return lathe(prof, segments, name)


def displace(m: Mesh, amount: float, seed: int = 0, freq: float = 2.0) -> Mesh:
    """Smooth value-noise displacement along the normals: organic variation for blockouts and corpora."""
    rng = np.random.default_rng(seed)
    k = rng.normal(size=(3, 3)) * freq
    ph = rng.random(3) * 6.28
    d = sum(np.sin(m.v @ k[i] + ph[i]) for i in range(3)) / 3
    out = m.copy()
    out.v = m.v + m.vertex_normals() * (d[:, None] * amount)
    return out


# ---------------------------------------------------------------------------------------------------------- readers
def load(path: str) -> Mesh:
    ext = os.path.splitext(path)[1].lower()
    with open(path, "rb") as fh:
        data = fh.read()
    name = os.path.splitext(os.path.basename(path))[0]
    if ext == ".obj":
        return read_obj(data.decode("utf-8", "replace"), name)
    if ext == ".stl":
        return read_stl(data, name)
    if ext == ".ply":
        return read_ply(data, name)
    if ext in (".glb", ".gltf"):
        return read_glb(data, name)
    if ext == ".3mf":
        return read_3mf(data, name)
    raise ValueError(f"unsupported mesh format {ext!r}: use OBJ, STL, PLY, GLB or 3MF")


def read_obj(text: str, name: str = "obj") -> Mesh:
    v, vt, faces, ftex = [], [], [], []
    for line in text.splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == "v" and len(p) >= 4:
            v.append([float(x) for x in p[1:4]])
        elif p[0] == "vt" and len(p) >= 3:
            vt.append([float(p[1]), float(p[2])])
        elif p[0] == "f" and len(p) >= 4:
            idx = []
            for tok in p[1:]:
                a = tok.split("/")
                vi = int(a[0])
                ti = int(a[1]) if len(a) > 1 and a[1] else None
                idx.append((vi - 1 if vi > 0 else len(v) + vi, None if ti is None else (ti - 1 if ti > 0 else len(vt) + ti)))
            for k in range(1, len(idx) - 1):                       # fan-triangulate polygons
                faces.append([idx[0][0], idx[k][0], idx[k + 1][0]])
                ftex.append([idx[0][1], idx[k][1], idx[k + 1][1]])
    if not v or not faces:
        raise ValueError("the OBJ has no vertices or faces")
    m = Mesh(np.array(v), np.array(faces), name=name)
    if vt and all(t is not None for tri in ftex for t in tri):
        uv = np.zeros((len(v), 2))
        seen: dict[tuple[int, int], int] = {}
        verts, newf = list(range(len(v))), []
        uvs = {i: None for i in range(len(v))}
        out_v, out_uv, out_f = [], [], []
        for tri, tt in zip(faces, ftex):
            row = []
            for vi, ti in zip(tri, tt):
                key = (vi, ti)
                if key not in seen:
                    seen[key] = len(out_v)
                    out_v.append(v[vi])
                    out_uv.append(vt[ti])
                row.append(seen[key])
            out_f.append(row)
        m = Mesh(np.array(out_v), np.array(out_f), uv=np.array(out_uv), name=name)
    return m


def read_stl(data: bytes, name: str = "stl") -> Mesh:
    if len(data) >= 84 and len(data) == 84 + 50 * struct.unpack("<I", data[80:84])[0]:
        n = struct.unpack("<I", data[80:84])[0]
        rec = np.frombuffer(data[84:], dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]), count=n)
        tri = rec["v"].astype(np.float64).reshape(-1, 3)
    else:
        txt = data.decode("utf-8", "replace")
        tri = np.array([[float(x) for x in m.groups()] for m in re.finditer(r"vertex\s+(\S+)\s+(\S+)\s+(\S+)", txt)], dtype=np.float64)
        if len(tri) == 0 or len(tri) % 3:
            raise ValueError("the STL has no triangles")
    from .repair import weld
    return weld(Mesh(tri, np.arange(len(tri)).reshape(-1, 3), name=name), tol=1e-7)


def read_ply(data: bytes, name: str = "ply") -> Mesh:
    end = data.index(b"end_header") + len(b"end_header")
    end += 2 if data[end:end + 2] == b"\r\n" else 1
    head = data[:end].decode("ascii", "replace").splitlines()
    fmt = next(l.split()[1] for l in head if l.startswith("format"))
    nv = int(next(l.split()[2] for l in head if l.startswith("element vertex")))
    nf = int(next(l.split()[2] for l in head if l.startswith("element face")))
    props = [l.split() for l in head if l.startswith("property") and "list" not in l][:]
    vprops = []
    sect = None
    for l in head:
        if l.startswith("element"):
            sect = l.split()[1]
        elif l.startswith("property") and sect == "vertex":
            vprops.append(l.split())
    if fmt == "ascii":
        rows = [r.split() for r in data[end:].decode("ascii", "replace").splitlines() if r.strip()]
        names = [p[2] for p in vprops]
        vv = np.array([[float(x) for x in r[:len(names)]] for r in rows[:nv]])
        v = vv[:, [names.index("x"), names.index("y"), names.index("z")]]
        faces = []
        for r in rows[nv:nv + nf]:
            k = int(r[0])
            idx = [int(x) for x in r[1:1 + k]]
            faces += [[idx[0], idx[i], idx[i + 1]] for i in range(1, k - 1)]
        return Mesh(v, np.array(faces), name=name)
    if fmt != "binary_little_endian":
        raise ValueError("only ascii and binary_little_endian PLY files are supported")
    tmap = {"float": "<f4", "float32": "<f4", "double": "<f8", "float64": "<f8", "uchar": "u1", "uint8": "u1", "char": "i1", "int": "<i4", "int32": "<i4", "uint": "<u4", "uint32": "<u4", "short": "<i2", "ushort": "<u2"}
    dt = np.dtype([(p[2], tmap[p[1]]) for p in vprops])
    arr = np.frombuffer(data[end:end + nv * dt.itemsize], dtype=dt, count=nv)
    v = np.stack([arr["x"], arr["y"], arr["z"]], axis=1).astype(np.float64)
    pos, faces = end + nv * dt.itemsize, []
    fl = next(l.split() for l in head if l.startswith("property list"))
    ct, it = np.dtype(tmap[fl[2]]), np.dtype(tmap[fl[3]])
    for _ in range(nf):
        k = int(np.frombuffer(data[pos:pos + ct.itemsize], ct)[0])
        pos += ct.itemsize
        idx = np.frombuffer(data[pos:pos + k * it.itemsize], it).astype(np.int64)
        pos += k * it.itemsize
        faces += [[idx[0], idx[i], idx[i + 1]] for i in range(1, k - 1)]
    return Mesh(v, np.array(faces), name=name)


_CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def read_glb(data: bytes, name: str = "glb") -> Mesh:
    if data[:4] != b"glTF":
        raise ValueError("not a GLB file")
    pos, js, binc = 12, None, b""
    while pos + 8 <= len(data):
        ln, ty = struct.unpack("<II", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + ln]
        if ty == 0x4E4F534A:
            js = json.loads(body.decode("utf-8"))
        elif ty == 0x004E4942:
            binc = body
        pos += 8 + ln
    if js is None:
        raise ValueError("the GLB has no JSON chunk")

    def acc(i: int) -> np.ndarray:
        a = js["accessors"][i]
        bv = js["bufferViews"][a["bufferView"]]
        n, nc = a["count"], _NC[a["type"]]
        dt = np.dtype(_CT[a["componentType"]])
        off = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        stride = bv.get("byteStride") or nc * dt.itemsize
        if stride == nc * dt.itemsize:
            out = np.frombuffer(binc, dt, n * nc, off).reshape(n, nc)
        else:
            out = np.stack([np.frombuffer(binc, dt, nc, off + k * stride) for k in range(n)])
        return out.reshape(n) if nc == 1 else out

    V, F, UV, off = [], [], [], 0
    for mesh in js.get("meshes", []):
        for pr in mesh["primitives"]:
            p = acc(pr["attributes"]["POSITION"]).astype(np.float64)
            idx = acc(pr["indices"]).astype(np.int64).reshape(-1, 3) if "indices" in pr else np.arange(len(p)).reshape(-1, 3)
            V.append(p); F.append(idx + off)
            UV.append(acc(pr["attributes"]["TEXCOORD_0"]).astype(np.float64) if "TEXCOORD_0" in pr["attributes"] else np.zeros((len(p), 2)))
            off += len(p)
    if not V:
        raise ValueError("the GLB has no meshes")
    has_uv = any("TEXCOORD_0" in pr["attributes"] for m in js["meshes"] for pr in m["primitives"])
    return Mesh(np.vstack(V), np.vstack(F), uv=np.vstack(UV) if has_uv else None, name=name, meta={"extras": js.get("asset", {}).get("extras", {})})


def read_3mf(data: bytes, name: str = "3mf") -> Mesh:
    import xml.etree.ElementTree as ET
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        root = ET.fromstring(z.read("3D/3dmodel.model"))
    ns = {"m": root.tag.split("}")[0].strip("{")}
    V, F, off = [], [], 0
    for obj in root.findall(".//m:object", ns):
        mesh = obj.find("m:mesh", ns)
        if mesh is None:
            continue
        vs = np.array([[float(x.get(a)) for a in "xyz"] for x in mesh.findall("m:vertices/m:vertex", ns)])
        ts = np.array([[int(t.get(a)) for a in ("v1", "v2", "v3")] for t in mesh.findall("m:triangles/m:triangle", ns)])
        V.append(vs); F.append(ts + off); off += len(vs)
    if not V:
        raise ValueError("the 3MF has no mesh objects")
    return Mesh(np.vstack(V), np.vstack(F), name=name)


# ---------------------------------------------------------------------------------------------------------- writers
def write_obj(path: str, m: Mesh, mtl: str | None = None) -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"# {m.name}: {len(m.v)} vertices, {len(m.f)} triangles (Zeros worker)\n")
        if mtl:
            f.write(f"mtllib {mtl}\nusemtl material0\n")
        for p in m.v:
            f.write(f"v {p[0]:.7g} {p[1]:.7g} {p[2]:.7g}\n")
        if m.uv is not None:
            for u in m.uv:
                f.write(f"vt {u[0]:.6f} {u[1]:.6f}\n")
        for t in m.f + 1:
            f.write(f"f {t[0]}/{t[0]} {t[1]}/{t[1]} {t[2]}/{t[2]}\n" if m.uv is not None else f"f {t[0]} {t[1]} {t[2]}\n")


def write_stl(path: str, m: Mesh) -> None:
    n = m.face_normals()
    rec = np.zeros(len(m.f), dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]))
    rec["n"], rec["v"] = n, m.v[m.f]
    with open(path, "wb") as f:
        f.write(b"Zeros worker binary STL".ljust(80, b" ") + struct.pack("<I", len(m.f)) + rec.tobytes())


def write_ply(path: str, m: Mesh) -> None:
    head = f"ply\nformat binary_little_endian 1.0\nelement vertex {len(m.v)}\nproperty float x\nproperty float y\nproperty float z\nelement face {len(m.f)}\nproperty list uchar int vertex_indices\nend_header\n"
    with open(path, "wb") as f:
        f.write(head.encode("ascii"))
        f.write(m.v.astype("<f4").tobytes())
        rec = np.zeros(len(m.f), dtype=np.dtype([("n", "u1"), ("i", "<i4", 3)]))
        rec["n"], rec["i"] = 3, m.f
        f.write(rec.tobytes())


def _png(img: np.ndarray) -> bytes:
    import cv2
    ok, buf = cv2.imencode(".png", cv2.cvtColor(img, cv2.COLOR_RGB2BGR) if img.ndim == 3 else img)
    if not ok:
        raise ValueError("PNG encoding failed")
    return buf.tobytes()


def write_glb(path: str, m: Mesh, maps: dict[str, np.ndarray] | None = None, provenance: dict | None = None) -> None:
    """Binary glTF 2.0 with positions, normals, UVs, indices and (when `maps` is given) the PBR textures: albedo, normal, roughness, metallic, ao, optional emissive (RGB uint8)."""
    pos = m.v.astype("<f4")
    nrm = m.vertex_normals().astype("<f4")
    idx = m.f.astype("<u4").reshape(-1)
    chunks: list[tuple[bytes, dict]] = []

    def add(raw: bytes, target: int | None) -> int:
        pad = (-len(raw)) % 4
        bv = {"buffer": 0, "byteOffset": sum(len(c) + ((-len(c)) % 4) for c, _ in chunks), "byteLength": len(raw)}
        if target:
            bv["target"] = target
        chunks.append((raw, bv))
        return len(chunks) - 1

    bvs = {"pos": add(pos.tobytes(), 34962), "nrm": add(nrm.tobytes(), 34962), "idx": add(idx.tobytes(), 34963)}
    accessors = [{"bufferView": bvs["pos"], "componentType": 5126, "count": len(pos), "type": "VEC3", "min": pos.min(axis=0).tolist(), "max": pos.max(axis=0).tolist()},
                 {"bufferView": bvs["nrm"], "componentType": 5126, "count": len(nrm), "type": "VEC3"},
                 {"bufferView": bvs["idx"], "componentType": 5125, "count": len(idx), "type": "SCALAR"}]
    attrs = {"POSITION": 0, "NORMAL": 1}
    if m.uv is not None:
        uv = m.uv.astype("<f4")
        uv[:, 1] = 1.0 - uv[:, 1]                                              # glTF's texture origin is the top left
        accessors.append({"bufferView": add(uv.tobytes(), 34962), "componentType": 5126, "count": len(uv), "type": "VEC2"})
        attrs["TEXCOORD_0"] = 3
    images, textures, material = [], [], {"pbrMetallicRoughness": {"metallicFactor": 1.0, "roughnessFactor": 1.0}}
    if maps and m.uv is not None:
        def tex(img: np.ndarray) -> int:
            images.append({"bufferView": add(_png(img), None), "mimeType": "image/png"})
            textures.append({"source": len(images) - 1})
            return len(textures) - 1
        h, w = maps["roughness"].shape[:2]
        mr = np.zeros((h, w, 3), np.uint8)
        mr[..., 1], mr[..., 2] = maps["roughness"] if maps["roughness"].ndim == 2 else maps["roughness"][..., 0], maps["metallic"] if maps["metallic"].ndim == 2 else maps["metallic"][..., 0]
        ao = maps["ao"] if maps["ao"].ndim == 2 else maps["ao"][..., 0]
        occ = np.stack([ao, ao, ao], axis=-1)
        material["pbrMetallicRoughness"].update({"baseColorTexture": {"index": tex(maps["albedo"])}, "metallicRoughnessTexture": {"index": tex(mr)}})
        material["normalTexture"] = {"index": tex(maps["normal"])}
        material["occlusionTexture"] = {"index": tex(occ)}
        if "emissive" in maps:
            material["emissiveTexture"] = {"index": tex(maps["emissive"])}
            material["emissiveFactor"] = [1.0, 1.0, 1.0]
    total = sum(len(c) + ((-len(c)) % 4) for c, _ in chunks)
    gltf = {"asset": {"version": "2.0", "generator": "Zeros worker", **({"extras": provenance} if provenance else {})}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": m.name}],
            "meshes": [{"primitives": [{"attributes": attrs, "indices": 2, "material": 0}]}], "materials": [material], "accessors": accessors, "bufferViews": [bv for _, bv in chunks], "buffers": [{"byteLength": total}]}
    if images:
        gltf["images"], gltf["textures"] = images, textures
        gltf["samplers"] = [{"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071}]
        for t in gltf["textures"]:
            t["sampler"] = 0
    jb = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    jb += b" " * ((-len(jb)) % 4)
    bb = b"".join(c + b"\x00" * ((-len(c)) % 4) for c, _ in chunks)
    out = struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(jb) + 8 + len(bb)) + struct.pack("<II", len(jb), 0x4E4F534A) + jb + struct.pack("<II", len(bb), 0x004E4942) + bb
    with open(path, "wb") as f:
        f.write(out)


def write_3mf(path: str, m: Mesh, unit: str = "millimeter", metadata: dict | None = None) -> None:
    """3MF for slicers: one mesh object, the unit stated, metadata (title, designer, description) as the format defines."""
    verts = "".join(f'<vertex x="{p[0]:.6f}" y="{p[1]:.6f}" z="{p[2]:.6f}"/>' for p in m.v)
    tris = "".join(f'<triangle v1="{t[0]}" v2="{t[1]}" v3="{t[2]}"/>' for t in m.f)
    meta = "".join(f'<metadata name="{k}">{str(v).replace("&", "&amp;").replace("<", "&lt;")}</metadata>' for k, v in (metadata or {}).items())
    model = ('<?xml version="1.0" encoding="UTF-8"?><model unit="' + unit + '" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">' + meta +
             f'<resources><object id="1" type="model"><mesh><vertices>{verts}</vertices><triangles>{tris}</triangles></mesh></object></resources><build><item objectid="1"/></build></model>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr("3D/3dmodel.model", model)


def write_usdz(path: str, m: Mesh, maps: dict[str, np.ndarray] | None = None) -> None:
    """USDZ (Apple AR Quick Look): a USDA stage with a UsdPreviewSurface material, stored uncompressed with each file's data 64-byte aligned as the format requires.
    Written to the specification but NOT opened in Quick Look here (no Apple device); structure is checked in the tests."""
    n = m.vertex_normals()
    fvc = ", ".join(["3"] * len(m.f))
    fvi = ", ".join(str(int(i)) for i in m.f.reshape(-1))
    pts = ", ".join(f"({p[0]:.6f}, {p[1]:.6f}, {p[2]:.6f})" for p in m.v)
    nrm = ", ".join(f"({p[0]:.5f}, {p[1]:.5f}, {p[2]:.5f})" for p in n)
    st = ("    texCoord2f[] primvars:st = [" + ", ".join(f"({u[0]:.5f}, {u[1]:.5f})" for u in m.uv) + '] (interpolation = "vertex")\n') if m.uv is not None else ""
    tex = bool(maps) and m.uv is not None
    def shader(name: str, file: str, color_space: str, out: str, kind: str) -> str:
        return (f'            def Shader "{name}" {{\n                uniform token info:id = "UsdUVTexture"\n                asset inputs:file = @textures/{file}@\n                token inputs:sourceColorSpace = "{color_space}"\n'
                f'                float2 inputs:st.connect = </Root/Materials/Mat/stReader.outputs:result>\n                {kind} outputs:{out}\n            }}\n')
    mat = ""
    if tex:
        mat = ('        def Material "Mat" {\n            token outputs:surface.connect = </Root/Materials/Mat/PBR.outputs:surface>\n'
               '            def Shader "stReader" {\n                uniform token info:id = "UsdPrimvarReader_float2"\n                token inputs:varname = "st"\n                float2 outputs:result\n            }\n'
               + shader("albedo", "albedo.png", "sRGB", "rgb", "float3") + shader("normal", "normal.png", "raw", "rgb", "float3") + shader("rough", "roughness.png", "raw", "r", "float") + shader("metal", "metallic.png", "raw", "r", "float") + shader("occ", "ao.png", "raw", "r", "float") +
               '            def Shader "PBR" {\n                uniform token info:id = "UsdPreviewSurface"\n                color3f inputs:diffuseColor.connect = </Root/Materials/Mat/albedo.outputs:rgb>\n                normal3f inputs:normal.connect = </Root/Materials/Mat/normal.outputs:rgb>\n'
               '                float inputs:roughness.connect = </Root/Materials/Mat/rough.outputs:r>\n                float inputs:metallic.connect = </Root/Materials/Mat/metal.outputs:r>\n                float inputs:occlusion.connect = </Root/Materials/Mat/occ.outputs:r>\n                token outputs:surface\n            }\n        }\n')
    else:
        mat = '        def Material "Mat" {\n            token outputs:surface.connect = </Root/Materials/Mat/PBR.outputs:surface>\n            def Shader "PBR" {\n                uniform token info:id = "UsdPreviewSurface"\n                color3f inputs:diffuseColor = (0.7, 0.7, 0.7)\n                float inputs:roughness = 0.6\n                token outputs:surface\n            }\n        }\n'
    usda = ('#usda 1.0\n(\n    defaultPrim = "Root"\n    metersPerUnit = 1\n    upAxis = "Y"\n    doc = "AI-generated by Zeros worker"\n)\n\n'
            'def Xform "Root" (\n    kind = "component"\n)\n{\n    def Mesh "Mesh" (\n        prepend apiSchemas = ["MaterialBindingAPI"]\n    )\n    {\n'
            f'    int[] faceVertexCounts = [{fvc}]\n    int[] faceVertexIndices = [{fvi}]\n    point3f[] points = [{pts}]\n    normal3f[] normals = [{nrm}] (interpolation = "vertex")\n{st}'
            '    rel material:binding = </Root/Materials/Mat>\n        uniform token subdivisionScheme = "none"\n    }\n    def Scope "Materials"\n    {\n' + mat + '    }\n}\n')
    files = [("model.usda", usda.encode("utf-8"))]
    if tex:
        for key, fn in (("albedo", "albedo.png"), ("normal", "normal.png"), ("roughness", "roughness.png"), ("metallic", "metallic.png"), ("ao", "ao.png")):
            files.append((f"textures/{fn}", _png(maps[key])))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        for name, raw in files:
            _add_aligned(z, name, raw)


def _add_aligned(z: zipfile.ZipFile, name: str, raw: bytes) -> None:
    """Stored (uncompressed) entry whose DATA starts on a 64-byte boundary, as USDZ requires: the gap is filled with an extra field in the local header."""
    zi = zipfile.ZipInfo(name)
    zi.compress_type = zipfile.ZIP_STORED
    start = z.fp.tell() + 30 + len(name.encode("utf-8"))
    pad = (-start) % 64
    if pad:
        if pad < 4:
            pad += 64
        zi.extra = struct.pack("<HH", 0x1986, pad - 4) + b"\x00" * (pad - 4)
    z.writestr(zi, raw)


def usdz_alignment(path: str) -> list[tuple[str, int, bool]]:
    """(name, data offset, aligned to 64 and stored) for every entry, read from the LOCAL headers: the check the tests run on written USDZ files."""
    out = []
    with open(path, "rb") as f:
        raw = f.read()
    with zipfile.ZipFile(path) as z:
        for zi in z.infolist():
            o = zi.header_offset
            nlen, elen = struct.unpack("<HH", raw[o + 26:o + 30])
            data_at = o + 30 + nlen + elen
            out.append((zi.filename, data_at, data_at % 64 == 0 and zi.compress_type == zipfile.ZIP_STORED))
    return out


def save(path: str, m: Mesh, maps: dict[str, np.ndarray] | None = None, provenance: dict | None = None) -> None:
    ext = os.path.splitext(path)[1].lower()
    if ext == ".obj":
        write_obj(path, m)
    elif ext == ".stl":
        write_stl(path, m)
    elif ext == ".ply":
        write_ply(path, m)
    elif ext == ".glb":
        write_glb(path, m, maps, provenance)
    elif ext == ".3mf":
        write_3mf(path, m, metadata={"Title": m.name, "Description": "AI-generated by Zeros worker"})
    elif ext == ".usdz":
        write_usdz(path, m, maps)
    else:
        raise ValueError(f"cannot write {ext!r}: use .glb, .obj, .stl, .ply, .3mf or .usdz (FBX needs Blender or the Autodesk SDK)")
