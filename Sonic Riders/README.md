<p align="center">
  <img src="icon0.png" width="128" alt="Sonic Riders">
</p>

# Sonic Riders for PS Vita

Unofficial PlayStation Vita port of **Sonic Riders** (PC 2006), powered by **VitaRender** (`SceGxm`) with native ARM/NEON optimizations, hardware H.264/AAC movie playback, a single compressed data container, an in-game overlay menu, and fixes for multiple bugs from the original 2006 PC release.

- **Title ID:** `SNRD00001`
- **Version:** `01.10`
- **Target Performance:** 60 FPS across menus, cutscenes, and races (hardware-tested on PS Vita FW 3.65)
- **Built-In In-Game Menu:** Press **`L + R + SELECT`** at any time

> **Legal Notice:** No commercial game files, PC executables, PS2 ISOs, or Sony proprietary modules (`libshacccg.suprx`) are distributed here. You must provide your own copy of **Sonic Riders** (PC 2006).

---

## Requirements

- PlayStation Vita or PS TV with HENkaku / Ensō (3.60 or 3.65) and **Enable unsafe homebrew** enabled.
- **`libshacccg.suprx`** in `ur0:data/` (extracted with [ShaRKBR33D](https://github.com/Rinnegatamante/ShaRKBR33D) or ShaRKF00D).
- **Extended memory (`ATTRIBUTE2=12`)** is built into the VPK. `kubridge` is **not** required.
- Your own **Sonic Riders (PC 2006)** installation containing the executable below:

| File | Size | SHA-256 |
| :--- | :--- | :--- |
| `SonicRiders.exe` | 2,684,221 bytes | `a7cc657e6e3bca054415e52915ce452e0f36a79f03471dc54e9c4e42e264170e` |

- *(Optional)* Your own **Sonic Riders (PS2)** `.iso` to restore the two empty English robot voice banks (`E-10000G` / `E-10000R`) missing from the PC release.

---

## How to Prepare & Install the Game Data

### Step 1 — Install the VPK
Transfer [`sonicriders.vpk`](sonicriders.vpk) to your PS Vita and install it with **VitaShell**.

### Step 2 — Prepare the PC Game Data (Recommended)
The original PC `Data/` directory has 1,729 loose files (~3.07 GB with raw MPEG-1 `.SFD` videos). Use [`tools/prepare_data.py`](tools/prepare_data.py) on your PC to pack everything into a compact, fast-loading `copy_to_vita/` folder (~18 files, ~1.34 GB total):

- Hardware-decoded H.264/AAC `Data/*.mp4` videos (~184 MB)
- Single indexed LZ4-HC archive `Data/sr_data.vlz4` (~1.16 GB) for fast loading
- Automatic repair of the 10 shifted PC English character voice banks at native 44.1 kHz PCM
- Optional hybrid restoration of the missing English `E-10000G` / `E-10000R` voices when `--ps2-iso` is supplied

**PC Prerequisites:** Python 3, `ffmpeg` on `PATH`, and `pip install lz4`.

```powershell
# Standard (PC copy only — repairs the 10 shifted PC English voice banks)
python prepare_data.py pack "path/to/Sonic Riders" "path/to/copy_to_vita"

# Hybrid mode (PC copy + optional PS2 ISO — also restores English E-10000G / E-10000R voices)
python prepare_data.py pack "path/to/Sonic Riders" "path/to/copy_to_vita" --ps2-iso "path/to/Sonic Riders.iso"

# Optional: stretch fullscreen cutscenes to native 960x544 widescreen
python prepare_data.py pack "path/to/Sonic Riders" "path/to/copy_to_vita" --res 960x544
```

*(If you run `python prepare_data.py` with no directory arguments inside your Sonic Riders PC folder, it automatically packs the current directory into `./copy_to_vita`.)*

### Step 3 — Copy Files to PS Vita
Copy the contents of `copy_to_vita/` into `ux0:data/sonicriders/` on your PS Vita:

```text
ux0:data/sonicriders/
├── SonicRiders.exe      (2,684,221 bytes)
├── Data/
│   ├── sr_data.vlz4     (single LZ4-HC container, or original loose Data/ files)
│   └── *.mp4            (hardware-decoded movies; falls back to .SFD if omitted)
└── Save/
    └── Config.ini       (optional; created automatically if missing)
```

> Loose original PC `Data/` files are still supported if `Data/sr_data.vlz4` is not present, though loading will be slower and take more storage.

---

## Controls & Shortcuts

Native analog steering and controller layout work automatically without editing PC config files:

| PS Vita Button | Menus | Gameplay |
| :--- | :--- | :--- |
| **Left Stick** | Navigate | Analog steering & air tricks |
| **D-Pad** | Navigate | Digital steering (when stick is centered) |
| **Cross (`×`)** | Confirm / Accept | Jump / Charge Jump / QTE mash |
| **Square (`□`) / Circle (`○`)** | Cancel / Back | Boost / Air Boost / Attack |
| **Triangle (`△`)** | — | Rear-view camera |
| **`L` Trigger** | — | Air Drift Left (`L + R` = Air Brake) |
| **`R` Trigger** | — | Air Drift Right (`L + R` = Air Brake) |
| **`START`** | Start / Skip cutscene / Ready | Pause |
| **`SELECT`** | Cancel / Back | Rear-view camera |
| **`L + R + SELECT`** | **Open / Close VitaRender Menu** | **Open / Close VitaRender Menu** |
| **Tap Performance HUD** *(front touch)* | Save JPG Screenshot | Save JPG Screenshot |

---

## In-Game Menu (`L + R + SELECT`)

Press **`L + R + SELECT`** at any time to open the built-in **VitaRender** overlay menu (`D-Pad` to navigate, `L`/`R` to switch tabs, `×` or `←`/`→` to toggle/adjust, `○` or `L + R + SELECT` to close). Game inputs are automatically blocked while the menu is open.

### 1. Cheats
- **Unlock All Characters** (`OFF` / `ON`)
- **Unlock All Tracks** (`OFF` / `ON`)
- **Unlock All Gears** (`OFF` / `ON`)
- **Unlock All Missions** (`OFF` / `ON`)
- **Infinite Air (P1)** (`OFF` / `ON`)
- **Max Rings / Lv.3 (P1)** (`OFF` / `ON`)
- **Hide In-Game HUD** (`OFF` / `ON`) — hides the racing HUD during gameplay.

### 2. Performance
- **Performance HUD:** `Off`, `Compact`, `Compact Plus` (adds per-core CPU & battery/wattage), `Full Telemetry`, `FPS Only`
- **HUD Corner:** Top-Left, Top-Right, Bottom-Left, Bottom-Right
- **Frametime Graph**, **CPU Telemetry**, **GPU & Temperature**, **VRAM & RAM Usage**
- **Tap HUD for Screenshot (JPG)** & **Take Screenshot Now (JPG)** — captures screenshots asynchronously with zero stutter to `ux0:data/vitarender/screenshot/SNRD00001/`
- **UI Theme Color:** `Game Default` (Sonic Riders Blue) or 7 built-in themes
- **Reset Min / Max FPS**

### 3. Game Options
All changes are saved automatically (options marked *Restart Required* will prompt to restart):

- **Display & Engine:** Target FPS / V-Sync (`60`, `Uncapped`, `30`), Hardware Anti-Aliasing (`MSAA 1x / 2x / 4x`), Texture Filter (`App Default`, `Force Linear`, `Force Nearest`)
- **System & Boot:** CPU / GPU Clocks (`App Default`, `Balanced`, `Max`), Boot Splash, Boot Splash Sound
- **Graphics:**
  - **Render Resolution:** `576x326 (60%)`, `720x408 (75%)`, `960x544 (100% Native, default)`, `640x480 (4:3)`
  - **Frameskip:** `Off`, `Auto` *(default — preserves 60 Hz real-time speed)*, `Fixed 30`
  - **Rival LOD Culling** (`ON` / `OFF`)
  - **Dynamic CPU Scaler** (`ON` / `OFF`)
  - **Bloom / Motion Blur** (`OFF` / `ON`)
- **Audio:** **BGM Volume (%)** (`0`–`100`, default `70%`), **SFX Volume (%)** (`0`–`100`, default `100%`)
- **Language:**
  - **Text Language:** `Auto (Vita)`, `Japanese`, `English`, `French`, `German`, `Spanish`, `Italian`
  - **Voice Language:** `Auto (Vita)`, `Japanese`, `English`

### 4. Tools
- **Save Logs (`OFF` / `ON`):** When enabled, immediately writes a snapshot (system stats, last 30s of FPS history, and recent status codes) to `ux0:data/vitarender/logs/SNRD00001_logs.txt` and continues logging live in the background (crash-safe, zero gameplay stutter) until turned off.
- **Take Screenshot Now (JPG):** Captures a JPEG screenshot to `ux0:data/vitarender/screenshot/SNRD00001/`.

---

## PC Version Bugs Fixed in This Port

- **Character attack shouts restored:** Fixed disabled attack cues across the entire playable roster.
- **Muted Xbox IMA ADPCM character voice banks fixed:** Decodes `10JET.DAT`, `10SS.DAT`, `10AIAI.DAT`, and `10ULALA.DAT` cleanly to 16-bit PCM so Jet, Super Sonic, AiAi, and Ulala speak properly in English.
- **Shifted & missing English in-game voice lines repaired:** `prepare_data.py` repairs the 10 shifted PC English character banks at native 44.1 kHz PCM and optionally restores the empty English `E-10000G` / `E-10000R` banks from a user-supplied PS2 ISO (falling back cleanly to Japanese robot voices if no PS2 ISO is given).
- **Dynamic music volume ducking restored:** Restores BGM attenuation on the pause menu, during **SEGA CARNIVAL** / **SEGA ILLUSION** area jingles, and when skipping credits.
- **Automatic PS Vita language detection & persistence:** Detects system language by default and saves language changes properly.
- **Cutscene monitor framing & object draw distance:** Fixed in-engine cutscene monitor framing in 16:9 and extended gameplay draw distance for rings, speed panels, and item capsules.
- **Visual fidelity upgrades:** Hardware DXT1/DXT3/DXT5 textures, D3D9 linear fog, environment reflections, character rim/specular sheen, character shadows in gameplay and cutscenes, turbo boost auras, and Speed rail-grind sparks.

---

## Credits

- **Port by Papileno**
- **[VitaRender](https://github.com/vitarender/Vitarender-public)** — independent PlayStation Vita (`SceGxm`) graphics runtime, OpenGL ES 2.0 layer & in-game telemetry overlay
- **pcrecomp** by sp00nznet — x86-32 static recompiler runtime & Win32 HLE
- **VitaSDK** / `vitasdk-softfp`
- *Sonic Riders* is © SEGA / Sonic Team. This is an unofficial fan port and is not affiliated with SEGA.
