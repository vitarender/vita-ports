# Vita Ports

Unofficial PlayStation Vita ports powered by **VitaRender**, ready to install. Each folder contains the release VPK, changelog, helper tools, and a README with requirements, setup steps, controls, and cheats.

No commercial game data is included. You must supply your own copy of each game.

> **Source Code Policy:** The source code for each port will be published **15 days after its official release**. If that time has already passed and the source code has not been published yet, please **open an issue** in this repository.

## Available Ports

| Cover | Game | Title ID | Version | Folder | Source |
| :---: | :--- | :---: | :---: | :---: | :---: |
| <img src="DJMAX%20Ray/icon0.png" width="64" alt="DJMAX Ray"> | **DJMAX Ray** *(iOS 1.0.11)* | `DJMR00001` | `01.10` | [Open Folder](DJMAX%20Ray/) | [Source Code](https://github.com/vitarender/DJMAX-Ray-PSVita) |
| <img src="Guilty%20Gear%20X2%20%23Reload/icon0.png" width="64" alt="Guilty Gear X2 #Reload"> | **Guilty Gear X2 #Reload** *(Steam Build `373753`)* | `GGX200001` | `01.00` | [Open Folder](Guilty%20Gear%20X2%20%23Reload/) | [Source Code](https://github.com/vitarender/Guilty-Gear-X2-Reload) |
| <img src="Marvel%20VS%20Capcom%202/icon0.png" width="64" alt="Marvel vs. Capcom 2"> | **Marvel vs. Capcom 2** *(iOS 1.00.00)* | `MVSC00001` | `01.40` | [Open Folder](Marvel%20VS%20Capcom%202/) | [Source Code](https://github.com/vitarender/Marvel-Vs-Capcom-2-PSVita) |
| <img src="Sonic%20Riders/icon0.png" width="64" alt="Sonic Riders"> | **Sonic Riders** *(PC 2006)* | `SNRD00001` | `01.10` | [Open Folder](Sonic%20Riders/) | [Source Code]() |
| <img src="The%20King%20of%20Fighters%202002%20UM/icon0.png" width="64" alt="The King of Fighters 2002 Unlimited Match"> | **The King of Fighters 2002 Unlimited Match** *(Steam Build `8463197`)* | `KOF020001` | `01.00` | [Open Folder](The%20King%20of%20Fighters%202002%20UM/) | [Source Code](https://github.com/vitarender/THE-KING-OF-FIGHTERS-2002-UNLIMITED-MATCH-PSVita) |
| <img src="The%20Simpsons%20Arcade/icon0.png" width="64" alt="The Simpsons Arcade"> | **The Simpsons Arcade** *(iOS 1.1.43)* | `SMPA00001` | `01.20` | [Open Folder](The%20Simpsons%20Arcade/) | [Source Code](https://github.com/vitarender/The-Simpsons-Arcade-PSVita) |
| <img src="Unpacking/icon0.png" width="64" alt="Unpacking"> | **Unpacking** *(Steam Build `20252641`)* | `UNPK00001` | `01.00` | [Open Folder](Unpacking/) | [Source Code](https://github.com/vitarender/Unpacking-PSVita) |

## Common Requirements

- A PlayStation Vita or PS TV running HENkaku / Ensō (3.60 / 3.65) with **Enable unsafe homebrew** enabled in HENkaku Settings.
- **`libshacccg.suprx`** installed in `ur0:data/` (extracted on-console with [ShaRKBR33D](https://github.com/Rinnegatamante/ShaRKBR33D) or ShaRKF00D).

Check each game's README for its exact requirements and game data instructions.

## Reporting an Issue

If you run into a bug or crash, open an issue and include:

1. The game name and VPK version.
2. What happened and where in the game it occurred.
3. The diagnostic log saved via the in-game menu (`L + R + SELECT` → **Tools** → **Save Logs**, written to `ux0:data/vitarender/logs/<TITLEID>_logs.txt`).
