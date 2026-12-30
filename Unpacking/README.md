<p align="center">
  <img src="icon0.png" width="128" alt="Unpacking">
</p>

# Unpacking for PS Vita

Unofficial PlayStation Vita port of **Unpacking** (PC), built on the open-source Unity-compatible runtime [xob0t/radical](https://github.com/xob0t/radical) + [dn2cpp](https://github.com/takuma-komatsu/dn2cpp) with the **[VitaRender](https://github.com/vitarender/Vitarender-public)** (`VitaRenderGxmOverlay`) overlay — an independent PlayStation Vita (`SceGxm`) graphics runtime & OpenGL ES 2.0 layer.

- **Title ID:** `UNPK00001`
- **Version:** `01.00`
- **In-Game Menu:** Press **`L + R + SELECT`** at any time

> No commercial game files or Sony modules (`libshacccg.suprx`) are included. Supply your own legally owned PC copy of **Unpacking** (Steam Build `20252641`, Unity `2019.4.41f1` Mono build).

## Requirements

- PlayStation Vita or PS TV with HENkaku / Ensō (3.60 / 3.65) and **Enable unsafe homebrew** enabled (or **Vita3K**).
- **`libshacccg.suprx`** in `ur0:data/` (extracted with [ShaRKBR33D](https://github.com/Rinnegatamante/ShaRKBR33D) or ShaRKF00D).
- Extended memory (`ATTRIBUTE2=12`) is built into the VPK (`kubridge` is **not** required).
- ~420 MiB free on `ux0:` for LZ4-compressed game data and converted Wwise Ogg audio.

## Install & Data Layout

1. Install [`unpacking.vpk`](unpacking.vpk) via VitaShell.
2. Prepare your PC game files with [`tools/prepare_data.py`](tools/prepare_data.py) (requires Python 3, `pip install UnityPy numpy lz4`, and [ww2ogg](https://github.com/hcs64/ww2ogg/releases) extracted on `PATH` or next to the script):

```powershell
python prepare_data.py "path/to/Unpacking" "path/to/copy_to_vita"
```

*(If run with no arguments inside your Unpacking PC folder, it automatically packs into `./copy_to_vita`.)*

This packs all streamed textures into an LZ4-compressed `radical-textures/` container (omitting ~542 MiB of raw `.resS` files), generates the `2019.4.41f1.bin` type-tree schema, and converts the Wwise soundbanks to Ogg Vorbis (~397 MiB total).

3. Copy the contents of `copy_to_vita/` into `ux0:data/unpacking/` on your PS Vita:

```text
ux0:data/unpacking/
├── Data/
│   ├── globalgamemanagers, level0..level12, sharedassets*.assets
│   ├── radical-textures/{manifest.bin, textures.bin}
│   ├── radical-textures.required
│   └── wwise/{wwise_graph.bin, audio.oggpack}
├── typetrees/
│   └── 2019.4.41f1.bin
└── saves/                   (created automatically at run time)
```

## Controls

| PS Vita | Action |
| :--- | :--- |
| Front Touchscreen | Tap / drag directly to open boxes and move items |
| Left Stick | Move cursor / navigate menus |
| D-Pad | Navigate menus; Up / Down zooms in / out in gameplay |
| Right Stick | Pan room camera |
| `×` / `○` | Pick up, place, confirm / cancel, rotate item |
| `□` / `△` | Rotate / secondary interaction |
| `L` / `R` | Switch rooms / album pages |
| `START` | Pause menu |
| `SELECT` | Photo Mode |
| Diary Name | Opens the native PS Vita keyboard (`SceImeDialog`) |
| **`L + R + SELECT`** | Open **VitaRender Menu** |

*(Rear touchpad `L2 / R2` is disabled by default and can be enabled in **VitaRender → Game Options**.)*

## In-Game Menu (`L + R + SELECT`)

- **Cheats:** Complete Level (Normal Star), Complete Level (Dark Star), Unlock All Stickers, Place Items Anywhere.
- **Performance:** Live FPS/frametime HUD, CPU/GPU/VRAM telemetry, tap-HUD async JPG screenshots.
- **Game Options:** V-Sync, CPU/GPU clocks, boot splash, Rear Touch `L2 / R2` toggle.
- **Tools:** Export diagnostic logs (`ux0:data/vitarender/logs/UNPK00001_logs.txt`) and capture screenshots.

## Credits & Licences

- **Port by Papileno**
- **[VitaRender](https://github.com/vitarender/Vitarender-public)** (The Unlicense) — independent PlayStation Vita (`SceGxm`) graphics runtime & OpenGL ES 2.0 layer (`VitaRenderGxmOverlay`)
- **[xob0t/radical](https://github.com/xob0t/radical)** — open-source Unity-compatible runtime & PS Vita host
- **[takuma-komatsu/dn2cpp](https://github.com/takuma-komatsu/dn2cpp)** — .NET IL to C++ AOT transpiler
- **[ww2ogg](https://github.com/hcs64/ww2ogg)** (hcs64, BSD) and **Xiph.Org libogg / libvorbis** (BSD-3-Clause)
- *Unpacking* is © Witch Beam / Humble Games. Unofficial fan port.
