<p align="center">
  <img src="icon0.png" width="128" alt="Marvel vs. Capcom 2">
</p>

# Marvel vs. Capcom 2 for PS Vita

Unofficial PlayStation Vita port of **Marvel vs. Capcom 2: New Age of Heroes** (Capcom, iOS 1.00.00), powered by **VitaRender** (`SceGxm`) with native `half4` Cg shaders (`vren_ffp`), native auto-batching, 544p rendering, true 16:9 widescreen stages, custom button mapping, UDP online versus lobby, and a built-in in-game overlay menu.

- **Title ID:** `MVSC00001`
- **Version:** `01.40`
- **Target Performance:** 60 FPS (hardware-tested on PS Vita, FW 3.65)
- **Built-In In-Game Menu:** Press **`L + R + SELECT`** at any time
- **Source Code:** [Marvel-Vs-Capcom-2-PSVita](https://github.com/vitarender/Marvel-Vs-Capcom-2-PSVita)

> **Legal Notice:** No commercial game files, `.ipa` archives, decrypted executables, or Sony proprietary modules (`libshacccg.suprx`) are distributed here. You must supply your own decrypted copy of **Marvel vs. Capcom 2** (iOS 1.00.00).

---

## Requirements

- PlayStation Vita or PS TV running HENkaku / Ensō (3.60 or 3.65) with **Enable unsafe homebrew** enabled.
- **`kubridge.skprx`** (v0.3.1 or later) installed under `*KERNEL` in `ur0:tai/config.txt`.
- **`libshacccg.suprx`** in `ur0:data/` or `ur0:data/external/` (extracted with [ShaRKBR33D](https://github.com/Rinnegatamante/ShaRKBR33D) or ShaRKF00D).
- Your own decrypted **Marvel vs. Capcom 2 `.ipa` (iOS 1.00.00)** (~300 MB free on `ux0:` for first-time unpacking):

| File inside `.ipa` | Size | SHA-256 |
| :--- | :--- | :--- |
| `Payload/MarvelCap2Us.app/MarvelCap2Us` | 3,021,776 bytes | `2a2c6512c1279cb9b0edcabce99d1b356cc647b29ccbf58865ad75a3424d5ec5` |

---

## Installation

1. Ensure **unsafe homebrew** is enabled, `kubridge.skprx` (≥ v0.3.1) and `libshacccg.suprx` are installed, and reboot.
2. Transfer [`mvc2.vpk`](mvc2.vpk) to your PS Vita and install it with **VitaShell**.
3. Copy your decrypted `.ipa` to `ux0:data/mvc2/` (any filename ending in `.ipa`).
4. Launch **Marvel vs. Capcom 2**. On first launch it unpacks into `ux0:data/mvc2/MarvelCap2Us.app` and restarts automatically. You may delete the `.ipa` afterward.

```text
ux0:data/mvc2/
├── MarvelCap2Us.app/   (unpacked automatically from your .ipa)
├── home/               (save data)
├── conf.ini            (saved options, managed via Setup Menu & L + R + SELECT)
├── border.png          (optional custom 4:3 side border image)
└── log.txt             (runtime log)
```

---

## Controls & Shortcuts

The front touchscreen remains active alongside physical PS Vita controls. Hold **`SELECT`** while launching the game to open the Setup Menu and choose between **Classic (TYPE A)**, **iOS (TYPE B)**, or **Custom** button mapping.

| Context | PS Vita Button | Action |
| :--- | :--- | :--- |
| **In-Game (Classic)** | **D-Pad / Left Stick** | Move / Special inputs |
| | **Square (`□`) / Triangle (`△`)** | Light Punch (`LP`) / Heavy Punch (`HP`) |
| | **Cross (`×`) / Circle (`○`)** | Light Kick (`LK`) / Heavy Kick (`HK`) |
| | **`L` / `R`** | Assist 1 (`A1`) / Assist 2 (`A2`) |
| | **`L + R`** | Variable Combination (Team Hyper Combo) |
| | **Right Stick Up / Down** | Double Punch (`LP+HP`) / Double Kick (`LK+HK`) |
| | **`START`** | Pause |
| **Menus** | **D-Pad / Left Stick** | Navigate cursor / Scroll Command List, Shop, Rankings |
| | **Cross (`×`) / `START`** | Confirm / Start |
| | **Circle (`○`)** | Back |
| **VitaRender Menu** | **`L + R + SELECT`** | **Open / Close VitaRender Overlay Menu** |
| **Tap Performance HUD** *(front touch)* | — | Save JPG Screenshot |

---

## In-Game Menu (`L + R + SELECT`)

Press **`L + R + SELECT`** at any time to open the built-in **VitaRender** overlay (`D-Pad` to navigate, `L`/`R` to switch tabs, `×` or `←`/`→` to toggle/adjust, `○` or `L + R + SELECT` to close):

### 1. Cheats *(automatically disabled in Online Versus)*
- **Player 1:** **Infinite Health**, **Max Hyper Gauge**, **Instant Assist Ready**, **Refill Team Health**.
- **Opponent (P2 / CPU):** **1-Hit KO**, **Empty Hyper Gauge**, **KO Opponent Team**.
- **Match & Extras:** **Infinite Match Time**, **Max Secret Factor Points**.

### 2. Performance
- **Performance HUD** (`Off`, `Compact`, `Compact Plus`, `Full Telemetry`, `FPS Only`), **HUD Corner**, **Frametime Graph**, CPU/GPU/VRAM/RAM telemetry, one-tap JPG screenshots (`ux0:data/vitarender/screenshot/MVSC00001/`).

### 3. Game Options
- **Display & Engine:** V-Sync, Texture Filter, CPU/GPU Clocks, Boot Splash.
- **Marvel vs. Capcom 2:** **544p High-Res**, **Sharp Filter**, **4:3 Borders**.

### 4. Tools
- **Save Logs (`OFF` / `ON`):** Writes diagnostic snapshots to `ux0:data/vitarender/logs/MVSC00001_logs.txt`.
- **Take Screenshot Now (JPG):** Captures a JPEG screenshot to `ux0:data/vitarender/screenshot/MVSC00001/`.

---

## Online Versus

**VS MODE** opens an online lobby with **Peer-to-Peer** (UDP hole punching) and **Server Relay** rooms, adaptive input delay, and live ping display. Both consoles must use `60fps=1` and `gamespeed=ios`. To host your own lobby server, run [`tools/lobby_server.py`](tools/lobby_server.py) on any Python 3.7+ host (UDP port `25668`) and set `custom_server=host:25668` in `ux0:data/mvc2/conf.ini`.

---

## Credits

- **Port by Papileno**
- **[VitaRender](https://github.com/vitarender/Vitarender-public)** — independent PlayStation Vita (`SceGxm`) graphics runtime, OpenGL ES 2.0 layer & in-game overlay
- **bythos14** — `kubridge`
- **VitaSDK** (`vitasdk-softfp`)
- *Marvel vs. Capcom 2* is © Capcom and © Marvel. This is an unofficial fan port not affiliated with Capcom or Marvel.
