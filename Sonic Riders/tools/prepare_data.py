#!/usr/bin/env python3
"""Prepare Sonic Riders PC game data for PS Vita (HW .mp4 movies + single VLZ4 container).

The output is created on the user's machine from their own copy of the game
and is never committed to this repository or bundled in the VPK.

Usage:
  prepare_data.py [opts]                                 Pack game in current directory -> ./copy_to_vita
  prepare_data.py pack   [game dir] [out dir] [opts]     Build copy_to_vita with SonicRiders.exe, Save/, Data/*.mp4, and Data/sr_data.vlz4
  prepare_data.py movies <game dir> <out dir> [opts]     Convert Data/*.SFD -> Data/*.mp4 only
  prepare_data.py stage  <game dir> <out dir> [opts]     Legacy loose-file staging (Data/* without .SFD + Data/*.mp4)

Options:
  --res 640x480 | 960x544   Fullscreen cutscene output size (default: 640x480,
                            exact 4:3 source; 960x544 stretches to full Vita
                            16:9 screen). Menu monitor previews (MENU01..06)
                            always stay at 320x240 to match the TV monitor UVs.
  --crf N                   x264 quality factor (default: 21)
  --maxrate RATE            Peak video bitrate (default: 1600k)
  --level N                 LZ4-HC compression level 1..12 (default: 9)
  --only NAME,...           Comma-separated movie stems (e.g. TITLE_X,MENU01)
  --ps2-iso PATH            Optional PS2 Sonic Riders .iso (2048/2352/2448 B/sector):
                            extracts & converts the missing English E-10000G/E-10000R
                            voice banks (10er1.dat / 10er2.dat) from SND.DAT into PC
                            xobxKPTD PCM16 format (hybrid mode: keeps 44.1 kHz PC voices
                            for the other characters while fixing shifted cue slots)
  --no-voice-fix            Skip automatic PC English voice-bank cue repair
  --remove-sfd              Delete matching <out dir>/Data/*.SFD once .mp4 is verified
  --force                   Re-encode .mp4 files and rebuild sr_data.vlz4 even if present

Single VLZ4 container format (Data/sr_data.vlz4, magic "SRPK" v1):
  Header (32 B):      "SRPK", version=1, block_size=65536, num_files, num_blocks, str_bytes, 0, 0
  File table (24 B):  uint64 path_hash (FNV-1a lowercase POSIX relpath), uint32 name_off,
                      uint32 orig_size, uint32 first_block, uint32 num_blocks
  Block table (12 B): uint64 comp_off, uint32 comp_size (bit 31 = raw uncompressed block)
  String table:       NUL-terminated original-case relative paths inside Data/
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

SRPK_MAGIC = b"SRPK"
SRPK_VERSION = 1
SRPK_BLOCK_SIZE = 65536
SRPK_RAW_FLAG = 0x80000000

PC_VOICE_DROP_SPECS = [
    ("10sonic.dat",  8, 5, "rate22k"),
    ("10tails.dat", 10, 5, "rate22k"),
    ("10knuck.dat",  9, 4, "rate22k"),
    ("10wave.dat",  10, 5, "rate22k"),
    ("10amy.dat",   10, 5, "dup:4"),
    ("10cream.dat",  9, 5, "dup:0"),
    ("10eggm.dat",  10, 5, "dup:0"),
    ("10rouge.dat",  9, 5, "dup:0"),
    ("10shado.dat", 10, 5, "dup:0"),
    ("10storm.dat", 10, 5, "dup:0"),
]

_PS2_VAG_COEFFS = (
    (0.0, 0.0),
    (60.0 / 64.0, 0.0),
    (115.0 / 64.0, -52.0 / 64.0),
    (98.0 / 64.0, -55.0 / 64.0),
    (122.0 / 64.0, -60.0 / 64.0),
)


def _decode_ps2_vag_pcm16(data: bytes) -> bytes:
    """Decode PS2 SPU2 4-bit ADPCM (VAG, 16-byte blocks -> 28 samples) to signed 16-bit LE PCM."""
    samples = []
    s1 = 0.0
    s2 = 0.0
    for off in range(0, len(data) - 15, 16):
        pred_shift = data[off]
        flags = data[off + 1]
        if flags == 7:
            break
        shift = pred_shift & 0x0F
        pred = (pred_shift >> 4) & 0x0F
        f0, f1 = _PS2_VAG_COEFFS[pred] if pred < len(_PS2_VAG_COEFFS) else (0.0, 0.0)
        for b in data[off + 2 : off + 16]:
            for nib in (b & 0x0F, (b >> 4) & 0x0F):
                s = nib << 12
                if s & 0x8000:
                    s -= 0x10000
                val = (s >> shift) + s1 * f0 + s2 * f1
                s2 = s1
                s1 = val
                iv = int(round(val))
                if iv > 32767:
                    iv = 32767
                elif iv < -32768:
                    iv = -32768
                samples.append(iv)
        if flags == 1:
            break
    return struct.pack(f"<{len(samples)}h", *samples)


def _align(v: int, a: int) -> int:
    return (v + a - 1) & ~(a - 1)


def _build_pc_dtpk(template: bytes, tones: list, waves: list) -> bytes:
    """Assemble a valid PC xobxKPTD/xobxDDNS bank from a PC template, tone entries (68 B each),
    and wave list of (loop, nsamp, fmt, rate, pcm_bytes)."""
    if len(template) < 0x294 or template[0:8] != b"xobxKPTD" or template[0x60:0x68] != b"xobxDDNS":
        raise ValueError("invalid xobxKPTD template")
    nw = len(waves)
    if nw == 0 or len(tones) != nw:
        raise ValueError("tones/waves count mismatch")

    ptrs = list(struct.unpack_from("<10I", template, 0x98))
    p3 = ptrs[3]
    p4_old = ptrs[4]
    p3_h0, p3_h1, p3_h2, _ = struct.unpack_from("<IHHI", template, p3)
    p4_hdr = bytearray(template[p4_old : p4_old + 48])
    p4_hdr[16] = nw - 1

    p3_buf = bytearray()
    p3_buf.extend(struct.pack("<IHHI", p3_h0, p3_h1, p3_h2, nw - 1))
    seq_base = 12 + nw * 4
    for i in range(nw):
        p3_buf.extend(struct.pack("<I", seq_base + i * 6))
    for i in range(nw):
        p3_buf.extend(bytes((0xC0, 0xDF, i, 0x7F, 0x80, 0xFF)))
    while len(p3_buf) & 3:
        p3_buf.append(0)

    p4_new = p3 + len(p3_buf)
    p4_buf = bytearray(p4_hdr)
    for i, t in enumerate(tones):
        tb = bytearray(t)
        tb[0] = i
        tb[2] = i
        p4_buf.extend(tb)

    p7_new = p4_new + len(p4_buf)
    p8_new = p7_new + 4
    wave_data_start = p8_new + 4 + nw * 20

    wave_tbl = bytearray(struct.pack("<I", nw - 1))
    wave_blob = bytearray()
    cur_off = wave_data_start
    for loop, nsamp, fmt, rate, payload in waves:
        pad = (-len(payload)) & 3
        bsz = len(payload) + pad
        wave_tbl.extend(struct.pack("<IIIHHI", cur_off, loop, nsamp, fmt, rate, bsz))
        wave_blob.extend(payload)
        if pad:
            wave_blob.extend(b"\x00" * pad)
        cur_off += bsz

    p9_new = cur_off
    ddns_sz = p9_new - 0x80
    dsz = _align(p9_new + 1, 32)
    total_sz = _align(dsz, 2048)

    out = bytearray(template[0:p3])
    out.extend(p3_buf)
    out.extend(p4_buf)
    out.extend(b"\x00\x00\x00\x00")
    out.extend(wave_tbl)
    out.extend(wave_blob)
    if len(out) < total_sz:
        out.extend(b"\x00" * (total_sz - len(out)))

    struct.pack_into("<II", out, 0x0C, total_sz, dsz)
    struct.pack_into("<I", out, 0x6C, ddns_sz)
    ptrs[4] = p4_new
    ptrs[7] = p7_new
    ptrs[8] = p8_new
    ptrs[9] = p9_new
    struct.pack_into("<10I", out, 0x98, *ptrs)
    return bytes(out)


def repair_pc_voice_bank(data: bytes, expected_nw: int, drop_idx: int, check_kind: str):
    """Remove the accidental extra/duplicate wave slot from a PC English 10*.dat bank.
    Returns repaired bytes, or None if the file does not match the buggy PC layout."""
    if len(data) < 0x300 or data[0:8] != b"xobxKPTD" or data[0x60:0x68] != b"xobxDDNS":
        return None
    ptrs = struct.unpack_from("<10I", data, 0x98)
    p4, p7, p8 = ptrs[4], ptrs[7], ptrs[8]
    if not p4 or not p8:
        return None
    nw = struct.unpack_from("<I", data, p8)[0] + 1
    if nw != expected_nw or drop_idx >= nw:
        return None
    if (p7 - (p4 + 48)) // 68 != nw:
        return None

    tones = [data[p4 + 48 + i * 68 : p4 + 48 + (i + 1) * 68] for i in range(nw)]
    waves = []
    for i in range(nw):
        off, loop, nsamp, fmt, rate, bsz = struct.unpack_from("<IIIHHI", data, p8 + 4 + i * 20)
        waves.append((loop, nsamp, fmt, rate, data[off : off + bsz]))

    if check_kind == "rate22k":
        if waves[drop_idx][3] != 22050 or waves[drop_idx][1] != 36179:
            return None
    elif check_kind.startswith("dup:"):
        ref_idx = int(check_kind.split(":", 1)[1])
        if waves[drop_idx][4] != waves[ref_idx][4]:
            return None

    kept_tones = [t for i, t in enumerate(tones) if i != drop_idx]
    kept_waves = [w for i, w in enumerate(waves) if i != drop_idx]
    return _build_pc_dtpk(data, kept_tones, kept_waves)


def extract_ps2_robot_voices(iso_path: str, data_src: str) -> dict:
    """Extract English E-10000G (10er1.dat) and E-10000R (10er2.dat) from a PS2 Sonic Riders ISO."""
    if not os.path.isfile(iso_path):
        sys.exit(f"PS2 ISO not found: {iso_path}")

    with open(iso_path, "rb") as f:
        stride = doff = None
        for s, o in ((2048, 0), (2352, 16), (2352, 24), (2448, 0), (2448, 16), (2448, 24)):
            f.seek(16 * s + o)
            if f.read(6) == b"\x01CD001":
                stride, doff = s, o
                break
        if stride is None:
            sys.exit(f"not a valid ISO9660 PS2 image: {iso_path}")

        def read_sectors(lba: int, nbytes: int) -> bytes:
            out = bytearray()
            rem = nbytes
            cur = lba
            while rem > 0:
                f.seek(cur * stride + doff)
                chunk = f.read(min(2048, rem))
                if not chunk:
                    break
                out.extend(chunk)
                rem -= len(chunk)
                cur += 1
            return bytes(out)

        pvd = read_sectors(16, 2048)
        root_lba = struct.unpack_from("<I", pvd, 156 + 2)[0]
        root_sz = struct.unpack_from("<I", pvd, 156 + 10)[0]

        root_data = read_sectors(root_lba, root_sz)
        snd_lba = snd_sz = 0
        off = 0
        while off < len(root_data):
            rlen = root_data[off]
            if rlen == 0:
                off = ((off // 2048) + 1) * 2048
                continue
            nlen = root_data[off + 32]
            name = root_data[off + 33 : off + 33 + nlen].decode("latin1").split(";")[0].upper()
            if name == "SND.DAT":
                snd_lba = struct.unpack_from("<I", root_data, off + 2)[0]
                snd_sz = struct.unpack_from("<I", root_data, off + 10)[0]
                break
            off += rlen
        if not snd_lba:
            sys.exit(f"SND.DAT not found inside PS2 ISO: {iso_path}")

        cur_lba = snd_lba
        want = {15: ("10er1.dat", "10jer1.dat", 9), 16: ("10er2.dat", "10jer2.dat", 10)}
        extracted = {}
        for idx in range(17):
            hdr = read_sectors(cur_lba, 2048)
            if hdr[0:8] != b"ps2_DTPK":
                sys.exit(f"unexpected header at PS2 SND.DAT bank {idx}: {hdr[:8]!r}")
            _ver, tsz, _tbld = struct.unpack_from("<III", hdr, 8)
            if idx in want:
                dst_low, tpl_low, expect_bid = want[idx]
                raw = read_sectors(cur_lba, tsz)
                bid = struct.unpack_from("<I", raw, 0x84)[0]
                if bid != expect_bid:
                    sys.exit(f"PS2 SND.DAT bank {idx} bank_id={bid} != expected {expect_bid}")
                extracted[dst_low] = (tpl_low, raw)
            cur_lba += (tsz + 2047) // 2048

    pc_lookup = {fn.lower(): os.path.join(data_src, fn) for fn in os.listdir(data_src)}
    result = {}
    for dst_low, (tpl_low, ps2_raw) in extracted.items():
        tpl_path = pc_lookup.get(tpl_low)
        if not tpl_path:
            sys.exit(f"PC template {tpl_low} not found in {data_src}")
        tpl = open(tpl_path, "rb").read()
        tpl_p4 = struct.unpack_from("<10I", tpl, 0x98)[4]
        base_tone = bytearray(tpl[tpl_p4 + 48 : tpl_p4 + 48 + 68])

        _wsz_tot, woff_base = struct.unpack_from("<II", ps2_raw, 0x18)
        ps2_p8 = struct.unpack_from("<10I", ps2_raw, 0x98)[8]
        nw = struct.unpack_from("<I", ps2_raw, ps2_p8)[0] + 1
        tones = []
        waves = []
        for i in range(nw):
            woff, loop, _unk, rate, bsz = struct.unpack_from("<IIHHI", ps2_raw, ps2_p8 + 4 + i * 16)
            vag = ps2_raw[woff_base + woff : woff_base + woff + bsz]
            pcm = _decode_ps2_vag_pcm16(vag)
            nsamp = len(pcm) // 2
            tb = bytearray(base_tone)
            tune = -1347 if rate <= 24000 else -147
            struct.pack_into("<h", tb, 12, tune)
            tones.append(bytes(tb))
            waves.append((0, nsamp, 0, rate, pcm))

        result[dst_low] = _build_pc_dtpk(tpl, tones, waves)
        print(f"[+] Restored {dst_low} from PS2 ISO ({nw} waves, {len(result[dst_low]) / 1024:.1f} KiB PCM16)")
    return result


def build_voice_overrides(data_src: str, ps2_iso=None, voice_fix: bool = True) -> dict:
    """Build in-memory Data/ file overrides for hybrid English voice repair."""
    overrides = {}
    if not voice_fix and not ps2_iso:
        return overrides

    pc_files = {fn.lower(): os.path.join(data_src, fn) for fn in os.listdir(data_src)}

    if voice_fix:
        repaired = []
        for low, exp_nw, drop_idx, chk in PC_VOICE_DROP_SPECS:
            p = pc_files.get(low)
            if not p or not os.path.isfile(p):
                continue
            fixed = repair_pc_voice_bank(open(p, "rb").read(), exp_nw, drop_idx, chk)
            if fixed is not None:
                overrides[low] = fixed
                repaired.append(os.path.basename(p))
        if repaired:
            print(f"[+] Hybrid voice fix: repaired {len(repaired)} PC English banks (44.1 kHz): "
                  + ", ".join(repaired))

    if ps2_iso:
        overrides.update(extract_ps2_robot_voices(ps2_iso, data_src))
    elif voice_fix:
        er1 = pc_files.get("10er1.dat")
        if er1 and os.path.getsize(er1) <= 4096:
            print("[i] Tip: pass --ps2-iso \"<path/to/Sonic Riders.iso>\" to also restore "
                  "English E-10000G/E-10000R voices (10er1.dat / 10er2.dat)")

    return overrides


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
    sys.exit("ffmpeg not found: install it (winget install Gyan.FFmpeg) or set FFMPEG")


def probe(ffmpeg, path):
    """Return (width, height, duration_sec, has_audio) or None."""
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
            try:
                w = int(v)
            except ValueError:
                pass
        elif k == "height" and not h:
            try:
                h = int(v)
            except ValueError:
                pass
        elif k == "duration":
            try:
                dur = float(v)
            except ValueError:
                pass
        elif k == "codec_type" and v == "audio":
            has_audio = True
    if not w or not h:
        return None
    return w, h, dur, has_audio


def remove_out_sfd(out_data, stem):
    removed = 0
    for fn in list(os.listdir(out_data)):
        if fn.lower() == (stem + ".sfd").lower():
            p = os.path.join(out_data, fn)
            removed += os.path.getsize(p)
            os.remove(p)
            print(f"[-] removed {fn} ({removed / 2**20:.1f} MB freed)")
    return removed


def find_existing_mp4(directory, stem):
    want = (stem + ".mp4").lower()
    if not os.path.isdir(directory):
        return None
    for fn in os.listdir(directory):
        if fn.lower() == want:
            return os.path.join(directory, fn)
    return None


def movies(game, out, res, crf, maxrate, only, force=False, remove_sfd=False):
    ffmpeg = find_ffmpeg()
    data_dir = os.path.join(game, "Data")
    if not os.path.isdir(data_dir):
        data_dir = game

    src = []
    seen = set()
    for fn in sorted(os.listdir(data_dir)):
        if fn.lower().endswith(".sfd"):
            stem = os.path.splitext(fn)[0].upper()
            if stem not in seen:
                seen.add(stem)
                src.append((stem, os.path.join(data_dir, fn)))
    for fn in sorted(os.listdir(data_dir)):
        if fn.lower().endswith(".mp4"):
            stem = os.path.splitext(fn)[0].upper()
            if stem not in seen:
                seen.add(stem)
                src.append((stem, os.path.join(data_dir, fn)))

    if only:
        want = {s.upper() for s in only}
        src = [(st, p) for st, p in src if st in want]
    if not src:
        sys.exit(f"no *.SFD or *.mp4 files found in {data_dir}")

    out_data = os.path.join(out, "Data")
    os.makedirs(out_data, exist_ok=True)
    rate = int(maxrate.rstrip("kK")) if maxrate[-1:] in "kK" else int(maxrate) // 1000
    fs_w, fs_h = (960, 544) if res == "960x544" else (640, 480)
    before = after = freed = 0
    t0 = time.time()

    for stem, p in src:
        dst = os.path.join(out_data, stem + ".mp4")
        before += os.path.getsize(p)
        info = probe(ffmpeg, p)
        if not info:
            print(f"[!] {stem}: cannot probe, skipped")
            continue
        w, h, secs, has_audio = info
        is_menu = stem.startswith("MENU") or (w <= 320 and h <= 240)
        tw, th = (320, 240) if is_menu else (fs_w, fs_h)

        done = probe(ffmpeg, dst) if os.path.exists(dst) and not force else None
        if done and done[0] == tw and done[1] == th and (secs <= 0 or abs(done[2] - secs) < 1.5):
            after += os.path.getsize(dst)
            print(f"[=] {stem}.mp4 already ready ({tw}x{th}, {os.path.getsize(dst) / 2**20:.1f} MB)")
            if remove_sfd and os.path.abspath(out_data) != os.path.abspath(data_dir):
                freed += remove_out_sfd(out_data, stem)
            continue

        src_mp4 = find_existing_mp4(data_dir, stem) if not force else None
        if src_mp4 and os.path.abspath(src_mp4) != os.path.abspath(dst):
            sinfo = probe(ffmpeg, src_mp4)
            if sinfo and sinfo[0] == tw and sinfo[1] == th and (secs <= 0 or abs(sinfo[2] - secs) < 1.5):
                shutil.copy2(src_mp4, dst)
                sz = os.path.getsize(dst)
                after += sz
                print(f"[=] {stem}.mp4 copied existing ({tw}x{th}, {sz / 2**20:.1f} MB)", flush=True)
                if remove_sfd and os.path.abspath(out_data) != os.path.abspath(data_dir):
                    freed += remove_out_sfd(out_data, stem)
                continue

        tmp = dst + ".part.mp4"
        vf = f"scale={tw}:{th}:flags=lanczos,setsar=1/1"
        cmd = [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", p,
            "-map", "0:v:0",
            "-c:v", "libx264", "-preset", "medium", "-profile:v", "baseline", "-level:v", "3.1",
            "-pix_fmt", "yuv420p", "-crf", str(crf),
            "-maxrate", f"{rate}k", "-bufsize", f"{2 * rate}k",
            "-vf", vf,
        ]
        if has_audio and not is_menu:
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
        print(f"[+] {stem}.mp4  {w}x{h}->{tw}x{th}  {secs:6.1f}s  "
              f"{os.path.getsize(p) / 2**20:6.1f} MB -> {sz / 2**20:5.1f} MB  ({time.time() - t:.1f}s)",
              flush=True)
        if remove_sfd and os.path.abspath(out_data) != os.path.abspath(data_dir):
            freed += remove_out_sfd(out_data, stem)

    extra = f", freed {freed / 2**20:.1f} MB of .SFD" if freed else ""
    print(f"[*] {len(src)} movies: {before / 2**20:.1f} MB -> {after / 2**20:.1f} MB in {time.time() - t0:.1f}s{extra}")


def copy_if_needed(src, dst):
    if os.path.isfile(dst):
        s_st, d_st = os.stat(src), os.stat(dst)
        if s_st.st_size == d_st.st_size:
            return False
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)
    return True


def _compress_block(args):
    raw, level, lz4_block = args
    comp = lz4_block.compress(raw, mode="high_compression", compression=level, store_size=False)
    if len(comp) < len(raw):
        return comp, False
    return raw, True


def pack_vlz4_container(data_src, out_path, level=9, force=False, overrides=None):
    try:
        import lz4.block as lz4_block
    except ImportError:
        sys.exit("python 'lz4' package not found: install it with 'pip install lz4'")

    overrides = overrides or {}

    items = []
    for root, _dirs, files in os.walk(data_src):
        rel_dir = os.path.relpath(root, data_src)
        for fn in files:
            low = fn.lower()
            if low.endswith(".sfd") or low.endswith(".mp4") or low == "sr_data.vlz4":
                continue
            rel = fn if rel_dir == "." else (rel_dir.replace("\\", "/") + "/" + fn)
            rel_low = rel.lower()
            full = os.path.join(root, fn)
            ov = overrides.get(rel_low)
            sz = len(ov) if ov is not None else os.path.getsize(full)
            items.append((rel_low, rel, full, sz, ov))

    items.sort(key=lambda x: x[0])
    if not items:
        sys.exit(f"no packable data files found inside {data_src}")

    total_orig_want = sum(x[3] for x in items)

    if os.path.isfile(out_path) and not force:
        with open(out_path, "rb") as f:
            hdr = f.read(32)
            if len(hdr) == 32:
                magic, ver, bs, nfiles, nblocks, sbytes, _, _ = struct.unpack("<4s7I", hdr)
                if magic == SRPK_MAGIC and ver == SRPK_VERSION and bs == SRPK_BLOCK_SIZE and nfiles == len(items):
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
    total_orig = 0
    for _key, rel, full, sz, ov in items:
        name_off = len(str_buf)
        str_buf.extend(rel.encode("ascii", errors="replace"))
        str_buf.append(0)
        nblks = (sz + SRPK_BLOCK_SIZE - 1) // SRPK_BLOCK_SIZE if sz > 0 else 0
        file_metas.append((fnv1a_64_lower(rel), name_off, sz, total_blocks, nblks, full, rel, ov))
        total_blocks += nblks
        total_orig += sz

    hdr_size = 32
    ftbl_size = len(file_metas) * 24
    btbl_size = total_blocks * 12
    data_start = hdr_size + ftbl_size + btbl_size + len(str_buf)

    print(f"[*] Packing {len(file_metas)} files ({total_orig / 2**20:.1f} MB, {total_blocks} blocks) "
          f"into {out_path} (LZ4-HC level {level})...", flush=True)

    tmp_path = out_path + ".part"
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    block_entries = []
    raw_blocks = 0
    comp_blocks = 0
    done_orig = 0
    last_log = t0

    workers = max(1, min(8, os.cpu_count() or 4))
    with open(tmp_path, "wb") as out_f, ThreadPoolExecutor(max_workers=workers) as pool:
        out_f.write(b"\x00" * data_start)
        cur_off = data_start

        for idx, (ph, noff, sz, fblk, nblks, full, _rel, ov) in enumerate(file_metas):
            if sz == 0:
                continue
            if ov is not None:
                data = ov
            else:
                with open(full, "rb") as in_f:
                    data = in_f.read()
            if len(data) != sz:
                sys.exit(f"size mismatch reading {full}: expected {sz}, got {len(data)}")

            chunks = [(data[o:o + SRPK_BLOCK_SIZE], level, lz4_block)
                      for o in range(0, sz, SRPK_BLOCK_SIZE)]
            if len(chunks) <= 2:
                results = [_compress_block(c) for c in chunks]
            else:
                results = list(pool.map(_compress_block, chunks))

            for payload, is_raw in results:
                out_f.write(payload)
                csz = len(payload) | (SRPK_RAW_FLAG if is_raw else 0)
                block_entries.append((cur_off, csz))
                cur_off += len(payload)
                if is_raw:
                    raw_blocks += 1
                else:
                    comp_blocks += 1

            done_orig += sz
            now = time.time()
            if now - last_log >= 2.0 or idx + 1 == len(file_metas):
                pct = (done_orig * 100.0 / total_orig) if total_orig else 100.0
                ratio = ((cur_off - data_start) * 100.0 / done_orig) if done_orig else 100.0
                print(f"    [{pct:5.1f}%] {idx + 1}/{len(file_metas)} files  "
                      f"{done_orig / 2**20:6.1f} MB -> {(cur_off - data_start) / 2**20:6.1f} MB ({ratio:4.1f}%)",
                      flush=True)
                last_log = now

        assert len(block_entries) == total_blocks

        out_f.seek(0)
        out_f.write(struct.pack("<4s7I", SRPK_MAGIC, SRPK_VERSION, SRPK_BLOCK_SIZE,
                                len(file_metas), total_blocks, len(str_buf), 0, 0))
        for ph, noff, sz, fblk, nblks, _full, _rel, _ov in file_metas:
            out_f.write(struct.pack("<Q4I", ph, noff, sz, fblk, nblks))
        for coff, csz in block_entries:
            out_f.write(struct.pack("<QI", coff, csz))
        out_f.write(str_buf)

    with open(tmp_path, "rb") as vf:
        vhdr = struct.unpack("<4s7I", vf.read(32))
        assert vhdr[0] == SRPK_MAGIC and vhdr[3] == len(file_metas) and vhdr[4] == total_blocks
        non_empty = [i for i, m in enumerate(file_metas) if m[2] > 0]
        sample_idxs = sorted({non_empty[0], non_empty[len(non_empty) // 2], non_empty[-1]})
        for si in sample_idxs:
            _ph, _noff, sz, fblk, nblks, full, _rel, ov = file_metas[si]
            if ov is not None:
                orig_first = ov[:min(sz, SRPK_BLOCK_SIZE)]
            else:
                with open(full, "rb") as orig_f:
                    orig_first = orig_f.read(min(sz, SRPK_BLOCK_SIZE))
            coff, csz = block_entries[fblk]
            vf.seek(coff)
            raw_or_comp = vf.read(csz & ~SRPK_RAW_FLAG)
            if csz & SRPK_RAW_FLAG:
                dec = raw_or_comp
            else:
                dec = lz4_block.decompress(raw_or_comp, uncompressed_size=len(orig_first))
            if dec != orig_first:
                sys.exit(f"VLZ4 verification failed on {full}!")

    os.replace(tmp_path, out_path)
    out_sz = os.path.getsize(out_path)
    dt = time.time() - t0
    saved = (1.0 - out_sz / total_orig) * 100.0 if total_orig else 0.0
    print(f"[+] sr_data.vlz4 verified: {len(file_metas)} files, "
          f"{comp_blocks} compressed + {raw_blocks} raw blocks, "
          f"{total_orig / 2**20:.1f} MB -> {out_sz / 2**20:.1f} MB "
          f"(-{saved:.1f}%) in {dt:.1f}s", flush=True)


def pack_copy_to_vita(game, out, res, crf, maxrate, level, only, force=False, ps2_iso=None, voice_fix=True):
    exe_src = os.path.join(game, "SonicRiders.exe")
    data_src = os.path.join(game, "Data")
    if not os.path.isfile(exe_src) or not os.path.isdir(data_src):
        sys.exit(f"expected SonicRiders.exe and Data/ inside {game}")

    os.makedirs(out, exist_ok=True)
    out_data = os.path.join(out, "Data")
    os.makedirs(out_data, exist_ok=True)

    if copy_if_needed(exe_src, os.path.join(out, "SonicRiders.exe")):
        print("[+] copied SonicRiders.exe")
    else:
        print("[=] SonicRiders.exe already up to date")

    save_src = os.path.join(game, "Save")
    if os.path.isdir(save_src):
        out_save = os.path.join(out, "Save")
        os.makedirs(out_save, exist_ok=True)
        for fn in sorted(os.listdir(save_src)):
            sp = os.path.join(save_src, fn)
            if os.path.isfile(sp):
                copy_if_needed(sp, os.path.join(out_save, fn))

    movies(game, out, res, crf, maxrate, only, force=force, remove_sfd=True)

    overrides = build_voice_overrides(data_src, ps2_iso=ps2_iso, voice_fix=voice_fix)

    pack_vlz4_container(data_src, os.path.join(out_data, "sr_data.vlz4"),
                        level=level, force=force, overrides=overrides)

    total = 0
    nfiles = 0
    for root, _dirs, files in os.walk(out):
        for fn in files:
            total += os.path.getsize(os.path.join(root, fn))
            nfiles += 1
    print(f"\n[*] copy_to_vita ready in: {out}")
    print(f"    Total: {nfiles} files, {total / 2**20:.1f} MB")
    print("    Copy the contents of this folder into ux0:data/sonicriders/ on your PS Vita.")


def stage(game, out, res, crf, maxrate, only, force=False, ps2_iso=None, voice_fix=True):
    exe_src = os.path.join(game, "SonicRiders.exe")
    data_src = os.path.join(game, "Data")
    if not os.path.isfile(exe_src) or not os.path.isdir(data_src):
        sys.exit(f"expected SonicRiders.exe and Data/ inside {game}")
    os.makedirs(out, exist_ok=True)
    copied = 0
    if copy_if_needed(exe_src, os.path.join(out, "SonicRiders.exe")):
        copied += 1

    overrides = build_voice_overrides(data_src, ps2_iso=ps2_iso, voice_fix=voice_fix)

    out_data = os.path.join(out, "Data")
    os.makedirs(out_data, exist_ok=True)
    skipped_sfd = 0
    for root, _dirs, files in os.walk(data_src):
        rel = os.path.relpath(root, data_src)
        dst_dir = out_data if rel == "." else os.path.join(out_data, rel)
        os.makedirs(dst_dir, exist_ok=True)
        for fn in sorted(files):
            if fn.lower().endswith(".sfd"):
                skipped_sfd += 1
                continue
            rel_path = fn if rel == "." else (rel.replace("\\", "/") + "/" + fn)
            ov = overrides.get(rel_path.lower())
            dp = os.path.join(dst_dir, fn)
            if ov is not None:
                if not os.path.isfile(dp) or os.path.getsize(dp) != len(ov):
                    with open(dp, "wb") as wf:
                        wf.write(ov)
                    copied += 1
                continue
            sp = os.path.join(root, fn)
            if copy_if_needed(sp, dp):
                copied += 1

    save_src = os.path.join(game, "Save")
    if os.path.isdir(save_src):
        out_save = os.path.join(out, "Save")
        os.makedirs(out_save, exist_ok=True)
        for fn in sorted(os.listdir(save_src)):
            sp = os.path.join(save_src, fn)
            if os.path.isfile(sp) and copy_if_needed(sp, os.path.join(out_save, fn)):
                copied += 1

    print(f"[*] staged {copied} new/updated files (skipped {skipped_sfd} raw .SFD files)")
    movies(game, out, res, crf, maxrate, only, force=force, remove_sfd=True)

    total = 0
    nfiles = 0
    for root, _dirs, files in os.walk(out):
        for fn in files:
            total += os.path.getsize(os.path.join(root, fn))
            nfiles += 1
    print(f"[*] Vita data ready in {out}: {nfiles} files, {total / 2**20:.1f} MB total")
    print("    Copy its contents to ux0:data/sonicriders/ on your PS Vita.")


def parse_opts(a):
    res = a[a.index("--res") + 1] if "--res" in a else "640x480"
    crf = int(a[a.index("--crf") + 1]) if "--crf" in a else 21
    maxrate = a[a.index("--maxrate") + 1] if "--maxrate" in a else "1600k"
    level = int(a[a.index("--level") + 1]) if "--level" in a else 9
    only = a[a.index("--only") + 1].split(",") if "--only" in a else None
    ps2_iso = a[a.index("--ps2-iso") + 1] if "--ps2-iso" in a else None
    voice_fix = "--no-voice-fix" not in a
    force = "--force" in a
    remove_sfd = "--remove-sfd" in a
    return res, crf, maxrate, level, only, ps2_iso, voice_fix, force, remove_sfd


def resolve_default_game_dir():
    cwd = os.getcwd()
    if os.path.isfile(os.path.join(cwd, "SonicRiders.exe")):
        return cwd
    script_dir = os.path.dirname(os.path.abspath(__file__))
    if os.path.isfile(os.path.join(script_dir, "SonicRiders.exe")):
        return script_dir
    return cwd


def main():
    a = sys.argv[1:]
    res, crf, maxrate, level, only, ps2_iso, voice_fix, force, remove_sfd = parse_opts(a)

    pos = []
    i = 0
    while i < len(a):
        if a[i] in ("--res", "--crf", "--maxrate", "--level", "--only", "--ps2-iso"):
            i += 2
        elif a[i] in ("--force", "--remove-sfd", "--no-voice-fix"):
            i += 1
        else:
            pos.append(a[i])
            i += 1

    if not pos:
        game = resolve_default_game_dir()
        out = os.path.join(game, "copy_to_vita")
        pack_copy_to_vita(game, out, res, crf, maxrate, level, only,
                          force=force, ps2_iso=ps2_iso, voice_fix=voice_fix)
        return

    cmd = pos[0].lower()
    if cmd == "pack":
        game = pos[1] if len(pos) >= 2 else resolve_default_game_dir()
        out = pos[2] if len(pos) >= 3 else os.path.join(game, "copy_to_vita")
        pack_copy_to_vita(game, out, res, crf, maxrate, level, only,
                          force=force, ps2_iso=ps2_iso, voice_fix=voice_fix)
    elif cmd == "movies" and len(pos) >= 3:
        movies(pos[1], pos[2], res, crf, maxrate, only, force=force, remove_sfd=remove_sfd)
    elif cmd == "stage" and len(pos) >= 3:
        stage(pos[1], pos[2], res, crf, maxrate, only,
              force=force, ps2_iso=ps2_iso, voice_fix=voice_fix)
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
