#!/usr/bin/env python3
"""Prepare Unpacking PC game data for PS Vita (LZ4 textures, Unity 2019.4.41f1 schema, Wwise Ogg audio).

Usage:
  python prepare_data.py "<path/to/Unpacking>" "<path/to/copy_to_vita>"
  python prepare_data.py                         (run inside the Unpacking PC folder -> ./copy_to_vita)

Options:
  --ww2ogg PATH   Path to ww2ogg executable (or folder containing it + packed_codebooks_aoTuV_603.bin)
  --jobs N        Parallel workers for Wwise Ogg conversion (default: min(16, cpu_count))
  --skip-audio    Skip Wwise audio export

Prerequisites:
  pip install UnityPy numpy lz4
  ww2ogg + packed_codebooks_aoTuV_603.bin on PATH, beside this script, or via --ww2ogg

RTXS texture pack and RTTS type-tree schema format helpers adapted from xob0t/radical (MIT).
"""
import argparse
import concurrent.futures
import glob
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

try:
    import lz4.block
    import numpy as np
    import UnityPy
    import UnityPy.helpers.Tpk as _UnityTpk
except ImportError as exc:
    sys.exit(f"Missing Python dependency ({exc}). Install with:\n  pip install UnityPy numpy lz4")


# ---- RTXS texture substitution pack writer & verifier (MIT, xob0t/radical format v1) ----

RTXS_MAGIC = b"RTXS"
RTXS_FORMAT = 1
RTXS_NONE = 0xFFFFFFFF
DXT1, DXT5, RGBA8, A8, P8_ABGR = 1, 3, 5, 6, 9
CODEC_NONE, CODEC_LZ4 = 0, 1
LAYOUT_LINEAR, LAYOUT_GXM_SWIZZLED = 0, 1
INLINE, STREAM = 0, 1
BLOCK_FMTS = (DXT1, DXT5)
CONTAINER_NAME = "textures.bin"
STREAMING_CLASSES = ("Texture2D", "AudioClip", "VideoClip", "Mesh", "Texture2DArray", "Texture3D", "Cubemap", "Font")
_STREAM_FIELD_NAMES = ("m_StreamData", "m_Resource", "m_ExternalResources")
_INT32_TYPES = ("unsigned int", "UInt32", "int", "SInt32")
_INT64_TYPES = ("UInt64", "unsigned int64", "FileSize")


@dataclass
class _AssetInfo:
    name: str
    width: int
    height: int
    texture_format: int
    mip_count: int
    complete_image_size: int
    data_kind: int
    stream_path: str | None
    data_offset: int
    data_size: int
    source_sha256: bytes


def _is_pow2(v: int) -> bool:
    return v > 0 and (v & (v - 1)) == 0


def _level_bytes(fmt: int, w: int, h: int) -> int:
    w, h = max(1, w), max(1, h)
    if fmt == DXT1:
        return ((w + 3) // 4) * ((h + 3) // 4) * 8
    if fmt == DXT5:
        return ((w + 3) // 4) * ((h + 3) // 4) * 16
    if fmt == P8_ABGR:
        return 1024 + w * h
    return w * h * (4 if fmt == RGBA8 else 1)


def _chain_bytes(fmt: int, w: int, h: int, mips: int) -> int:
    return sum(_level_bytes(fmt, max(1, w >> m), max(1, h >> m)) for m in range(mips))


def _gxm_chain_levels(w: int, h: int, mips: int) -> int:
    return max(1, min(mips, max(1, min(w, h)).bit_length()))


def _swizzle_elements(data: bytes, bw: int, bh: int, elem_bytes: int) -> bytes:
    side = min(bw, bh)
    if side == 1:
        return bytes(data)
    k = side.bit_length() - 1
    nsq = max(bw, bh) // side
    arr = np.frombuffer(data, dtype=np.uint8).reshape(bh, bw, elem_bytes)
    if bw > bh:
        arr = arr.reshape(side, nsq, side, elem_bytes).transpose(1, 0, 2, 3)
    else:
        arr = arr.reshape(nsq, side, side, elem_bytes)
    arr = arr.reshape((nsq,) + (2,) * k + (2,) * k + (elem_bytes,))
    perm = [0]
    for j in range(k):
        perm.append(1 + k + j)
        perm.append(1 + j)
    perm.append(1 + 2 * k)
    return np.ascontiguousarray(arr.transpose(perm)).tobytes()


def _swizzle_dxt_chain(fmt: int, w: int, h: int, mips: int, data: bytes) -> bytes:
    elem_bytes = 8 if fmt == DXT1 else 16
    gxm_levels = _gxm_chain_levels(w, h, mips)
    out = []
    pos = 0
    for m in range(gxm_levels):
        lw, lh = max(1, w >> m), max(1, h >> m)
        bw, bh = (lw + 3) // 4, (lh + 3) // 4
        n = bw * bh * elem_bytes
        out.append(_swizzle_elements(data[pos : pos + n], bw, bh, elem_bytes))
        pos += n
    if pos < len(data):
        out.append(bytes(data[pos:]))
    return b"".join(out)


def _quantize_palette_rgba(uniq_u32, uniq_rgba, counts, max_colors: int):
    has_zero = bool(uniq_u32.size > 0 and uniq_u32[0] == 0)
    start = 1 if has_zero else 0
    budget = max_colors - start
    sub_u32 = uniq_u32[start:]
    sub_rgba = uniq_rgba[start:]
    sub_w = counts[start:].astype(np.int64)

    def make_box(idxs):
        c = sub_rgba[idxs]
        ranges = (c.max(axis=0) - c.min(axis=0)).astype(np.int64)
        return (int(ranges.max()), int(sub_w[idxs].sum()), -int(idxs[0]), int(ranges.argmax()), idxs)

    boxes = [make_box(np.arange(sub_u32.size, dtype=np.int64))] if sub_u32.size else []
    while len(boxes) < budget:
        best_i, best_key = -1, None
        for i, b in enumerate(boxes):
            if b[0] > 0 and b[4].size >= 2:
                key = (b[0], b[1], b[2])
                if best_key is None or key > best_key:
                    best_key, best_i = key, i
        if best_i < 0:
            break
        _, total_w, _, ch, idxs = boxes.pop(best_i)
        s_idx = idxs[np.lexsort((sub_u32[idxs], sub_rgba[idxs, ch]))]
        cw = np.cumsum(sub_w[s_idx], dtype=np.int64)
        split = max(1, min(int(s_idx.size) - 1, int(np.searchsorted(cw, (total_w + 1) // 2))))
        boxes.append(make_box(s_idx[:split]))
        boxes.append(make_box(s_idx[split:]))

    rep = [np.array([0, 0, 0, 0], dtype=np.uint8)] if has_zero else []
    for _, total_w, _, _, idxs in boxes:
        w_col = sub_w[idxs][:, None]
        mean = np.clip(((sub_rgba[idxs].astype(np.int64) * w_col).sum(axis=0) + total_w // 2) // total_w, 0, 255).astype(np.uint8)
        if has_zero and mean[3] == 0:
            mean[3] = 1
        rep.append(mean)

    pal_u32 = np.unique(np.ascontiguousarray(np.stack(rep, axis=0), dtype=np.uint8).view("<u4")[..., 0])
    pal_rgba = pal_u32.view(np.uint8).reshape(-1, 4)
    lut = np.empty(uniq_u32.size, dtype=np.uint8)
    if has_zero:
        lut[0] = 0
        cand, base_idx = pal_rgba[1:].astype(np.int64), 1
    else:
        cand, base_idx = pal_rgba.astype(np.int64), 0
    for off in range(start, uniq_u32.size, 2048):
        src = uniq_rgba[off : off + 2048].astype(np.int64)
        diff = src[:, None, :] - cand[None, :, :]
        lut[off : off + 2048] = ((diff * diff).sum(axis=2, dtype=np.int64).argmin(axis=1) + base_idx).astype(np.uint8)
    return pal_u32, lut


def _rgb24_chain_to_rgba8(raw: bytes, w: int, h: int, mips: int) -> bytes:
    out = bytearray()
    off = 0
    for m in range(mips):
        mw, mh = max(1, w >> m), max(1, h >> m)
        n = mw * mh
        chunk = np.frombuffer(raw, np.uint8, n * 3, off).reshape(n, 3)
        rgba = np.full((n, 4), 255, np.uint8)
        rgba[:, :3] = chunk
        out.extend(rgba.tobytes())
        off += n * 3
    return bytes(out)


class _PackWriter:
    def __init__(self, build: str):
        self.build = build
        self.items = []

    def add(self, file: str, path_id: int, asset: _AssetInfo, fmt: int, w: int, h: int, mips: int, texels: bytes):
        layout = LAYOUT_GXM_SWIZZLED if fmt in BLOCK_FMTS else LAYOUT_LINEAR
        if layout == LAYOUT_GXM_SWIZZLED:
            texels = _swizzle_dxt_chain(fmt, w, h, mips, texels)
        need = _chain_bytes(fmt, w, h, mips)
        if len(texels) != need:
            raise RuntimeError(f"{asset.name}: expected {need} bytes, got {len(texels)}")
        block = lz4.block.compress(texels, mode="high_compression", compression=9, store_size=False)
        if len(block) < len(texels):
            codec, stored = CODEC_LZ4, block
        else:
            codec, stored = CODEC_NONE, bytes(texels)
        self.items.append((file, path_id, asset, fmt, codec, mips, w, h, stored, need, layout))

    def write_and_verify(self, folder: Path):
        folder.mkdir(parents=True, exist_ok=True)
        names, index = [], {}

        def name_idx(n: str) -> int:
            if n not in index:
                index[n] = len(names)
                names.append(n)
            return index[n]

        for it in self.items:
            name_idx(it[0])
        for it in self.items:
            if it[2].data_kind == STREAM:
                name_idx(it[2].stream_path)
        items = sorted(self.items, key=lambda it: (index[it[0]], it[1]))

        tmp_c = folder / (CONTAINER_NAME + ".tmp")
        records, offset = [], 0
        with open(tmp_c, "wb") as f:
            for file, pid, asset, fmt, codec, mips, w, h, stored, texels, layout in items:
                f.write(stored)
                sha = hashlib.sha256(stored).digest()
                records.append((file, pid, asset, fmt, codec, mips, layout, w, h, offset, len(stored), texels, sha))
                offset += len(stored)

        out = bytearray()
        out += RTXS_MAGIC + struct.pack("<II", RTXS_FORMAT, 0)
        b = self.build.encode("utf-8")
        out += struct.pack("<H", len(b)) + b
        out += struct.pack("<III", 1, len(names), len(records))
        c = CONTAINER_NAME.encode("utf-8")
        out += struct.pack("<H", len(c)) + c + struct.pack("<Q", offset)
        for n in names:
            e = n.encode("utf-8")
            out += struct.pack("<H", len(e)) + e
        for file, pid, a, fmt, codec, mips, layout, w, h, off, size, _tex, sha in records:
            an = a.name.encode("utf-8", "surrogateescape")
            out += struct.pack("<Iq", index[file], pid) + struct.pack("<H", len(an)) + an
            out += struct.pack("<IIiiI", a.width, a.height, a.texture_format, max(1, a.mip_count), a.complete_image_size)
            out += struct.pack("<BB2x", a.data_kind, 0)
            out += struct.pack("<IQQ", index[a.stream_path] if a.data_kind == STREAM else RTXS_NONE, a.data_offset, a.data_size)
            out += a.source_sha256
            out += struct.pack("<BBBBHHIQQ", fmt, codec, mips, layout, w, h, 0, off, size) + sha

        os.replace(tmp_c, folder / CONTAINER_NAME)
        man_path = folder / "manifest.bin"
        man_path.write_bytes(out)

        # Verify every record's SHA-256 and LZ4 decompression round-trip.
        with open(folder / CONTAINER_NAME, "rb") as f:
            for file, pid, a, _fmt, codec, _mips, _layout, _w, _h, off, size, texels, sha in records:
                f.seek(off)
                raw = f.read(size)
                if len(raw) != size or hashlib.sha256(raw).digest() != sha:
                    raise RuntimeError(f"Pack verification failed (SHA-256) for {file}:{pid} ({a.name})")
                if codec == CODEC_LZ4:
                    dec = lz4.block.decompress(raw, uncompressed_size=texels)
                    if len(dec) != texels:
                        raise RuntimeError(f"Pack verification failed (LZ4 size) for {a.name}")

        manifest_sha = hashlib.sha256(bytes(out)).hexdigest()
        return records, manifest_sha


def _find_streams(x):
    if isinstance(x, dict):
        for k, v in x.items():
            if k in _STREAM_FIELD_NAMES and isinstance(v, dict):
                yield v
            else:
                yield from _find_streams(v)
    elif isinstance(x, list):
        for v in x:
            yield from _find_streams(v)


def _typetree_stream_plan(root):
    found = []

    def walk(node):
        if node.m_Name in _STREAM_FIELD_NAMES:
            found.append(node)
            return
        for ch in (node.m_Children or ()):
            walk(ch)

    walk(root)
    if not found:
        return False, 0
    if len(found) != 1 or not root.m_Children or root.m_Children[-1] is not found[0]:
        return True, 0
    sn = found[0]
    if sn.m_Type != "StreamingInfo":
        return True, 0
    ch = sn.m_Children or ()
    if [c.m_Name for c in ch] != ["offset", "size", "path"]:
        return True, 0
    off_sz = 8 if ch[0].m_Type in _INT64_TYPES else (4 if ch[0].m_Type in _INT32_TYPES else 0)
    if not off_sz or ch[1].m_Type not in _INT32_TYPES or ch[2].m_Type != "string":
        return True, 0
    return True, off_sz + 8


def _can_skip_stream_parse(obj, cache):
    r = getattr(obj, "reader", None)
    bs, sz = getattr(obj, "byte_start", -1), getattr(obj, "byte_size", -1)
    if r is None or bs < 0 or sz < 0 or bs + sz > r.Length:
        return False
    st = getattr(obj, "serialized_type", None)
    key = (id(obj.assets_file), obj.type_id, getattr(st, "script_id", None))
    plan = cache.get(key)
    if plan is None:
        gn = getattr(obj, "_get_typetree_node", None)
        try:
            node = gn() if gn is not None else None
        except Exception:
            node = None
        plan = _typetree_stream_plan(node) if node is not None else (True, 0)
        cache[key] = plan
    has_stream, zero_tail = plan
    if not has_stream:
        return True
    if zero_tail and sz >= zero_tail:
        pos = r.Position
        try:
            r.Position = bs + sz - zero_tail
            tail = r.read_bytes(zero_tail)
        finally:
            r.Position = pos
        if tail == b"\x00" * zero_tail:
            return True
    return False


def _skippable_streams(src_data: Path, records) -> set[str]:
    listed = {(r[0].lower(), r[1]): r[2] for r in records}
    skip_ext = (".resS", ".resource", ".dll", ".json", ".txt", ".config", ".info", ".bank", ".mp4", ".bytes")
    names = [
        p.name for p in sorted(src_data.iterdir())
        if p.is_file() and not p.name.endswith(skip_ext)
        and (p.name.startswith(("level", "sharedassets", "resources.assets"))
             or p.name in ("globalgamemanagers", "globalgamemanagers.assets"))
    ]
    refs: dict[str, list[tuple]] = {}
    for name in names:
        env = UnityPy.load(str(src_data / name))
        plan_cache = {}
        for obj in env.objects:
            if obj.assets_file.name != name or obj.type.name not in STREAMING_CLASSES:
                continue
            if obj.type.name == "Texture2D":
                t = obj.read()
                sd = t.m_StreamData
                if sd and sd.size and sd.path:
                    k = sd.path.replace("\\", "/").rsplit("/", 1)[-1].lower()
                    refs.setdefault(k, []).append((name.lower(), obj.path_id, "Texture2D", sd.path, int(sd.offset), int(sd.size)))
                continue
            if _can_skip_stream_parse(obj, plan_cache):
                continue
            d = obj.parse_as_dict()
            for sd in _find_streams(d):
                p = sd.get("path") or sd.get("m_Source")
                off = sd.get("offset", sd.get("m_Offset", 0))
                size = sd.get("size", sd.get("m_Size", 0))
                if p and size:
                    k = p.replace("\\", "/").rsplit("/", 1)[-1].lower()
                    refs.setdefault(k, []).append((name.lower(), obj.path_id, obj.type.name, p, int(off), int(size)))

    out = set()
    for key, lst in refs.items():
        if all(
            cls == "Texture2D"
            and (a := listed.get((fn, pid))) is not None
            and a.data_kind == STREAM
            and a.stream_path == sp
            and a.data_offset == off
            and a.data_size == sz
            for fn, pid, cls, sp, off, sz in lst
        ):
            out.add(key)
    return out


def build_texpack(src_data: Path, out_dir: Path) -> set[str]:
    t0 = time.time()
    w = _PackWriter("unpacking")
    ALPHA8, RGB24, RGBA32, U_DXT1, U_DXT5 = 1, 3, 4, 10, 12
    stats = {"P8": 0, "P8q": 0, "A8": 0, "RGBA8": 0, "DXT": 0, "skipped": 0}

    files = sorted(
        p for p in src_data.iterdir()
        if p.is_file() and p.stat().st_size > 64 and (p.suffix == ".assets" or p.name.startswith("level"))
    )
    for p in files:
        env = UnityPy.load(str(p))
        for obj in env.objects:
            if obj.type.name != "Texture2D":
                continue
            t = obj.read_typetree()
            W, H, fmt = t["m_Width"], t["m_Height"], t["m_TextureFormat"]
            mips = max(1, t.get("m_MipCount", 1))
            if max(W, H) > 4096 or W <= 0 or H <= 0 or t.get("m_IsReadable", False):
                stats["skipped"] += 1
                continue

            s = t["m_StreamData"]
            st = s["size"] > 0
            if st:
                res_name = s["path"].split("/")[-1]
                with open(src_data / res_name, "rb") as g:
                    g.seek(s["offset"])
                    raw = g.read(s["size"])
            else:
                raw = bytes(t["image data"])
            if not raw:
                stats["skipped"] += 1
                continue

            filt = t.get("m_TextureSettings", {}).get("m_FilterMode", 0)
            wrap = t.get("m_TextureSettings", {}).get("m_WrapU", 1)
            pot = _is_pow2(W) and _is_pow2(H)
            info = _AssetInfo(
                name=t["m_Name"], width=W, height=H, texture_format=fmt, mip_count=mips,
                complete_image_size=t["m_CompleteImageSize"],
                data_kind=STREAM if st else INLINE,
                stream_path=s["path"] if st else None,
                data_offset=s["offset"] if st else 0,
                data_size=len(raw),
                source_sha256=hashlib.sha256(raw).digest(),
            )

            # 1. Point-filtered large RGBA32/RGB24 -> P8_ABGR paletted + LZ4.
            if fmt in (RGBA32, RGB24) and mips == 1 and W * H * 4 > 65536 and filt == 0 and (wrap == 1 or pot):
                if len(raw) < W * H * (4 if fmt == RGBA32 else 3):
                    stats["skipped"] += 1
                    continue
                if fmt == RGBA32:
                    a = np.frombuffer(raw, np.uint8, W * H * 4).reshape(H, W, 4)
                else:
                    a = np.full((H, W, 4), 255, np.uint8)
                    a[..., :3] = np.frombuffer(raw, np.uint8, W * H * 3).reshape(H, W, 3)

                u, inv, cnt = np.unique(a.view("<u4").ravel(), return_inverse=True, return_counts=True)
                if u.size > 256:
                    a2 = a.copy()
                    a2[a2[..., 3] == 0] = 0
                    u, inv, cnt = np.unique(a2.view("<u4").ravel(), return_inverse=True, return_counts=True)
                quant = False
                if u.size > 256:
                    pal, lut = _quantize_palette_rgba(u, u.view(np.uint8).reshape(-1, 4), cnt, 256)
                    inv = np.asarray(lut)[inv]
                    quant = True
                else:
                    pal = u
                pbuf = np.zeros(256, "<u4")
                pbuf[: len(pal)] = pal
                blob = pbuf.tobytes() + inv.reshape(H, W).astype(np.uint8).tobytes()
                w.add(p.name, obj.path_id, info, P8_ABGR, W, H, 1, blob)
                stats["P8q" if quant else "P8"] += 1
                continue

            # 2. All remaining streamed (.resS) textures -> LZ4-compressed so raw .resS files can be omitted.
            if not st:
                stats["skipped"] += 1
                continue

            if fmt == ALPHA8:
                need = _chain_bytes(A8, W, H, mips)
                if len(raw) >= need:
                    w.add(p.name, obj.path_id, info, A8, W, H, mips, raw[:need])
                    stats["A8"] += 1
                    continue
            elif fmt == RGBA32:
                need = _chain_bytes(RGBA8, W, H, mips)
                if len(raw) >= need:
                    w.add(p.name, obj.path_id, info, RGBA8, W, H, mips, raw[:need])
                    stats["RGBA8"] += 1
                    continue
            elif fmt == RGB24:
                need_rgb = sum(max(1, W >> m) * max(1, H >> m) * 3 for m in range(mips))
                if len(raw) >= need_rgb:
                    blob = _rgb24_chain_to_rgba8(raw, W, H, mips)
                    w.add(p.name, obj.path_id, info, RGBA8, W, H, mips, blob)
                    stats["RGBA8"] += 1
                    continue
            elif fmt in (U_DXT1, U_DXT5):
                sfmt = DXT1 if fmt == U_DXT1 else DXT5
                need = _chain_bytes(sfmt, W, H, mips)
                if pot and len(raw) >= need:
                    w.add(p.name, obj.path_id, info, sfmt, W, H, mips, raw[:need])
                    stats["DXT"] += 1
                    continue
                if not pot and mips == 1:
                    img = obj.read().image.convert("RGBA")
                    blob = np.ascontiguousarray(np.asarray(img, dtype=np.uint8)[::-1, :, :]).tobytes()
                    w.add(p.name, obj.path_id, info, RGBA8, W, H, 1, blob)
                    stats["RGBA8"] += 1
                    continue

            stats["skipped"] += 1

    if out_dir.exists():
        shutil.rmtree(out_dir)
    records, manifest_sha = w.write_and_verify(out_dir)
    (out_dir.parent / "radical-textures.required").write_bytes((manifest_sha + "\n").encode("ascii"))

    skip_streams = _skippable_streams(src_data, records)
    saved_mb = sum(
        p.stat().st_size for p in src_data.iterdir() if p.is_file() and p.name.lower() in skip_streams
    ) / (1024 * 1024)
    pack_mb = sum(f.stat().st_size for f in out_dir.rglob("*") if f.is_file()) / (1024 * 1024)
    print(
        f"[1/4] LZ4 texture pack built & verified in {time.time() - t0:.1f}s ({pack_mb:.2f} MiB): "
        f"P8={stats['P8']}, P8q={stats['P8q']}, A8={stats['A8']}, RGBA8={stats['RGBA8']}, DXT={stats['DXT']}; "
        f"omitting {len(skip_streams)} .resS files ({saved_mb:.1f} MiB saved)"
    )
    return skip_streams


def stage_data_files(src_data: Path, dst_data: Path, skip_streams: set[str]):
    dst_data.mkdir(parents=True, exist_ok=True)
    skip_dirs = {"Managed", "Plugins", "StreamingAssets"}
    copied = 0
    for item in sorted(src_data.iterdir()):
        if item.name in skip_dirs:
            continue
        if item.is_file() and item.name.lower() in skip_streams:
            stale = dst_data / item.name
            if stale.exists():
                stale.unlink()
            continue
        dst = dst_data / item.name
        if item.is_dir():
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(item, dst)
            copied += 1
        elif item.is_file():
            if not dst.exists() or dst.stat().st_size != item.stat().st_size:
                shutil.copy2(item, dst)
            copied += 1
    print(f"[2/4] Staged {copied} data entries into {dst_data}")


# ---- RTTS Unity 2019.4.41f1 type-tree schema writer (from UnityPy's bundled lzma.tpk) ----

def generate_schema(out_path: Path, version_str: str = "2019.4.41f1"):
    _UnityTpk.init()
    tpk = _UnityTpk.TPKTYPETREE
    ver = _UnityTpk.UnityVersion.from_str(version_str)
    strings, index = [], {}

    def sid(s: str) -> int:
        if s not in index:
            index[s] = len(strings)
            strings.append(s)
        return index[s]

    sid("")
    cnt = tpk.CommonString.GetCount(ver)
    off = 0
    common_entries = []
    for s in tpk.CommonString.GetStrings(tpk.StringBuffer)[:cnt]:
        common_entries.append((off, sid(s)))
        off += len(s.encode("utf-8")) + 1

    sb_len = len(tpk.StringBuffer)
    strip_mask = ~int(_UnityTpk.TpkUnityClassFlags.HasEditorRootNode | _UnityTpk.TpkUnityClassFlags.HasReleaseRootNode)
    classes = []
    for cid in sorted(tpk.ClassInformation):
        found = None
        for v, item in tpk.ClassInformation[cid]:
            if ver >= v:
                found = (v, item)
            else:
                break
        if found is None or found[1] is None:
            continue
        ev, cls = found
        name = tpk.StringBuffer[cls.Name]
        base = tpk.StringBuffer[cls.Base] if cls.Base != 0xFFFF and cls.Base < sb_len else ""
        nodes = []
        if cls.ReleaseRootNode is not None:
            stack = [(cls.ReleaseRootNode, 0)]
            while stack:
                nid, level = stack.pop()
                n = tpk.NodeBuffer[nid]
                nodes.append((
                    level, n.TypeFlags, n.Version,
                    sid(tpk.StringBuffer[n.TypeName]), sid(tpk.StringBuffer[n.Name]),
                    n.ByteSize, n.MetaFlag,
                ))
                stack.extend((c, level + 1) for c in reversed(n.SubNodes))
        classes.append((cid, sid(name), sid(base), int(cls.Flags) & strip_mask, int(ev), nodes))

    def wstr(buf: bytearray, s: str):
        b = s.encode("utf-8")
        buf += struct.pack("<I", len(b)) + b

    out = bytearray(b"RTTS" + struct.pack("<I", 1))
    wstr(out, version_str)
    wstr(out, "lzma.tpk")
    out += struct.pack("<I", len(strings))
    for s in strings:
        wstr(out, s)
    out += struct.pack("<I", len(common_entries))
    for o, s in common_entries:
        out += struct.pack("<II", o, s)
    out += struct.pack("<I", len(classes))
    for cid, nm, bs, fl, ev, nds in classes:
        out += struct.pack("<iIIIQI", cid, nm, bs, fl, ev, len(nds))
        for lv, tf, vr, tp, nn, sz, mf in nds:
            out += struct.pack("<BBhIIiI", lv, tf & 0xFF, vr, tp, nn, sz, mf)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(out)
    print(f"[3/4] Generated Unity {version_str} schema -> {out_path} ({len(out) / 1024:.1f} KiB)")


# ---- Wwise (.bnk + .wem) -> wwise_graph.bin + audio.oggpack converter ----

class _BinReader:
    def __init__(self, b: bytes):
        self.b = b
        self.p = 0

    def u8(self) -> int:
        v = self.b[self.p]; self.p += 1; return v

    def u16(self) -> int:
        v = struct.unpack_from("<H", self.b, self.p)[0]; self.p += 2; return v

    def u32(self) -> int:
        v = struct.unpack_from("<I", self.b, self.p)[0]; self.p += 4; return v

    def f32(self) -> float:
        v = struct.unpack_from("<f", self.b, self.p)[0]; self.p += 4; return v

    def f64(self) -> float:
        v = struct.unpack_from("<d", self.b, self.p)[0]; self.p += 8; return v

    def skip(self, n: int):
        self.p += n

    def varint(self) -> int:
        v = 0
        for _ in range(5):
            b = self.u8()
            v = (v << 7) | (b & 0x7F)
            if not (b & 0x80):
                break
        return v


def _parse_node_base_params(r: _BinReader):
    r.u8()
    nfx = r.u8()
    if nfx > 0:
        r.u8(); r.skip(nfx * 7)
    r.u8()
    nmeta = r.u8()
    if nmeta > 0:
        r.skip(nmeta * 6)
    r.u8()
    bus_id, parent_id = r.u32(), r.u32()
    r.u8()
    props_f, props_i = {}, {}
    pids = [r.u8() for _ in range(r.u8())]
    for pid in pids:
        props_f[pid] = struct.unpack_from("<f", r.b, r.p)[0]
        props_i[pid] = struct.unpack_from("<i", r.b, r.p)[0]
        r.p += 4
    for _ in [r.u8() for _ in range(r.u8())]:
        r.f32(); r.f32()
    pos_bits = r.u8()
    if (pos_bits & 0x01) and (pos_bits & 0x02):
        bits3d = r.u8()
        if ((bits3d >> 5) & 0x03) in (2, 3):
            r.u8(); r.f32()
            r.skip(r.u32() * 16); r.skip(r.u32() * 20)
    if r.u8() & 0x08:
        r.skip(16)
    r.u32(); r.u8(); r.u8(); r.u16(); r.u8(); r.u8()
    for _ in range(r.varint()):
        r.varint(); r.u8(); r.u8()
    for _ in range(r.varint()):
        r.u32(); r.u8()
        for _ in range(r.varint()):
            r.u32(); r.u32()
    for _ in range(r.u16()):
        r.u32(); r.u8(); r.u8(); r.varint(); r.u32(); r.u8()
        r.skip(r.u16() * 12)
    return parent_id, bus_id, props_f.get(0, 0.0), props_f.get(2, 0.0), (1 if props_i.get(58) == 0 else 0)


def _parse_music_node_params(r: _BinReader):
    r.u8()
    nbp = _parse_node_base_params(r)
    children = [r.u32() for _ in range(r.u32())]
    r.skip(23)
    r.skip(r.u32() * 24)
    return nbp, children


def _parse_wem_header(wem_bytes: bytes):
    if len(wem_bytes) < 48 or wem_bytes[:4] != b"RIFF":
        return 1, 48000, 48000
    pos, ch, rate, samples = 12, 1, 48000, 48000
    while pos + 8 <= len(wem_bytes):
        tag, sz = struct.unpack_from("<4sI", wem_bytes, pos)
        if tag == b"fmt " and pos + 24 <= len(wem_bytes):
            codec, ch, rate = struct.unpack_from("<HHI", wem_bytes, pos + 8)
            if codec == 0xFFFF and sz >= 24 and pos + 32 <= len(wem_bytes):
                samples = struct.unpack_from("<I", wem_bytes, pos + 32)[0]
            break
        pos += 8 + sz + (sz & 1)
    return ch, rate, samples


def _parse_bnk(bnk_path: Path, embedded_wems: dict, events: dict, actions: dict, nodes: dict):
    data = bnk_path.read_bytes()
    pos, didx, data_chunk, hirc = 0, {}, b"", None
    while pos + 8 <= len(data):
        tag, sz = struct.unpack_from("<4sI", data, pos)
        body = data[pos + 8 : pos + 8 + sz]
        if tag == b"DIDX":
            for i in range(0, sz, 12):
                sid, off, length = struct.unpack_from("<III", body, i)
                didx[sid] = (off, length)
        elif tag == b"DATA":
            data_chunk = body
        elif tag == b"HIRC":
            hirc = body
        pos += 8 + sz

    for sid, (off, length) in didx.items():
        if sid not in embedded_wems:
            embedded_wems[sid] = data_chunk[off : off + length]
    if not hirc:
        return

    cnt = struct.unpack_from("<I", hirc, 0)[0]
    p = 4
    for _ in range(cnt):
        t = hirc[p]
        sz = struct.unpack_from("<I", hirc, p + 1)[0]
        oid = struct.unpack_from("<I", hirc, p + 5)[0]
        pay = hirc[p + 9 : p + 5 + sz]
        p += 5 + sz
        r = _BinReader(pay)

        if t == 4:
            events[oid] = [r.u32() for _ in range(r.varint())]
        elif t == 3:
            actions[oid] = (r.u8(), r.u8(), r.u32())
        elif t == 2:
            pl, stype, src_id, _msz, _fl = r.u32(), r.u8(), r.u32(), r.u32(), r.u8()
            if (pl & 0x0F) == 2:
                r.skip(r.u32()); src_id = 0
            _pid, _bid, vol_db, pitch_cents, loop = _parse_node_base_params(r)
            nodes[oid] = ("sound", src_id, vol_db, pitch_cents, loop, 1 if stype != 0 else 0)
        elif t == 5:
            _pid, _bid, vol_db, pitch_cents, loop = _parse_node_base_params(r)
            ulc = r.u16(); r.skip(20)
            mode, _bv = r.u8(), r.u8()
            ch = [r.u32() for _ in range(r.u32())]
            nodes[oid] = ("ranseq", vol_db, pitch_cents, 1 if (loop or ulc == 0) else 0, mode, ch)
        elif t == 6:
            _pid, _bid, vol_db, _pc, _lp = _parse_node_base_params(r)
            gtype, gid, defsw, _cont = r.u8(), r.u32(), r.u32(), r.u8()
            for _ in range(r.u32()):
                r.u32()
            cases = [(r.u32(), [r.u32() for _ in range(r.u32())]) for _ in range(r.u32())]
            nodes[oid] = ("switch", vol_db, gtype, gid, defsw, cases)
        elif t == 7:
            _pid, _bid, vol_db, _pc, _lp = _parse_node_base_params(r)
            nodes[oid] = ("mixer", vol_db, [r.u32() for _ in range(r.u32())])
        elif t == 10:
            (_pid, _bid, vol_db, _pc, _lp), ch = _parse_music_node_params(r)
            nodes[oid] = ("mseg", vol_db, float(r.f64()), ch)
        elif t == 11:
            r.u8()
            srcs = []
            for _ in range(r.u32()):
                pl, _st, sid, _msz, _fl = r.u32(), r.u8(), r.u32(), r.u32(), r.u8()
                if (pl & 0x0F) == 2:
                    r.skip(r.u32()); sid = 0
                srcs.append(sid)
            pl_items = []
            npl = r.u32()
            for _ in range(npl):
                sub_idx, src_id, _ev = r.u32(), r.u32(), r.u32()
                r.skip(32)
                pl_items.append((sub_idx, src_id))
            if npl > 0:
                r.u32()
            for _ in range(r.u32()):
                r.u32(); r.u32(); r.skip(r.u32() * 12)
            _pid, _bid, vol_db, _pc, _lp = _parse_node_base_params(r)
            ttype = r.u8()
            sw_gtype, sw_gid, sw_def, sw_assoc = 0, 0, 0, []
            if ttype == 3:
                sw_gtype, sw_gid, sw_def = r.u8(), r.u32(), r.u32()
                sw_assoc = [r.u32() for _ in range(r.u32())]
                r.skip(29)
            r.u32()
            sub_map = {}
            for sub_idx, src_id in pl_items:
                if src_id != 0 and sub_idx not in sub_map:
                    sub_map[sub_idx] = src_id
            ordered = [sub_map[k] for k in sorted(sub_map)] if sub_map else [s for s in srcs if s != 0]
            nodes[oid] = ("mtrack", vol_db, ttype, ordered, sw_gtype, sw_gid, sw_def, sw_assoc)
        elif t == 12:
            (_pid, _bid, vol_db, _pc, _lp), _ch = _parse_music_node_params(r)
            for _ in range(r.u32()):
                r.skip(r.u32() * 4); r.skip(r.u32() * 4); r.skip(47)
                if r.u8():
                    r.skip(30)
            r.u8()
            depth = r.u32()
            args = [r.u32() for _ in range(depth)]
            arg_types = [r.u8() for _ in range(depth)]
            tsz = r.u32(); r.u8()
            tree = [struct.unpack_from("<II", pay, r.p + i * 12) for i in range(tsz // 12)]
            nodes[oid] = ("mswitch", vol_db, list(zip(args, arg_types)), tree)
        elif t == 13:
            (_pid, _bid, vol_db, _pc, _lp), ch = _parse_music_node_params(r)
            nodes[oid] = ("mplaylist", vol_db, 1, ch)


def _find_ww2ogg(explicit: str | None) -> tuple[Path, Path]:
    script_dir = Path(__file__).resolve().parent
    exe_name = "ww2ogg.exe" if os.name == "nt" else "ww2ogg"
    cands = []
    if explicit:
        cands.append(Path(explicit))
    if os.environ.get("WW2OGG"):
        cands.append(Path(os.environ["WW2OGG"]))
    found = shutil.which("ww2ogg")
    if found:
        cands.append(Path(found))
    cands += [
        script_dir / exe_name,
        script_dir / "ww2ogg" / exe_name,
        Path.cwd() / exe_name,
        Path.cwd() / "ww2ogg" / exe_name,
    ]
    for c in cands:
        exe = (c / exe_name) if c.is_dir() else c
        if exe.is_file():
            pcb = exe.parent / "packed_codebooks_aoTuV_603.bin"
            if pcb.is_file():
                return exe, pcb
    sys.exit(
        "ww2ogg + packed_codebooks_aoTuV_603.bin not found.\n"
        "Download ww2ogg from https://github.com/hcs64/ww2ogg/releases, extract it next to "
        "prepare_data.py (or on PATH), or pass --ww2ogg <path>."
    )


def _convert_batch(ww2ogg_exe: Path, pcb_path: Path, items, tmp_root: Path):
    out, failed = {}, 0
    for wid, src, is_stream in items:
        if isinstance(src, Path):
            in_path = src
            wem_hdr = src.read_bytes()[:128]
        else:
            in_path = tmp_root / f"{wid}.wem"
            in_path.write_bytes(src)
            wem_hdr = src[:128]
        out_path = tmp_root / f"{wid}.ogg"
        res = subprocess.run(
            [str(ww2ogg_exe), str(in_path), "-o", str(out_path), "--pcb", str(pcb_path)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        if res.returncode == 0 and out_path.is_file():
            ch, rate, samples = _parse_wem_header(wem_hdr)
            out[wid] = (out_path.read_bytes(), ch, rate, samples, is_stream)
            out_path.unlink(missing_ok=True)
        else:
            failed += 1
        if not isinstance(src, Path):
            in_path.unlink(missing_ok=True)
    return out, failed


def export_wwise(src_data: Path, out_dir: Path, ww2ogg_arg: str | None, jobs: int):
    ww2ogg_exe, pcb_path = _find_ww2ogg(ww2ogg_arg)
    bank_dir = src_data / "StreamingAssets" / "Audio" / "GeneratedSoundBanks" / "Windows"
    if not bank_dir.is_dir():
        sys.exit(f"SoundBank directory not found: {bank_dir}")

    embedded_wems, events, actions, nodes = {}, {}, {}, {}
    for bnk in ("Logo_SoundBank.bnk", "Main_SoundBank.bnk"):
        p = bank_dir / bnk
        if p.is_file():
            _parse_bnk(p, embedded_wems, events, actions, nodes)

    external_wems = {}
    for wp in glob.glob(str(bank_dir / "*.wem")):
        p = Path(wp)
        if p.stem.isdigit():
            external_wems[int(p.stem)] = p

    needed = {}
    for nd in nodes.values():
        if nd[0] == "sound" and nd[1] != 0:
            wid = nd[1]
            if wid in external_wems:
                needed[wid] = (external_wems[wid], True)
            elif wid in embedded_wems:
                needed[wid] = (embedded_wems[wid], bool(nd[5]))
        elif nd[0] == "mtrack":
            for wid in nd[3]:
                if wid in external_wems:
                    needed[wid] = (external_wems[wid], True)
                elif wid in embedded_wems:
                    needed[wid] = (embedded_wems[wid], True)

    out_dir.mkdir(parents=True, exist_ok=True)
    all_items = [(wid, src, st) for wid, (src, st) in sorted(needed.items())]
    chunks = [all_items[i::jobs] for i in range(jobs) if all_items[i::jobs]]
    converted, total_failed = {}, 0
    with tempfile.TemporaryDirectory(prefix="unpacking_wwise_") as tmp:
        tmp_path = Path(tmp)
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(chunks)) as ex:
            futs = []
            for idx, ch in enumerate(chunks):
                sub = tmp_path / f"w{idx}"
                sub.mkdir()
                futs.append(ex.submit(_convert_batch, ww2ogg_exe, pcb_path, ch, sub))
            for fut in concurrent.futures.as_completed(futs):
                res_map, fail_cnt = fut.result()
                converted.update(res_map)
                total_failed += fail_cnt

    pack_path = out_dir / "audio.oggpack"
    graph_path = out_dir / "wwise_graph.bin"
    wem_table = []
    with open(pack_path, "wb") as pf:
        for wid in sorted(converted):
            ogg_bytes, ch, rate, samples, is_stream = converted[wid]
            off = pf.tell()
            pf.write(ogg_bytes)
            wem_table.append((wid, off, len(ogg_bytes), ch, rate, samples, 1 if is_stream else 0))

    buf = bytearray()
    buf += struct.pack("<4sIIII", b"UWWS", 1, len(wem_table), len(events), len(nodes))
    for wid, off, sz, ch, rate, samples, is_stream in wem_table:
        buf += struct.pack("<IqIBBII", wid, off, sz, ch, is_stream, rate, samples)
    for eid, aids in sorted(events.items()):
        acts = [actions[a] for a in aids if a in actions]
        buf += struct.pack("<IH", eid, len(acts))
        for scope, atype, target in acts:
            buf += struct.pack("<BBI", scope, atype, target)
    for nid, nd in sorted(nodes.items()):
        kind = nd[0]
        if kind == "sound":
            _, src_id, vol_db, pc, lp, st = nd
            buf += struct.pack("<IBIffBB", nid, 2, src_id, vol_db, pc, lp, st)
        elif kind == "ranseq":
            _, vol_db, pc, lp, mode, ch = nd
            buf += struct.pack("<IBffBBH", nid, 5, vol_db, pc, lp, mode, len(ch))
            for c in ch: buf += struct.pack("<I", c)
        elif kind == "switch":
            _, vol_db, gtype, gid, defsw, cases = nd
            buf += struct.pack("<IBfBIIH", nid, 6, vol_db, gtype, gid, defsw, len(cases))
            for swid, cids in cases:
                buf += struct.pack("<IH", swid, len(cids))
                for c in cids: buf += struct.pack("<I", c)
        elif kind == "mixer":
            _, vol_db, ch = nd
            buf += struct.pack("<IBfH", nid, 7, vol_db, len(ch))
            for c in ch: buf += struct.pack("<I", c)
        elif kind == "mseg":
            _, vol_db, dur, ch = nd
            buf += struct.pack("<IBffH", nid, 10, vol_db, dur, len(ch))
            for c in ch: buf += struct.pack("<I", c)
        elif kind == "mtrack":
            _, vol_db, ttype, srcs, sw_gtype, sw_gid, sw_def, sw_assoc = nd
            buf += struct.pack("<IBfBH", nid, 11, vol_db, ttype, len(srcs))
            for s in srcs: buf += struct.pack("<I", s)
            buf += struct.pack("<BIIH", sw_gtype, sw_gid, sw_def, len(sw_assoc))
            for a in sw_assoc: buf += struct.pack("<I", a)
        elif kind == "mswitch":
            _, vol_db, margs, tree = nd
            buf += struct.pack("<IBfBH", nid, 12, vol_db, len(margs), len(tree))
            for gid, gtype in margs: buf += struct.pack("<IB", gid, gtype)
            for key, val in tree: buf += struct.pack("<II", key, val)
        elif kind == "mplaylist":
            _, vol_db, lp, segs = nd
            buf += struct.pack("<IBfBH", nid, 13, vol_db, lp, len(segs))
            for s in segs: buf += struct.pack("<I", s)

    graph_path.write_bytes(buf)
    print(
        f"[4/4] Exported {len(wem_table)} Wwise Ogg streams ({total_failed} failed) -> "
        f"{pack_path.name} ({pack_path.stat().st_size / 1048576:.1f} MiB)"
    )


def _resolve_data_dir(path: Path) -> Path:
    if (path / "globalgamemanagers").is_file():
        return path
    cand = path / "Unpacking_Data"
    if (cand / "globalgamemanagers").is_file():
        return cand
    sys.exit(f"Unpacking_Data not found in: {path}\nPass your PC Unpacking install folder.")


def main():
    argv = sys.argv[1:]
    if argv and argv[0].lower() == "pack":
        argv = argv[1:]

    ap = argparse.ArgumentParser(description="Prepare Unpacking PC game data for PS Vita.")
    ap.add_argument("game_dir", nargs="?", default=".", help="Path to Unpacking PC folder (default: current folder)")
    ap.add_argument("out_dir", nargs="?", default="copy_to_vita", help="Output folder to copy into ux0:data/unpacking/ (default: ./copy_to_vita)")
    ap.add_argument("--ww2ogg", help="Path to ww2ogg executable or folder containing it")
    ap.add_argument("--jobs", type=int, default=min(16, os.cpu_count() or 8))
    ap.add_argument("--skip-audio", action="store_true", help="Skip Wwise audio conversion")
    args = ap.parse_args(argv)

    src_data = _resolve_data_dir(Path(args.game_dir).resolve())
    out_root = Path(args.out_dir).resolve()
    dst_data = out_root / "Data"
    dst_schema = out_root / "typetrees" / "2019.4.41f1.bin"

    t0 = time.time()
    skip_streams = build_texpack(src_data, dst_data / "radical-textures")
    stage_data_files(src_data, dst_data, skip_streams)
    generate_schema(dst_schema)
    if not args.skip_audio:
        export_wwise(src_data, dst_data / "wwise", args.ww2ogg, args.jobs)

    total_mb = sum(f.stat().st_size for f in out_root.rglob("*") if f.is_file()) / (1024 * 1024)
    print(f"\nDone in {time.time() - t0:.1f}s! Total size: {total_mb:.1f} MiB")
    print(f"Copy the contents of '{out_root}' to 'ux0:data/unpacking/' on your PS Vita.")


if __name__ == "__main__":
    main()
