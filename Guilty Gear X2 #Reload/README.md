<p align="center">
  <img src="icon0.png" width="128" alt="Guilty Gear X2 #Reload">
</p>

# Guilty Gear X2 #Reload for PS Vita

Unofficial PlayStation Vita port of **Guilty Gear X2 #Reload** (PC), powered by **[VitaRender](https://github.com/vitarender/Vitarender-public)** (an independent PlayStation Vita `SceGxm` graphics runtime & OpenGL ES 2.0 layer) and `pcrecomp` (`win32hle`).

- **Title ID:** `GGX200001`
- **Version:** `01.00`
- **Performance:** Locked 60 FPS (hardware-tested on PS Vita FW 3.65)
- **In-Game Menu:** Press **`L + R + SELECT`** at any time

> No commercial game files, PC executables, or Sony modules (`libshacccg.suprx`) are included. Supply your own PC copy of **Guilty Gear X2 #Reload** (Steam Build `373753`).

## Requirements

- PlayStation Vita or PS TV with HENkaku / Ensō (3.60 / 3.65) and **Enable unsafe homebrew** enabled.
- **`libshacccg.suprx`** in `ur0:data/` (extracted with [ShaRKBR33D](https://github.com/Rinnegatamante/ShaRKBR33D) or ShaRKF00D).
- Extended memory (`ATTRIBUTE2=12`) is built into the VPK (`kubridge` is **not** required).
- PC copy (Steam Build `373753`) of **Guilty Gear X2 #Reload** containing `ggx2.exe` (`1,818,624` bytes, SHA-256 `af688cac37b25830b504d866d30fc74ca2038915b25b0cf9ee1431ae2c7a61e5`).

## Install & Data Layout

1. Install [`ggx2.vpk`](ggx2.vpk) via VitaShell.
2. Pack your PC game folder with [`tools/prepare_data.py`](tools/prepare_data.py) (requires Python 3, `ffmpeg`, and `pip install lz4`):

```powershell
python prepare_data.py pack "path/to/Guilty Gear X2 #Reload" "path/to/copy_to_vita"
```

This compresses `cddata00..06.bin` and `music/44k/*.ogg` into a single LZ4-HC container (`ggx2_data.vlz4`), transcodes `movie/*.mpg` to hardware-decodable H.264/AAC `.mp4`, removes the duplicate `music/22k/` set, and skips `Soundtrack/` (~881 MB → ~456 MB, or ~420 MB with `--music 22k`).

3. Copy the contents of `copy_to_vita/` into `ux0:data/ggx2/`:

```text
ux0:data/ggx2/
├── ggx2.exe
├── ggx2_data.vlz4
└── movie/
    ├── al.mp4
    ├── ex05.mp4
    ├── opus05.mp4
    └── zl.mp4
```

## Controls

| PS Vita | Action (Default Vita Arcade Layout) |
| :--- | :--- |
| D-Pad / Left Stick | Movement / Navigate |
| `□` | Punch (P) |
| `×` | Kick (K) |
| `△` | Slash (S) |
| `○` | Heavy Slash (HS) |
| `R` | Dust (D) (`R1`) |
| `L` / Rear Touch Right | Respect / Taunt (`R2`) |
| Right Stick Left / Up | Memory / Training Rec-Play (`L1`) |
| Rear Touch Left / Right Stick Right-Down | Extra Key Config Macro / EX Select (`L2`) |
| `START` | Start / Pause |
| `SELECT` | Select / Training Reset |
| **`L + R + SELECT`** | Open **VitaRender Menu** |

## In-Game Menu (`L + R + SELECT`)

- **Cheats:** Infinite Health, Infinite Tension (100%), Infinite Burst (MAX), Gold Mode (Boss Power), One-Hit KO (P2 1 HP), Drain P2 Tension, Disable P2 Burst, Freeze Round Timer, Unlock Everything Now, Keep All Unlocked (Kliff, Justice, hidden modes, EX/Gold characters, Missions, Story endings, Gallery).
- **Performance:** Live FPS/frametime HUD, CPU/GPU/VRAM telemetry, async JPG screenshots.
- **Game Options:** Aspect Ratio (4:3 / 16:9), Scaling Filter, VSync, SFX/BGM Volume, Button Layout, Rear Touch (`L2 / R2`).
- **Tools:** Save diagnostic logs (`ux0:data/vitarender/logs/GGX200001_logs.txt`) and capture screenshots.

## Credits & Licences

- **Port by Papileno**
- **[VitaRender](https://github.com/vitarender/Vitarender-public)** (The Unlicense) — independent PlayStation Vita (`SceGxm`) graphics runtime & OpenGL ES 2.0 layer
- **[pcrecomp](https://github.com/sp00nznet/pcrecomp)** (MIT) — x86-32 static recompiler & `win32hle`
- `stb_vorbis` (Public Domain / MIT) — native ARM OGG Vorbis BGM decoding
- **VitaSDK** / `vitasdk-softfp`
- *Guilty Gear X2 #Reload* is © Arc System Works. Unofficial fan port.
