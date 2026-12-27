#!/usr/bin/env python3
"""Prepare DJMAX Ray (iOS 1.0.11) game data for PS Vita as a single VLZ4 container.

Packs all ~39,400 bundle files (from either the user's .ipa or an unpacked
iMP.app folder) into one seekable djmax_data.vlz4 archive:
  - Eliminates ~1 GB of SD card cluster slack and minutes of on-Vita unpacking.
  - Groups each song's keysounds contiguously for 512 KiB sequential read-ahead.
  - Converts opaque UI/eyecatch PNGs to high-quality JPEG (~74 MB saved & faster decode).
  - Optionally re-encodes MP3 audio (Res/player tracks and/or Res/pattern keysounds)
    with LAME gapless tags preserved (~200-380 MB saved).
  - Deduplicates identical files by SHA-256 and compresses compressible 64 KiB
    blocks with LZ4-HC while keeping incompressible blocks raw (zero CPU overhead).

The output is created on the user's machine from their own copy of the game
and is never committed to this repository or bundled in the VPK.

Usage:
  prepare_data.py [input (.ipa or iMP.app)] [out_dir] [options]

Options:
  --audio-kbps N        MP3 bitrate in kbps for player tracks & keysounds (default: 80; 0 = lossless/original)
  --player-kbps N       Override MP3 bitrate for Res/player/*.mp3 (default: --audio-kbps)
  --keysounds-kbps N    Override MP3 bitrate for Res/pattern/*/*.mp3 (default: --audio-kbps, or 0 with --fast)
  --fast                Fast mode (~15s): re-encode Res/player/*.mp3 + opaque PNGs only; keep keysounds untouched
  --jpg-quality N       JPEG quality 60..98 for opaque PNGs (default: 90; 0 = keep PNGs)
  --no-jpg              Disable opaque PNG -> JPEG conversion
  --level N             LZ4-HC compression level 1..12 (default: 9)
  --workers N           Parallel worker threads (default: CPU count)
  --verify              Verify every LZ4-compressed block on pack
  --force               Rebuild djmax_data.vlz4 even if already present

Single VLZ4 container format (djmax_data.vlz4, magic "VLZ4" v1):
  Header (32 B):      "VLZ4", version=1, block_size=65536, num_files, num_blocks, str_bytes, 0, 0
  File table (24 B):  uint64 path_hash (FNV-1a exact-case POSIX relpath), uint32 name_off,
                      uint32 orig_size, uint32 first_block, uint32 num_blocks
  Block table (12 B): uint64 comp_off, uint32 comp_size (bit 31 = raw uncompressed block)
  String table:       NUL-terminated original-case relative paths inside iMP.app
  Payload:            Sequential 64 KiB LZ4-HC blocks (or raw when incompressible)
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
import argparse
import glob
import hashlib
import io
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zipfile

VLZ4_MAGIC = b"VLZ4"
VLZ4_VERSION = 1
VLZ4_BLOCK_SIZE = 65536
VLZ4_RAW_FLAG = 0x80000000
IPA_PREFIX = "Payload/iMP.app/"
FFMPEG_BATCH_SIZE = 48
MIN_PNG_TO_JPG_BYTES = 16384


def fnv1a_64_exact(s: str) -> int:
    h = 14695981039346656037
    for b in s.encode("utf-8"):
        h = ((h ^ b) * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return h


def find_ffmpeg():
    cands = [os.environ.get("FFMPEG"), shutil.which("ffmpeg")]
    local = os.environ.get("LOCALAPPDATA", "")
    if local:
        cands += sorted(glob.glob(os.path.join(
            local, "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*", "ffmpeg-*", "bin", "ffmpeg.exe"
        )))
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


def resolve_input(path_arg):
    """Return ('ipa', ipa_path) or ('dir', imp_app_dir)."""
    p = os.path.abspath(path_arg) if path_arg else os.getcwd()
    if os.path.isfile(p) and p.lower().endswith(".ipa"):
        return "ipa", p
    if os.path.isdir(p):
        if os.path.isfile(os.path.join(p, "iMP")):
            return "dir", p
        for sub in ("iMP.app", os.path.join("Payload", "iMP.app")):
            cand = os.path.join(p, sub)
            if os.path.isfile(os.path.join(cand, "iMP")):
                return "dir", cand
        ipas = sorted(glob.glob(os.path.join(p, "*.ipa")))
        if ipas:
            return "ipa", ipas[0]
    sys.exit(
        f"DJMAX Ray input not found at: {p}\n"
        "Pass the path to your DJMAX Ray 1.0.11 .ipa file or unpacked iMP.app folder."
    )


def should_skip(rel: str) -> bool:
    if not rel or rel.endswith("/"):
        return True
    low = rel.lower()
    if low.startswith("_codesignature/") or low.startswith("__macosx/"):
        return True
    base = rel.rsplit("/", 1)[-1]
    if base in (".DS_Store", "Thumbs.db"):
        return True
    return False


def collect_entries(kind: str, src_path: str):
    """Return list of (rel_posix, orig_size, zip_name_or_host_path) sorted contiguously by folder."""
    entries = []
    if kind == "ipa":
        with zipfile.ZipFile(src_path, "r") as zf:
            for zi in zf.infolist():
                if zi.is_dir() or not zi.filename.startswith(IPA_PREFIX):
                    continue
                rel = zi.filename[len(IPA_PREFIX):]
                if should_skip(rel):
                    continue
                entries.append((rel, zi.file_size, zi.filename))
    else:
        for dp, _dirs, files in os.walk(src_path):
            rel_dir = os.path.relpath(dp, src_path)
            for fn in files:
                rel = fn if rel_dir == "." else (rel_dir.replace("\\", "/") + "/" + fn)
                if should_skip(rel):
                    continue
                full = os.path.join(dp, fn)
                entries.append((rel, os.path.getsize(full), full))

    # Sort by (parent_dir, filename) so every song's keysounds are stored contiguously
    def sort_key(item):
        rel = item[0]
        slash = rel.rfind("/")
        if slash < 0:
            return ("", rel)
        return (rel[:slash], rel[slash + 1:])

    entries.sort(key=sort_key)
    if not any(rel == "iMP" for rel, _, _ in entries):
        sys.exit("Invalid DJMAX Ray bundle: 'iMP' executable not found inside input.")
    return entries


def convert_opaque_png_to_jpg(raw: bytes, quality: int, Image_mod):
    """Convert opaque PNG bytes to high-quality JPEG if smaller; otherwise return raw."""
    if len(raw) < MIN_PNG_TO_JPG_BYTES or not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return raw, False
    # Never touch Apple CgBI PNGs (premultiplied BGR)
    if len(raw) >= 16 and raw[12:16] == b"CgBI":
        return raw, False
    try:
        im = Image_mod.open(io.BytesIO(raw))
        if im.mode in ("RGB", "L"):
            rgb = im.convert("RGB")
        elif im.mode == "RGBA":
            if im.getextrema()[3][0] < 255:
                return raw, False
            rgb = im.convert("RGB")
        elif im.mode == "P":
            if "transparency" in im.info:
                rgba = im.convert("RGBA")
                if rgba.getextrema()[3][0] < 255:
                    return raw, False
                rgb = rgba.convert("RGB")
            else:
                rgb = im.convert("RGB")
        else:
            return raw, False
        buf = io.BytesIO()
        rgb.save(buf, format="JPEG", quality=quality, optimize=True, subsampling=0)
        jpg = buf.getvalue()
        if len(jpg) + 512 < len(raw):
            return jpg, True
    except Exception:
        pass
    return raw, False


def reencode_mp3_batch(ffmpeg: str, batch_items, kbps: int):
    """Re-encode a batch of (idx, raw_bytes) MP3s in one ffmpeg invocation.
    Returns dict {idx: new_bytes_or_orig}."""
    out_map = {}
    with tempfile.TemporaryDirectory(prefix="djmax_mp3_") as td:
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
        in_paths = []
        out_paths = []
        for local_i, (idx, raw) in enumerate(batch_items):
            inp = os.path.join(td, f"i{local_i}.mp3")
            outp = os.path.join(td, f"o{local_i}.mp3")
            with open(inp, "wb") as f:
                f.write(raw)
            in_paths.append(inp)
            out_paths.append((idx, raw, outp))
            cmd += ["-i", inp]
        for local_i, (_idx, _raw, outp) in enumerate(out_paths):
            cmd += [
                "-map", f"{local_i}:a:0",
                "-c:a", "libmp3lame",
                "-b:a", f"{kbps}k",
                "-joint_stereo", "1",
                "-map_metadata", "-1",
                outp,
            ]
        r = subprocess.run(cmd, capture_output=True)
        if r.returncode == 0:
            for idx, orig, outp in out_paths:
                if os.path.isfile(outp):
                    enc = open(outp, "rb").read()
                    if len(enc) > 128 and len(enc) < len(orig):
                        out_map[idx] = enc
                    else:
                        out_map[idx] = orig
                else:
                    out_map[idx] = orig
            return out_map

        # Fallback: if any single corrupt/unusual MP3 broke the batch, encode individually
        for local_i, (idx, orig, outp) in enumerate(out_paths):
            r1 = subprocess.run([
                ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                "-i", in_paths[local_i],
                "-map", "0:a:0", "-c:a", "libmp3lame", "-b:a", f"{kbps}k",
                "-joint_stereo", "1", "-map_metadata", "-1", outp,
            ], capture_output=True)
            if r1.returncode == 0 and os.path.isfile(outp):
                enc = open(outp, "rb").read()
                out_map[idx] = enc if (len(enc) > 128 and len(enc) < len(orig)) else orig
            else:
                out_map[idx] = orig
        return out_map


def compress_file_blocks(data: bytes, level: int, lz4_block, verify: bool):
    """Split `data` into 64 KiB blocks and LZ4-HC compress each block if smaller."""
    if not data:
        return []
    out = []
    n = len(data)
    for off in range(0, n, VLZ4_BLOCK_SIZE):
        raw = data[off : off + VLZ4_BLOCK_SIZE]
        comp = lz4_block.compress(raw, mode="high_compression", compression=level, store_size=False)
        if len(comp) + 32 < len(raw):
            if verify:
                dec = lz4_block.decompress(comp, uncompressed_size=len(raw))
                if dec != raw:
                    raise RuntimeError("LZ4 block verification mismatch")
            out.append((comp, False))
        else:
            out.append((raw, True))
    return out


def pack_djmax(kind: str, src_path: str, out_dir: str, args):
    try:
        import lz4.block as lz4_block
    except ImportError:
        sys.exit("Python package 'lz4' is required: run  pip install lz4")

    Image_mod = None
    if args.jpg_quality > 0:
        try:
            from PIL import Image as Image_mod
        except ImportError:
            print("[!] Pillow not installed (pip install pillow): skipping opaque PNG -> JPEG optimization")

    player_kbps = args.player_kbps if args.player_kbps is not None else args.audio_kbps
    if args.fast:
        keysounds_kbps = 0 if args.keysounds_kbps is None else args.keysounds_kbps
    else:
        keysounds_kbps = args.keysounds_kbps if args.keysounds_kbps is not None else args.audio_kbps

    ffmpeg = None
    if player_kbps > 0 or keysounds_kbps > 0:
        ffmpeg = find_ffmpeg()
        if not ffmpeg:
            sys.exit(
                "ffmpeg not found (required for MP3 compression).\n"
                "Install it (winget install Gyan.FFmpeg), set FFMPEG, or pass --audio-kbps 0 for lossless packing."
            )

    out_path = os.path.join(out_dir, "djmax_data.vlz4")
    if os.path.isfile(out_path) and not args.force:
        print(f"[=] {out_path} already exists ({os.path.getsize(out_path) / 2**20:.1f} MiB). Pass --force to rebuild.")
        return

    t_start = time.time()
    print(f"[*] Scanning {src_path} ({kind})...", flush=True)
    entries = collect_entries(kind, src_path)
    orig_total = sum(sz for _, sz, _ in entries)
    est_sd_slack = orig_total + len(entries) * 32768  # avg 32 KiB slack per file on 64 KiB exFAT clusters
    print(
        f"[*] Found {len(entries):,} files ({orig_total / 2**20:.1f} MiB logical, "
        f"~{est_sd_slack / 2**20:.0f} MiB on Vita SD card as loose files)",
        flush=True,
    )
    print(
        f"[*] Settings: player={player_kbps}k, keysounds={keysounds_kbps}k, "
        f"opaque PNG->JPG={'off' if not Image_mod else f'q={args.jpg_quality}'}, "
        f"LZ4-HC level={args.level}, workers={args.workers}",
        flush=True,
    )

    # Read all source bytes into memory or stream by groups?
    # Total source is ~930 MiB, so process cleanly per work-group without huge peak RAM:
    # Stage 1: prepare transformed bytes in a temporary staging spool or directly into payload file.
    os.makedirs(out_dir, exist_ok=True)
    tmp_payload = out_path + ".payload.tmp"
    tmp_final = out_path + ".part"

    zf = zipfile.ZipFile(src_path, "r") if kind == "ipa" else None

    def read_entry(idx):
        _rel, _sz, loc = entries[idx]
        if zf is not None:
            return zf.read(loc)
        with open(loc, "rb") as f:
            return f.read()

    # Classify entries
    def target_kbps(rel: str) -> int:
        low = rel.lower()
        if not low.endswith(".mp3"):
            return 0
        if low.startswith("res/player/"):
            return player_kbps
        if low.startswith("res/pattern/"):
            return keysounds_kbps
        return player_kbps  # UI BGM/SFX

    # Group contiguous entries into chunks so peak RAM stays modest (~60-120 MiB) while keeping full parallelism.
    # For MP3s needing re-encode, batch by kbps into FFMPEG_BATCH_SIZE groups.
    dedup_map = {}  # sha256 -> (orig_size, first_block, num_blocks)
    file_recs = []  # (path_hash, name_off, final_size, first_block, num_blocks)
    block_recs = [] # (comp_off_rel_to_payload, comp_size_with_flags)
    str_buf = bytearray()

    stats = {
        "png_conv": 0, "png_saved": 0,
        "mp3_conv": 0, "mp3_saved": 0,
        "dedup_files": 0, "dedup_saved": 0,
        "raw_blocks": 0, "lz4_blocks": 0,
        "final_uncomp": 0,
    }

    payload_off = 0
    total_files = len(entries)
    processed = 0
    last_log = time.time()

    # Process in windows of ~256 files so we overlap ffmpeg / Pillow / LZ4-HC across all CPU cores
    # while writing output in exact sorted order!
    WINDOW = FFMPEG_BATCH_SIZE * max(4, args.workers)

    try:
        with open(tmp_payload, "wb") as fpay, ThreadPoolExecutor(max_workers=args.workers) as pool:
            for win_start in range(0, total_files, WINDOW):
                win_end = min(total_files, win_start + WINDOW)
                if zf is not None:
                    win_raw = [read_entry(i) for i in range(win_start, win_end)]
                else:
                    win_raw = list(pool.map(read_entry, range(win_start, win_end)))
                win_data = list(win_raw)

                # 1) Opaque PNG -> JPEG in parallel
                if Image_mod is not None:
                    png_futs = {}
                    for off_i in range(win_end - win_start):
                        rel = entries[win_start + off_i][0]
                        if rel.lower().endswith(".png") and len(win_raw[off_i]) >= MIN_PNG_TO_JPG_BYTES:
                            png_futs[pool.submit(convert_opaque_png_to_jpg, win_raw[off_i], args.jpg_quality, Image_mod)] = off_i
                    for fut in as_completed(png_futs):
                        off_i = png_futs[fut]
                        new_b, converted = fut.result()
                        if converted:
                            stats["png_conv"] += 1
                            stats["png_saved"] += len(win_raw[off_i]) - len(new_b)
                            win_data[off_i] = new_b

                # 2) Batched parallel MP3 re-encoding
                if ffmpeg is not None:
                    by_kbps = {}
                    for off_i in range(win_end - win_start):
                        kbps = target_kbps(entries[win_start + off_i][0])
                        if kbps > 0:
                            by_kbps.setdefault(kbps, []).append((off_i, win_data[off_i]))
                    mp3_futs = []
                    for kbps, items in by_kbps.items():
                        for bstart in range(0, len(items), FFMPEG_BATCH_SIZE):
                            batch = items[bstart : bstart + FFMPEG_BATCH_SIZE]
                            mp3_futs.append(pool.submit(reencode_mp3_batch, ffmpeg, batch, kbps))
                    for fut in as_completed(mp3_futs):
                        res = fut.result()
                        for off_i, new_b in res.items():
                            if len(new_b) < len(win_data[off_i]):
                                stats["mp3_conv"] += 1
                                stats["mp3_saved"] += len(win_data[off_i]) - len(new_b)
                                win_data[off_i] = new_b

                # 3) Deduplicate by SHA-256 and LZ4-HC compress unique files in parallel
                hashes = [hashlib.sha256(b).digest() for b in win_data]
                comp_futs = {}
                seen_in_win = {}
                for off_i, (h, b) in enumerate(zip(hashes, win_data)):
                    if h in dedup_map or h in seen_in_win:
                        continue
                    seen_in_win[h] = off_i
                    comp_futs[off_i] = pool.submit(compress_file_blocks, b, args.level, lz4_block, args.verify)

                # Wait and emit in exact sorted order
                for off_i in range(win_end - win_start):
                    rel = entries[win_start + off_i][0]
                    b = win_data[off_i]
                    h = hashes[off_i]

                    name_off = len(str_buf)
                    str_buf.extend(rel.encode("utf-8"))
                    str_buf.append(0)
                    phash = fnv1a_64_exact(rel)
                    stats["final_uncomp"] += len(b)

                    if h in dedup_map:
                        _osz, first_blk, nblks = dedup_map[h]
                        stats["dedup_files"] += 1
                        stats["dedup_saved"] += len(b)
                    else:
                        blocks = comp_futs[off_i].result()
                        first_blk = len(block_recs)
                        nblks = len(blocks)
                        for chunk, is_raw in blocks:
                            fpay.write(chunk)
                            csz = len(chunk) | (VLZ4_RAW_FLAG if is_raw else 0)
                            block_recs.append((payload_off, csz))
                            payload_off += len(chunk)
                            if is_raw:
                                stats["raw_blocks"] += 1
                            else:
                                stats["lz4_blocks"] += 1
                        dedup_map[h] = (len(b), first_blk, nblks)

                    file_recs.append((phash, name_off, len(b), first_blk, nblks))

                processed = win_end
                now = time.time()
                if now - last_log >= 2.0 or processed == total_files:
                    pct = 100.0 * processed / total_files
                    elapsed = now - t_start
                    print(
                        f"  [{pct:5.1f}%] {processed:,}/{total_files:,} files  "
                        f"payload={payload_off / 2**20:.1f} MiB  ({elapsed:.1f}s)",
                        flush=True,
                    )
                    last_log = now

        # Assemble final VLZ4 file: Header + File Table + Block Table + String Table + Payload
        hdr_size = 32
        ftbl_size = len(file_recs) * 24
        btbl_size = len(block_recs) * 12
        data_start = hdr_size + ftbl_size + btbl_size + len(str_buf)

        print(f"[*] Writing final archive {out_path}...", flush=True)
        with open(tmp_final, "wb") as fout, open(tmp_payload, "rb") as fpay:
            fout.write(struct.pack(
                "<4s7I",
                VLZ4_MAGIC, VLZ4_VERSION, VLZ4_BLOCK_SIZE,
                len(file_recs), len(block_recs), len(str_buf), 0, 0,
            ))
            for phash, noff, osz, fblk, nblks in file_recs:
                fout.write(struct.pack("<Q4I", phash, noff, osz, fblk, nblks))
            for rel_off, csz in block_recs:
                fout.write(struct.pack("<QI", data_start + rel_off, csz))
            fout.write(str_buf)
            shutil.copyfileobj(fpay, fout, length=4 * 1024 * 1024)

        os.replace(tmp_final, out_path)
    finally:
        if zf is not None:
            zf.close()
        for p in (tmp_payload, tmp_final):
            if os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass

    final_sz = os.path.getsize(out_path)
    elapsed = time.time() - t_start
    print()
    print(f"[+] Done in {elapsed:.1f}s!")
    print(f"    Files packed  : {len(file_recs):,} ({stats['lz4_blocks']:,} LZ4 blocks, {stats['raw_blocks']:,} raw blocks)")
    if stats["png_conv"]:
        print(f"    Opaque PNG->JPG: {stats['png_conv']:,} files (-{stats['png_saved'] / 2**20:.1f} MiB)")
    if stats["mp3_conv"]:
        print(f"    MP3 re-encoded : {stats['mp3_conv']:,} files (-{stats['mp3_saved'] / 2**20:.1f} MiB)")
    if stats["dedup_files"]:
        print(f"    Deduplicated   : {stats['dedup_files']:,} files (-{stats['dedup_saved'] / 2**20:.1f} MiB)")
    print(
        f"    Size           : {orig_total / 2**20:.1f} MiB logical (~{est_sd_slack / 2**20:.0f} MiB on Vita SD) "
        f"-> {final_sz / 2**20:.1f} MiB (1 single file!)"
    )
    print()
    print("Next step: copy the single file below to your PS Vita:")
    print(f"  {out_path}  ->  ux0:data/djmaxray/djmax_data.vlz4")
    print("(You can delete ux0:data/djmaxray/iMP.app after copying djmax_data.vlz4.)")


def main():
    ap = argparse.ArgumentParser(
        description="Pack and compress DJMAX Ray (iOS 1.0.11) into a single djmax_data.vlz4 archive for PS Vita."
    )
    ap.add_argument("input", nargs="?", default=None, help="Path to DJMAX Ray .ipa or unpacked iMP.app folder")
    ap.add_argument("out_dir", nargs="?", default=None, help="Output directory (default: ./copy_to_vita)")
    ap.add_argument("--audio-kbps", type=int, default=80, help="Target MP3 bitrate in kbps (default: 80; 0 = original)")
    ap.add_argument("--player-kbps", type=int, default=None, help="Override bitrate for Res/player/*.mp3")
    ap.add_argument("--keysounds-kbps", type=int, default=None, help="Override bitrate for Res/pattern/*/*.mp3")
    ap.add_argument("--fast", action="store_true", help="Fast mode (~15s): keep keysounds untouched, compress player MP3s & PNGs")
    ap.add_argument("--jpg-quality", type=int, default=90, help="JPEG quality for opaque PNGs (default: 90; 0 = off)")
    ap.add_argument("--no-jpg", action="store_true", help="Disable opaque PNG -> JPEG conversion")
    ap.add_argument("--level", type=int, default=9, help="LZ4-HC level 1..12 (default: 9)")
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 4, help="Parallel worker threads")
    ap.add_argument("--verify", action="store_true", help="Verify every LZ4 block after compression")
    ap.add_argument("--force", action="store_true", help="Overwrite existing djmax_data.vlz4")
    args = ap.parse_args()

    if args.no_jpg:
        args.jpg_quality = 0
    kind, src_path = resolve_input(args.input)
    out_dir = os.path.abspath(args.out_dir) if args.out_dir else os.path.join(os.path.dirname(src_path), "copy_to_vita")
    pack_djmax(kind, src_path, out_dir, args)


if __name__ == "__main__":
    main()
