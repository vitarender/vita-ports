<p align="center">
  <img src="icon0.png" width="128" alt="The King of Fighters 2002 Unlimited Match">
</p>

# The King of Fighters 2002 Unlimited Match for PS Vita

Unofficial PlayStation Vita port of **The King of Fighters 2002 Unlimited Match** (PC / Steam), powered by **[VitaRender](https://github.com/vitarender/Vitarender-public)** (an independent PlayStation Vita `SceGxm` graphics runtime & OpenGL ES 2.0 layer) and `pcrecomp` (`win32hle`).

- **Title ID:** `KOF020001`
- **Version:** `01.00`
- **Performance:** Locked 60 FPS (hardware-tested on PS Vita FW 3.65)
- **In-Game Menu:** Press **`L + R + SELECT`** at any time

> No commercial game files, PC executables, or Sony modules (`libshacccg.suprx`) are included. Supply your own PC copy of **The King of Fighters 2002 Unlimited Match** (Steam Build `8463197`).

## Requirements

- PlayStation Vita or PS TV with HENkaku / Ensō (3.60 / 3.65) and **Enable unsafe homebrew** enabled.
- **`libshacccg.suprx`** in `ur0:data/` (extracted with [ShaRKBR33D](https://github.com/Rinnegatamante/ShaRKBR33D) or ShaRKF00D).
- Extended memory (`ATTRIBUTE2=12`) is built into the VPK (`kubridge` is **not** required).
- PC copy (Steam Build `8463197`) containing `KingOfFighters2002UM.exe` (`8,286,208` bytes, SHA-256 `8dcc84ff6c6894b8ee07091da17ca58a2a1ed3e96143352499f19bde7adca064`) and `Data/`.

## Install & Data Layout

1. Install [`kof02um.vpk`](kof02um.vpk) via VitaShell.
2. Pack your PC game folder with [`tools/prepare_data.py`](tools/prepare_data.py) (requires Python 3 and `pip install lz4`; pass `--loose` for uncompressed `Data/`):

```powershell
python prepare_data.py "<path_to_KOF2002UM_PC_folder>" "<copy_to_vita>"
```

This compresses `Data/` into a single seekable LZ4-HC archive (`kof02um_data.vlz4`, ~1.0 GiB → ~523 MiB), skips unused `.wmv` videos, and trims redundant 4K font mip pages.

3. Copy the contents of `copy_to_vita/` into `ux0:data/kof02um/`:

```text
ux0:data/kof02um/
├── KingOfFighters2002UM.exe
├── kof02um_data.vlz4
├── conf.ini          (created automatically)
└── saves/            (created automatically)
```

## Controls

| PS Vita | Action |
| :--- | :--- |
| D-Pad / Left Stick | Movement / Menu navigation |
| `□` | Light Punch (`LP`) |
| `×` | Light Kick (`LK`) / Confirm in menus |
| `△` | Strong Punch (`SP`) |
| `○` | Strong Kick (`SK`) / Back in menus |
| `L` | Macro (`LK + SP`) |
| `R` | Macro (`LP + LK`) |
| Rear Touch Upper-Left / Upper-Right *(optional)* | `L2` (`Provoke`) / `R2` (`SP + SK`, off by default) |
| `START` | Start / Pause |
| `SELECT` | Back / Return |
| **`L + R + SELECT`** | Open **VitaRender Menu** |

## In-Game Menu (`L + R + SELECT`)

- **Cheats:** P1 Infinite Health, P1 Max Power Gauge, P2 1-Hit KO, Infinite Round Timer, Unlock All Characters.
- **Game Options:** Rear Touch `L2/R2` (upper rear corners only, off by default), SE Volume, BGM Volume.
- **Performance & Tools:** Live FPS/CPU/GPU/VRAM HUD, MSAA, texture filtering, async JPG screenshots, and diagnostic logs (`ux0:data/vitarender/logs/KOF020001_logs.txt`).

## Credits & Licences

- **Port by Papileno**
- **[VitaRender](https://github.com/vitarender/Vitarender-public)** ([The Unlicense](https://github.com/vitarender/Vitarender-public/blob/main/LICENSE)) — independent PlayStation Vita (`SceGxm`) graphics runtime & OpenGL ES 2.0 layer
- **[pcrecomp](https://github.com/sp00nznet/pcrecomp)** (MIT) — x86-32 static recompiler & `win32hle`
- `stb_image` / `stb_vorbis` (Public Domain / MIT)
- **VitaSDK** / `vitasdk-softfp`
- *The King of Fighters 2002 Unlimited Match* is © SNK Corporation. Unofficial fan port.
