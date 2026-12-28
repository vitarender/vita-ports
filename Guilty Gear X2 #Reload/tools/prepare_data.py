#!/usr/bin/env python3
"""Prepare Guilty Gear X2 #Reload PC game data for PS Vita (HW .mp4 movies + single VLZ4 container).

Compresses cddata00..06.bin and music/*.ogg into a single seekable LZ4-HC archive
(ggx2_data.vlz4), transcodes movie/*.mpg to PS Vita hardware-decodable H.264/AAC .mp4,
deduplicates the redundant 22kHz/44kHz music folders, and omits the bonus MP3 Soundtrack/.

Usage:
  prepare_data.py pack <game dir> <out dir> [opts]
  prepare_data.py movies <game dir> <out dir> [opts]

Options:
  --music 44k | 22k   Which OGG music quality to pack (default: 44k; 22k saves ~36 MB extra)
  --crf N             x264 quality factor for movies (default: 21)
  --maxrate RATE      Peak movie bitrate (default: 1500k)
  --fps N             Movie framerate cap (default: 30; use 60 for 60fps movies)
  --level N           LZ4-HC compression level 1..12 (default: 9)
  --force             Rebuild .mp4 files and ggx2_data.vlz4 even if present

Container format (ggx2_data.vlz4, magic "GGPK" v1):
  Header (32 B):      "GGPK", version=1, block_size=65536, num_files, num_blocks, str_bytes, 0, 0
  File table (24 B):  uint64 path_hash (FNV-1a lowercase POSIX relpath), uint32 name_off,
                      uint32 orig_size, uint32 first_block, uint32 num_blocks
  Block table (12 B): uint64 comp_off, uint32 comp_size (bit 31 = raw uncompressed block)
  String table:       NUL-terminated original-case relative paths from game root
  Payload:            Sequential 64 KiB LZ4-HC blocks (or raw when incompressible)
"""
from concurrent.futures import ThreadPoolExecutor
import glob
import os
import shutil
import struct
import subprocess
import sys
import time

GGPK_MAGIC = b"GGPK"
GGPK_VERSION = 1
GGPK_BLOCK_SIZE = 65536
GGPK_RAW_FLAG = 0x80000000


def fnv1a_64_lower(s: str) -> int:
    h = 14695981039346656037
    for b in s.replace("\\", "/").lower().encode("ascii", errors="replace"):
        h = ((h ^ b) * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return h


def find_ffmpeg():
    cands = [os.environ.get("FFMPEG"), shutil.which("ffmpeg")]
    local = os.environ.get("LOCALAPPDATA", "")
    cands += sorted(glob.glob(os.path.join(local, "Microsoft", "WinGet", "Packages",
                                           "Gyan.FFmpeg*", "ffmpeg-*", "bin", "ffmpeg.exe")))
    for c in cands:
        if c and os.path.isfile(c):
            return c
    sys.exit("ffmpeg not found: install it or set FFMPEG")


def probe(ffmpeg, path):
    ffprobe = os.path.join(os.path.dirname(ffmpeg), "ffprobe" + (".exe" if ffmpeg.endswith(".exe") else ""))
    try:
        out = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries",
             "stream=codec_type,width,height:format=duration",
             "-of", "default=nw=1", path],
            capture_output=True, text=True, check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    w = h = 0
    dur = 0.0
    has_audio = False
    for line in out.splitlines():
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k == "width" and not w:
            try: w = int(v)
            except ValueError: pass
        elif k == "height" and not h:
            try: h = int(v)
            except ValueError: pass
        elif k == "duration":
            try: dur = float(v)
            except ValueError: pass
        elif k == "codec_type" and v == "audio":
            has_audio = True
    return (w, h, dur, has_audio) if (w and h) else None


def convert_movies(game, out, crf=21, maxrate="1500k", fps=30, force=False):
    ffmpeg = find_ffmpeg()
    mdir = os.path.join(game, "movie")
    if not os.path.isdir(mdir):
        print("[!] no movie/ folder found, skipping movies")
        return

    src = []
    for fn in sorted(os.listdir(mdir)):
        if fn.lower().endswith(".mpg"):
            src.append((os.path.splitext(fn)[0].lower(), os.path.join(mdir, fn)))
    if not src:
        return

    out_m = os.path.join(out, "movie")
    os.makedirs(out_m, exist_ok=True)
    rate = int(maxrate.rstrip("kK")) if maxrate[-1:] in "kK" else int(maxrate) // 1000
    before = after = 0
    t0 = time.time()

    for stem, p in src:
        dst = os.path.join(out_m, stem + ".mp4")
        before += os.path.getsize(p)
        info = probe(ffmpeg, p)
        if not info:
            print(f"[!] {stem}: cannot probe, skipped")
            continue
        w, h, secs, has_audio = info
        done = probe(ffmpeg, dst) if os.path.exists(dst) and not force else None
        if done and (secs <= 0 or abs(done[2] - secs) < 1.5):
            after += os.path.getsize(dst)
            print(f"[=] movie/{stem}.mp4 already ready ({os.path.getsize(dst) / 2**20:.1f} MB)")
            continue

        tmp = dst + ".part.mp4"
        vf = f"scale=640:480:flags=lanczos,setsar=1/1,fps={fps}"
        cmd = [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", p,
            "-map", "0:v:0",
            "-c:v", "libx264", "-preset", "medium", "-profile:v", "baseline", "-level:v", "3.1",
            "-pix_fmt", "yuv420p", "-crf", str(crf),
            "-maxrate", f"{rate}k", "-bufsize", f"{2 * rate}k",
            "-vf", vf,
        ]
        if has_audio:
            cmd += ["-map", "0:a:0?", "-c:a", "aac", "-b:a", "96k", "-ar", "48000", "-ac", "2"]
        else:
            cmd += ["-an"]
        cmd += ["-movflags", "+faststart", tmp]

        t = time.time()
        r = subprocess.run(cmd)
        if r.returncode != 0 or not probe(ffmpeg, tmp):
            print(f"[!] {stem}: ffmpeg failed ({r.returncode})")
            if os.path.exists(tmp):
                os.remove(tmp)
            continue
        os.replace(tmp, dst)
        sz = os.path.getsize(dst)
        after += sz
        print(f"[+] movie/{stem}.mp4  {secs:5.1f}s  "
              f"{os.path.getsize(p) / 2**20:6.1f} MB -> {sz / 2**20:5.1f} MB  ({time.time() - t:.1f}s)",
              flush=True)

    print(f"[*] {len(src)} movies: {before / 2**20:.1f} MB -> {after / 2**20:.1f} MB in {time.time() - t0:.1f}s")


def _compress_block(args):
    raw, level, lz4_block = args
    comp = lz4_block.compress(raw, mode="high_compression", compression=level, store_size=False)
    if len(comp) < len(raw):
        return comp, False
    return raw, True


def pack_vlz4(game, out_path, music_mode="44k", level=9, force=False):
    try:
        import lz4.block as lz4_block
    except ImportError:
        sys.exit("python 'lz4' package not found: install with 'pip install lz4'")

    items = []
    # 1. Root cddata*.bin archives
    for fn in sorted(os.listdir(game)):
        low = fn.lower()
        full = os.path.join(game, fn)
        if os.path.isfile(full) and low.startswith("cddata") and low.endswith(".bin"):
            items.append((low, fn, full, os.path.getsize(full)))

    # 2. Single music quality set (44k or 22k; VFS aliases the other transparently)
    music_dir = os.path.join(game, "music", music_mode)
    if not os.path.isdir(music_dir):
        other = "22k" if music_mode == "44k" else "44k"
        music_dir = os.path.join(game, "music", other)
        music_mode = other
    if os.path.isdir(music_dir):
        for fn in sorted(os.listdir(music_dir)):
            if fn.lower().endswith(".ogg"):
                full = os.path.join(music_dir, fn)
                rel = f"music/{music_mode}/{fn}"
                items.append((rel.lower(), rel, full, os.path.getsize(full)))

    items.sort(key=lambda x: x[0])
    if not items:
        sys.exit(f"no cddata*.bin or music/*.ogg found in {game}")

    total_orig_want = sum(x[3] for x in items)

    if os.path.isfile(out_path) and not force:
        with open(out_path, "rb") as f:
            hdr = f.read(32)
            if len(hdr) == 32:
                magic, ver, bs, nfiles, nblocks, _sbytes, _, _ = struct.unpack("<4s7I", hdr)
                if magic == GGPK_MAGIC and ver == GGPK_VERSION and bs == GGPK_BLOCK_SIZE and nfiles == len(items):
                    ftbl = f.read(nfiles * 24)
                    if len(ftbl) == nfiles * 24:
                        cur_orig = sum(struct.unpack_from("<I", ftbl, i * 24 + 12)[0] for i in range(nfiles))
                        if cur_orig == total_orig_want:
                            print(f"[=] {os.path.basename(out_path)} already up to date "
                                  f"({nfiles} files, {nblocks} blocks, {os.path.getsize(out_path) / 2**20:.1f} MB)")
                            return

    t0 = time.time()
    str_buf = bytearray()
    file_metas = []
    total_blocks = 0
    for _key, rel, full, sz in items:
        name_off = len(str_buf)
        str_buf.extend(rel.encode("ascii", errors="replace"))
        str_buf.append(0)
        nblks = (sz + GGPK_BLOCK_SIZE - 1) // GGPK_BLOCK_SIZE if sz > 0 else 0
        file_metas.append((fnv1a_64_lower(rel), name_off, sz, total_blocks, nblks, full, rel))
        total_blocks += nblks

    data_start = 32 + len(file_metas) * 24 + total_blocks * 12 + len(str_buf)
    print(f"[*] Packing {len(file_metas)} files ({total_orig_want / 2**20:.1f} MB, {total_blocks} blocks) "
          f"into {out_path} (LZ4-HC level {level}, music={music_mode})...", flush=True)

    tmp_path = out_path + ".part"
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    block_entries = []
    raw_blocks = comp_blocks = 0
    done_orig = 0
    last_log = t0

    workers = max(1, min(8, os.cpu_count() or 4))
    with open(tmp_path, "wb") as out_f, ThreadPoolExecutor(max_workers=workers) as pool:
        out_f.write(b"\x00" * data_start)
        cur_off = data_start
        for idx, (_ph, _noff, sz, _fblk, _nblks, full, _rel) in enumerate(file_metas):
            if sz == 0:
                continue
            with open(full, "rb") as in_f:
                data = in_f.read()
            chunks = [(data[o:o + GGPK_BLOCK_SIZE], level, lz4_block)
                      for o in range(0, sz, GGPK_BLOCK_SIZE)]
            results = [_compress_block(c) for c in chunks] if len(chunks) <= 2 else list(pool.map(_compress_block, chunks))
            for payload, is_raw in results:
                out_f.write(payload)
                csz = len(payload) | (GGPK_RAW_FLAG if is_raw else 0)
                block_entries.append((cur_off, csz))
                cur_off += len(payload)
                if is_raw: raw_blocks += 1
                else: comp_blocks += 1

            done_orig += sz
            now = time.time()
            if now - last_log >= 2.0 or idx + 1 == len(file_metas):
                pct = done_orig * 100.0 / total_orig_want
                ratio = (cur_off - data_start) * 100.0 / done_orig
                print(f"    [{pct:5.1f}%] {idx + 1}/{len(file_metas)} files  "
                      f"{done_orig / 2**20:6.1f} MB -> {(cur_off - data_start) / 2**20:6.1f} MB ({ratio:4.1f}%)",
                      flush=True)
                last_log = now

        assert len(block_entries) == total_blocks
        out_f.seek(0)
        out_f.write(struct.pack("<4s7I", GGPK_MAGIC, GGPK_VERSION, GGPK_BLOCK_SIZE,
                                len(file_metas), total_blocks, len(str_buf), 0, 0))
        for ph, noff, sz, fblk, nblks, _full, _rel in file_metas:
            out_f.write(struct.pack("<Q4I", ph, noff, sz, fblk, nblks))
        for coff, csz in block_entries:
            out_f.write(struct.pack("<QI", coff, csz))
        out_f.write(str_buf)

    # Spot-verify 3 sample blocks
    with open(tmp_path, "rb") as vf:
        vhdr = struct.unpack("<4s7I", vf.read(32))
        assert vhdr[0] == GGPK_MAGIC and vhdr[3] == len(file_metas)
        for si in sorted({0, len(file_metas) // 2, len(file_metas) - 1}):
            _ph, _noff, sz, fblk, _nblks, full, _rel = file_metas[si]
            with open(full, "rb") as orig_f:
                orig_first = orig_f.read(min(sz, GGPK_BLOCK_SIZE))
            coff, csz = block_entries[fblk]
            vf.seek(coff)
            blob = vf.read(csz & ~GGPK_RAW_FLAG)
            dec = blob if (csz & GGPK_RAW_FLAG) else lz4_block.decompress(blob, uncompressed_size=len(orig_first))
            if dec != orig_first:
                sys.exit(f"VLZ4 verification failed on {full}!")

    os.replace(tmp_path, out_path)
    out_sz = os.path.getsize(out_path)
    saved = (1.0 - out_sz / total_orig_want) * 100.0
    print(f"[+] ggx2_data.vlz4 verified: {len(file_metas)} files, "
          f"{comp_blocks} compressed + {raw_blocks} raw blocks, "
          f"{total_orig_want / 2**20:.1f} MB -> {out_sz / 2**20:.1f} MB "
          f"(-{saved:.1f}%) in {time.time() - t0:.1f}s")


def main():
    args = sys.argv[1:]
    cmd = "pack"
    if args and args[0] in ("pack", "movies"):
        cmd = args.pop(0)

    music = "44k"
    crf = 21
    maxrate = "1500k"
    fps = 30
    level = 9
    force = False
    pos = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--music" and i + 1 < len(args): music = args[i + 1]; i += 2
        elif a == "--crf" and i + 1 < len(args): crf = int(args[i + 1]); i += 2
        elif a == "--maxrate" and i + 1 < len(args): maxrate = args[i + 1]; i += 2
        elif a == "--fps" and i + 1 < len(args): fps = int(args[i + 1]); i += 2
        elif a == "--level" and i + 1 < len(args): level = int(args[i + 1]); i += 2
        elif a == "--force": force = True; i += 1
        elif a.startswith("-"): sys.exit(f"unknown option: {a}")
        else: pos.append(a); i += 1

    game = pos[0] if len(pos) >= 1 else "."
    out  = pos[1] if len(pos) >= 2 else os.path.join(os.getcwd(), "copy_to_vita")

    if cmd == "movies":
        convert_movies(game, out, crf=crf, maxrate=maxrate, fps=fps, force=force)
        return

    exe_src = os.path.join(game, "ggx2.exe")
    if not os.path.isfile(exe_src):
        sys.exit(f"ggx2.exe not found in {game}")
    os.makedirs(out, exist_ok=True)
    exe_dst = os.path.join(out, "ggx2.exe")
    if not os.path.isfile(exe_dst) or os.path.getsize(exe_dst) != os.path.getsize(exe_src):
        shutil.copy2(exe_src, exe_dst)
        print("[+] copied ggx2.exe")
    else:
        print("[=] ggx2.exe already up to date")

    convert_movies(game, out, crf=crf, maxrate=maxrate, fps=fps, force=force)
    pack_vlz4(game, os.path.join(out, "ggx2_data.vlz4"), music_mode=music, level=level, force=force)

    total = sum(os.path.getsize(os.path.join(r, fn)) for r, _, fns in os.walk(out) for fn in fns)
    nfiles = sum(len(fns) for _, _, fns in os.walk(out))
    print(f"\n[*] copy_to_vita ready in: {out}")
    print(f"    Total: {nfiles} files, {total / 2**20:.1f} MB")
    print("    Copy the contents into ux0:data/ggx2/ on your PS Vita.")


if __name__ == "__main__":
    main()
