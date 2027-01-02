#!/usr/bin/env python3
"""Prepare PC game files for KOF 2002 UM on PS Vita (ux0:data/kof02um/).

Packs Data/ into a single seekable block-LZ4 archive (kof02um_data.vlz4),
skipping unused .wmv videos and trimming redundant 4K font mip pages.

Usage:
  python prepare_data.py "<path_to_KOF2002UM_PC_folder>" "<output_dir>" [--level 9] [--loose]
"""
from concurrent.futures import ThreadPoolExecutor
import argparse
import hashlib
import os
import shutil
import struct
import sys
import time

EXPECTED_EXE = "KingOfFighters2002UM.exe"
EXPECTED_SIZE = 8286208
EXPECTED_SHA256 = "8dcc84ff6c6894b8ee07091da17ca58a2a1ed3e96143352499f19bde7adca064"

VLZ4_MAGIC = b"VLZ4"
VLZ4_VERSION = 1
VLZ4_BLOCK_SIZE = 65536
VLZ4_RAW_FLAG = 0x80000000
VLZ4_OUT_NAME = "kof02um_data.vlz4"

SKIP_REL = {
    "~settings.bin",
    "fonts/button-2x.png",
    "fonts/button-2x.txt",
    "fonts/button-3x.png",
    "fonts/button-3x.txt",
}

INCOMPRESSIBLE_EXT = {".ogg", ".png", ".jpg", ".jpeg", ".mp3", ".mp4", ".wmv"}

# Trim redundant 4K/tiny dynamic font mip levels (saves ~50 MiB guest RAM + ~50 MiB VRAM).
GUIFONTS_CSV = (
    "id,bmfont-table,gdi-font,gdi-weight,gdi-height,raster-table,raster-png,raster-tint,"
    "raster-baseline,raster-encoding,raster-margin-x,raster-height,guiset-scale,raster-mip-level,comment\r\n"
    'ArialMT,,"Arial,MS UI Gothic,Lucida Sans Unicode",600,32,,,FFFFFF,,UTF-8,2,40,22,1,\r\n'
    ',,"Arial,MS UI Gothic,Lucida Sans Unicode",600,21,,,FFFFFF,,UTF-8,2,26,22,0.65625,\r\n'
    'Arial-BoldMT,,"Arial,MS UI Gothic,Lucida Sans Unicode",900,32,,,FFFFFF,,UTF-8,2,40,22,1,\r\n'
    ',,"Arial,MS UI Gothic,Lucida Sans Unicode",900,21,,,FFFFFF,,UTF-8,2,26,22,0.65625,\r\n'
    "Buttons,,,,,fonts/button,fonts/button,FFFFFF,29,UTF-8,0,40,1.2,1,\r\n"
).encode("utf-8")

WINFONTS_CSV = (
    "id,bmfont-table,gdi-font,gdi-weight,gdi-height,raster-table,raster-png,raster-tint,"
    "raster-baseline,raster-encoding,raster-margin-x,raster-height,guiset-scale,raster-mip-level,comment\r\n"
    'user,,"Arial,MS UI Gothic,Lucida Sans Unicode",900,32,,,FFFFFF,,UTF-8,2,40,22,1,\r\n'
).encode("utf-8")

OVERRIDES = {
    "fonts/guifonts.csv": GUIFONTS_CSV,
    "fonts/winfonts.csv": WINFONTS_CSV,
}


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fnv1a_path(rel_posix: str) -> int:
    h = 14695981039346656037
    for ch in rel_posix.lower().replace("\\", "/").encode("utf-8"):
        h ^= ch
        h = (h * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return h


def collect_data_files(data_src: str):
    """Return sorted list of (rel_posix, src_path_or_None, override_bytes_or_None)."""
    entries = []
    seen = set()
    for dp, dn, fn in os.walk(data_src):
        rel_dir = os.path.relpath(dp, data_src)
        if rel_dir == ".":
            dn[:] = sorted(d for d in dn if d.lower() not in ("movie", "~download") and not d.startswith("~"))
        else:
            dn[:] = sorted(d for d in dn if not d.startswith("~"))
        for name in sorted(fn):
            if name.startswith("~"):
                continue
            rel = name if rel_dir == "." else f"{rel_dir}/{name}"
            rel_posix = rel.replace("\\", "/")
            rel_low = rel_posix.lower()
            if rel_low in SKIP_REL or rel_low in seen:
                continue
            seen.add(rel_low)
            if rel_low in OVERRIDES:
                entries.append((rel_posix, None, OVERRIDES[rel_low]))
            else:
                entries.append((rel_posix, os.path.join(dp, name), None))
    for rel_low, raw in OVERRIDES.items():
        if rel_low not in seen:
            entries.append((rel_low, None, raw))
    entries.sort(key=lambda e: e[0].lower())
    return entries


def pack_vlz4(data_src: str, out_path: str, level: int) -> None:
    try:
        import lz4.block as lz4b
    except ImportError:
        sys.exit("Error: 'lz4' Python package is required for VLZ4 packing (run: pip install lz4), or pass --loose.")

    t0 = time.time()
    entries = collect_data_files(data_src)
    print(f"[*] Packing {len(entries)} files into {out_path} (LZ4-HC level {level}, 64 KiB blocks)...")

    def compress_one(item):
        rel_posix, src_path, ov_bytes = item
        raw = ov_bytes if ov_bytes is not None else open(src_path, "rb").read()
        orig_size = len(raw)
        rel_low = rel_posix.lower()
        ext = os.path.splitext(rel_low)[1]
        skip_comp = (ext in INCOMPRESSIBLE_EXT) or (rel_low == "game/voice.dat")

        blocks = []
        for off in range(0, orig_size, VLZ4_BLOCK_SIZE):
            blk = raw[off:off + VLZ4_BLOCK_SIZE]
            if skip_comp or len(blk) < 128:
                blocks.append((blk, True))
            else:
                comp = lz4b.compress(blk, mode="high_compression", compression=level, store_size=False)
                if len(comp) + 64 < len(blk):
                    blocks.append((comp, False))
                else:
                    blocks.append((blk, True))
        return rel_posix, orig_size, blocks

    workers = max(1, min(os.cpu_count() or 4, 8))
    results = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for idx, res in enumerate(ex.map(compress_one, entries), 1):
            results.append(res)
            if idx % 200 == 0 or idx == len(entries):
                print(f"    compressed {idx}/{len(entries)} files...", end="\r", flush=True)
    print()

    # Build string table, file table, and block table
    str_buf = bytearray()
    file_recs = []
    blk_payloads = []
    total_orig = 0
    total_blocks = 0

    for rel_posix, orig_size, blocks in results:
        name_off = len(str_buf)
        str_buf.extend(rel_posix.encode("utf-8"))
        str_buf.append(0)
        first_blk = total_blocks
        nblks = len(blocks)
        file_recs.append((fnv1a_path(rel_posix), name_off, orig_size, first_blk, nblks))
        blk_payloads.extend(blocks)
        total_orig += orig_size
        total_blocks += nblks

    hdr_size = 32
    ftab_size = len(file_recs) * 24
    btab_size = total_blocks * 12
    str_bytes = len(str_buf)
    payload_off = hdr_size + ftab_size + btab_size + str_bytes

    blk_recs = []
    cur_off = payload_off
    for data, is_raw in blk_payloads:
        csz = len(data)
        blk_recs.append((cur_off, csz | (VLZ4_RAW_FLAG if is_raw else 0)))
        cur_off += csz

    tmp_path = out_path + ".tmp"
    with open(tmp_path, "wb") as f:
        f.write(struct.pack(
            "<4s5I2I",
            VLZ4_MAGIC,
            VLZ4_VERSION,
            VLZ4_BLOCK_SIZE,
            len(file_recs),
            total_blocks,
            str_bytes,
            0,
            0,
        ))
        for rec in file_recs:
            f.write(struct.pack("<Q4I", *rec))
        for brec in blk_recs:
            f.write(struct.pack("<QI", *brec))
        f.write(str_buf)
        for data, _is_raw in blk_payloads:
            f.write(data)

    os.replace(tmp_path, out_path)
    out_size = os.path.getsize(out_path)
    dt = time.time() - t0
    pct = (100.0 * out_size / total_orig) if total_orig else 0.0
    print(
        f"[*] Wrote {out_path}: {total_orig / 1048576:.1f} MiB -> {out_size / 1048576:.1f} MiB "
        f"({pct:.1f}%, saved {(total_orig - out_size) / 1048576:.1f} MiB) in {dt:.1f}s"
    )


def stage_loose(data_src: str, out_dir: str) -> None:
    data_dst = os.path.join(out_dir, "Data")
    entries = collect_data_files(data_src)
    copied = 0
    for rel_posix, src_path, ov_bytes in entries:
        dst = os.path.join(data_dst, *rel_posix.split("/"))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if ov_bytes is not None:
            with open(dst, "wb") as f:
                f.write(ov_bytes)
            copied += 1
        elif not os.path.exists(dst) or os.path.getsize(dst) != os.path.getsize(src_path):
            shutil.copy2(src_path, dst)
            copied += 1
    for old_rel in SKIP_REL:
        old_p = os.path.join(data_dst, *old_rel.split("/"))
        if os.path.exists(old_p):
            os.remove(old_p)
    print(f"[*] Synced loose Data/ ({copied} files written, trimmed font mips for PS Vita) -> {out_dir}")


def main():
    ap = argparse.ArgumentParser(description="Prepare PC game files for KOF 2002 UM on PS Vita.")
    ap.add_argument("game_dir", help="Path to PC KOF 2002 UM installation folder")
    ap.add_argument("out_dir", help="Output folder to copy to ux0:data/kof02um/")
    ap.add_argument("--level", type=int, default=9, help="LZ4-HC compression level 1..12 (default: 9)")
    ap.add_argument("--loose", action="store_true", help="Copy loose Data/ files instead of packing VLZ4")
    args = ap.parse_args()

    exe_src = os.path.join(args.game_dir, EXPECTED_EXE)
    data_src = os.path.join(args.game_dir, "Data")
    if not os.path.isfile(exe_src):
        sys.exit(f"Error: {exe_src} not found.")
    if not os.path.isdir(data_src):
        sys.exit(f"Error: {data_src} not found.")

    sz = os.path.getsize(exe_src)
    h = sha256_file(exe_src)
    if sz != EXPECTED_SIZE or h != EXPECTED_SHA256:
        print(f"Warning: {EXPECTED_EXE} size={sz} sha256={h} (expected size={EXPECTED_SIZE} sha256={EXPECTED_SHA256})")

    os.makedirs(args.out_dir, exist_ok=True)
    shutil.copy2(exe_src, os.path.join(args.out_dir, EXPECTED_EXE))
    print(f"[*] Copied {EXPECTED_EXE}")

    if args.loose:
        stage_loose(data_src, args.out_dir)
    else:
        pack_vlz4(data_src, os.path.join(args.out_dir, VLZ4_OUT_NAME), max(1, min(12, args.level)))


if __name__ == "__main__":
    main()
