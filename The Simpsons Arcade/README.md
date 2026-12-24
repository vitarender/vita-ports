<p align="center">
  <img src="icon0.png" width="128" alt="The Simpsons Arcade">
</p>

# The Simpsons Arcade for PS Vita

Unofficial PlayStation Vita port of **The Simpsons Arcade** (EA Mobile, iOS 1.1.43), powered by **VitaRender** (`SceGxm`) with native `half4` Cg shaders, full PS Vita controls, 6-language PlayStation button prompts, sprite draw batching, pixel-exact scissor clipping, optional 16:9 widescreen, and a built-in in-game overlay menu.

- **Title ID:** `SMPA00001`
- **Version:** `01.20`
- **Target Performance:** Locked 60 FPS (hardware-tested on PS Vita PCH-1010, FW 3.65)
- **Built-In In-Game Menu:** Press **`L + R + SELECT`** at any time

> **Legal Notice:** No commercial game files, `.ipa` archives, decrypted executables, or Sony proprietary modules (`libshacccg.suprx`) are distributed here. You must supply your own decrypted copy of **The Simpsons Arcade** (iOS 1.1.43).

---

## Requirements

- PlayStation Vita or PS TV running HENkaku / Ensō (3.60 or 3.65) with **Enable unsafe homebrew** enabled.
- **`kubridge.skprx`** (v0.3.1 or later) installed under `*KERNEL` in `ur0:tai/config.txt`.
- **`libshacccg.suprx`** in `ur0:data/` or `ur0:data/external/` (extracted with [ShaRKBR33D](https://github.com/Rinnegatamante/ShaRKBR33D) or ShaRKF00D).
- Your own decrypted **The Simpsons Arcade `.ipa` (iOS 1.1.43)** (~130 MB free on `ux0:` for first-time unpacking):

| File inside `.ipa` | Size | SHA-256 |
| :--- | :--- | :--- |
| `Payload/simpsons3_iphone_en.app/simpsons3_iphone_en` | 1,917,632 bytes | `6d1624f17bd1338d011fa2904694365c59aa2fb756c4845767462ae1ee04851c` |

---

## Installation

1. Ensure **unsafe homebrew** is enabled, `kubridge.skprx` (≥ v0.3.1) and `libshacccg.suprx` are installed, and reboot.
2. Transfer [`simpsons.vpk`](simpsons.vpk) to your PS Vita and install it with **VitaShell**.
3. Copy your decrypted `.ipa` to `ux0:data/thesimpsonsarcade/` (any filename ending in `.ipa`).
4. Launch **The Simpsons Arcade**. On first launch it unpacks into `ux0:data/thesimpsonsarcade/simpsons3_iphone_en.app` and restarts automatically. You may delete the `.ipa` afterward.

```text
ux0:data/thesimpsonsarcade/
├── simpsons3_iphone_en.app/   (unpacked automatically from your .ipa)
├── home/                      (save data)
└── conf.ini                   (saved options, managed via L + R + SELECT)
```

---

## Controls & Shortcuts

The front touchscreen remains fully active alongside physical PS Vita controls:

| Context | PS Vita Button | Action |
| :--- | :--- | :--- |
| **In-Game** | **Left Stick / D-Pad** | Move / Steer Homer's rage |
| | **Square (`□`)** | Attack (hold & release for charge attack) |
| | **Cross (`×`)** | Jump |
| | **Circle (`○`) / Triangle (`△`) ×3** or shake Left Stick | Break free from grab |
| | **`START`** | Pause |
| **Cutscenes & Story** | **Cross (`×`)** | Advance / Continue |
| | **`START`** | Skip cutscene / story |
| **Minigames** | **Any face button** | Inflato Head pump |
| | **`L` / `R` / Left / Right / Face buttons** | Revive Homer slaps |
| | **Left Stick / D-Pad** | Donut Dreams tilt steering |
| **Menus** | **D-Pad / Left Stick** | Navigate cursor / Scroll help / Adjust sliders |
| | **Cross (`×`) / Circle (`○`)** | Confirm / Back (follows system enter button) |
| | **`L` / `R`** or **Left / Right** | Level Select page |
| **VitaRender Menu** | **`L + R + SELECT`** | **Open / Close VitaRender Menu** |
| **Tap Performance HUD** *(front touch)* | — | Save JPG Screenshot |

---

## In-Game Menu (`L + R + SELECT`)

Press **`L + R + SELECT`** at any time to open the built-in **VitaRender** overlay menu (`D-Pad` to navigate, `L`/`R` to switch tabs, `×` or `←`/`→` to toggle/adjust, `○` or `L + R + SELECT` to close).

### 1. Cheats
- **Infinite Health** (`OFF` / `ON`) — keeps Homer's health bar full.
- **Damage Multiplier** (`1x (Normal)`, `2x Damage`, `4x Damage`) — multiplies damage dealt to enemies, obstacles, and bosses.
- **Infinite Lives** (`OFF` / `ON`) — prevents lives from decreasing.
- **Unlock All Levels** (`OFF` / `ON`) — unlocks all 6 stages in Level Select without modifying your save file.

### 2. Performance
- **Performance HUD** (`Off`, `Compact`, `Compact Plus`, `Full Telemetry`, `FPS Only`), **HUD Corner**, **Frametime Graph**, CPU/GPU/VRAM/RAM telemetry, one-tap JPG screenshots (`ux0:data/vitarender/screenshot/SMPA00001/`), and UI accent color (Simpsons Gold by default).

### 3. Game Options
- **Display & Engine:** V-Sync / Target FPS, Texture Filter, CPU/GPU Clocks, Boot Splash.
- **The Simpsons Arcade** *(saved to `ux0:data/thesimpsonsarcade/conf.ini`; restart required)*:
  - **Widescreen (16:9 Levels)** (`widescreen=0|1`) — expands gameplay levels to 564×320 while keeping menus framed at 480×320.
  - **Hi-Res Framebuffer** (`hires=0|1`) — renders the offscreen framebuffer at display resolution.
  - **Show Touch Controls** (`showtouch=0|1`) — keeps the original on-screen virtual joystick and buttons visible.

### 4. Tools
- **Save Logs (`OFF` / `ON`):** Writes diagnostic snapshots to `ux0:data/vitarender/logs/SMPA00001_logs.txt`.
- **Take Screenshot Now (JPG):** Captures a JPEG screenshot to `ux0:data/vitarender/screenshot/SMPA00001/`.

---

## Credits

- **Port by Papileno**
- **[VitaRender](https://github.com/vitarender/Vitarender-public)** — independent PlayStation Vita (`SceGxm`) graphics runtime, OpenGL ES 2.0 layer & in-game telemetry overlay
- **bythos14** — `kubridge`
- **VitaSDK** (`vitasdk-softfp`)
- *The Simpsons Arcade* is © Electronic Arts / 20th Century Fox. This is an unofficial fan port not affiliated with EA or 20th Century Fox.
