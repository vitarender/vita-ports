<p align="center">
  <img src="icon0.png" width="128" alt="DJMAX Ray">
</p>

# DJMAX Ray for PS Vita

Unofficial PlayStation Vita port of **DJMAX Ray** (iOS 1.0.11), powered by [VitaRender](https://github.com/vitarender/Vitarender-public) (an independent PlayStation Vita `SceGxm` graphics runtime & OpenGL ES 2.0 layer, built directly over VitaSDK system stubs `SceGxm` and `SceShaccCg`, with live MSAA, `.gxp` shader cache, and in-game telemetry overlay, released into the public domain under [The Unlicense](https://github.com/vitarender/Vitarender-public/blob/main/LICENSE)) and `VitaRenderMedia` (Core 3 low-latency audio mixer & LZ4 decompression).

- **Title ID:** `DJMR00001`
- **Version:** `01.10`
- **Target Performance:** 60 FPS across menus and gameplay (hardware-tested on PS Vita FW 3.65)
- **Built-In In-Game Menu:** Press **`L + R + SELECT`** at any time
- **Source Code:** [DJMAX-Ray-PSVita](https://github.com/vitarender/DJMAX-Ray-PSVita)

> **Legal Notice:** No commercial game data, `.ipa` files, decrypted binaries, or Sony modules (`libshacccg.suprx`) are distributed here. You must supply your own copy of **DJMAX Ray (iOS 1.0.11)**.

---

## Requirements

- PlayStation Vita or PS TV with HENkaku / Ensō (3.60 or 3.65) and **Enable Unsafe Homebrew** enabled.
- **`kubridge.skprx`** v0.3.1 or later ([releases](https://github.com/bythos14/kubridge/releases)) under `*KERNEL` in `ur0:tai/config.txt` (reboot after installing).
- **`libshacccg.suprx`** in `ur0:data/` (extracted on-console with [ShaRKBR33D](https://github.com/Rinnegatamante/ShaRKBR33D) or ShaRKF00D).
- Your own decrypted `.ipa` (or `Payload/iMP.app` folder) of **DJMAX Ray (iOS 1.0.11)**.

---

## Installation

### Step 1 — Install the VPK
Transfer [`djmaxray.vpk`](djmaxray.vpk) to your PS Vita and install it with **VitaShell**.

### Step 2 — Prepare the Game Data (Recommended)
Use [`tools/prepare_data.py`](tools/prepare_data.py) on your PC to pack all ~39,400 game files into a single compressed `djmax_data.vlz4` container (~595 MiB instead of >5 GiB of exFAT cluster slack, with faster song loading and no on-Vita unpacking):

```bash
pip install lz4 pillow
# Requires ffmpeg on PATH (or pass --audio-kbps 0 for lossless packing)
python prepare_data.py /path/to/DJMAXRay.ipa
```

Useful options: `--audio-kbps 80` (default; `0` = lossless), `--fast` (~15 s, keeps keysounds untouched), `--no-jpg` (keep opaque PNGs as PNG).

### Step 3 — Copy Files to PS Vita
Copy `copy_to_vita/djmax_data.vlz4` to `ux0:data/djmaxray/djmax_data.vlz4`:

```text
ux0:data/djmaxray/
├── djmax_data.vlz4     (single compressed archive — recommended)
└── home/               (saves & preferences, created automatically)
```

> **Alternative:** You can also place your `.ipa` in `ux0:data/djmaxray/` (unpacked on first launch and deleted afterward) or copy `Payload/iMP.app` directly to `ux0:data/djmaxray/iMP.app`.

### Optional Flags

Create an empty file in `ux0:data/djmaxray/` to disable default offline conveniences:

| File | Effect |
| :--- | :--- |
| `ux0:data/djmaxray/no-unlock-all` | Disables offline unlock of all 26 music packs and items (saves keep real state). |
| `ux0:data/djmaxray/no-auto-offline` | Disables automatic OFF Line mode selection. |

---

## Controls & In-Game Menu

- **Front Touch Screen:** Full multi-touch gameplay and menus (16:9 widescreen).
- **`L + R + SELECT`:** Open / close the built-in **VitaRender** overlay menu:
  - **Cheats:** *Music* → **Unlock all Hidden Song** (unlocks all mission-gated 5th hidden songs live without altering real saves).
  - **Performance:** FPS / frametime / CPU / GPU / VRAM / RAM HUD, theme color, and screenshot capture.
  - **Game Options:** Target FPS / V-Sync, live hardware MSAA (`1x / 2x / 4x`), texture filter, CPU/GPU clocks, and boot splash toggle.
  - **Tools:** Take JPG screenshot and export live diagnostic logs.

---

## Credits

- **Port by Papileno**
- **[VitaRender](https://github.com/vitarender/Vitarender-public)** & `VitaRenderMedia` — released into the public domain under [The Unlicense](https://github.com/vitarender/Vitarender-public/blob/main/LICENSE)
- **`stb_image.h`** (Sean Barrett), **`dr_mp3.h`** (David Reid), **`kubridge`**, **VitaSDK (`vitasdk-softfp`)**
- *DJMAX Ray* is © NEOWIZ / Pentavision. Unofficial fan port, not affiliated with NEOWIZ.
