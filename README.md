# Dead Estate — Android (`arm64-v8a`)

> **Deutsch:** [README.de.md](README.de.md)

An unofficial, clean-room Android (`arm64-v8a`) compatibility runtime & Lazy JIT port for the PC version of ***Dead Estate*** (Milkbar Lads / 2 Left Thumbs, GameMaker Studio 2 Win64, v`1.7.8`).

> [!IMPORTANT]
> **Bring Your Own Game (BYOG):** This repository and its prebuilt **Lazy JIT** APK contain **zero copyrighted game files, zero game assets, and zero lifted game code**. You must own a legal PC copy of *Dead Estate* and import its files (`Dead Estate.exe`, `data.win`, `audiogroup1.dat`, `audiogroup2.dat`) on your Android device.

<p align="center">
  <img src="docs/shot_main_menu.jpg" alt="Dead Estate Main Menu (v1.7.8)" width="48%" />
  <img src="docs/shot_char_select.jpg" alt="Dead Estate Character Select (Jeff)" width="48%" />
</p>
<p align="center">
  <img src="docs/shot_gameplay_hud.jpg" alt="Dead Estate Mansion Gameplay with Native XInput HUD" width="48%" />
  <img src="docs/shot_gameplay_combat.jpg" alt="Dead Estate Live Combat & Destructibles" width="48%" />
</p>

---

## Quick Start

1. Download **`DeadEstate-Android-Lazy-0.1.0.apk`** (~3.8 MiB) from [**GitHub Releases**](https://github.com/zwaetschge/dead-estate-android/releases/latest) and install it on an Android 10+ (`arm64-v8a`, Vulkan 1.1+) device.
2. Open **Dead Estate** (launcher automatically follows your Android system language: English or German) and import your legally owned PC folder of *Dead Estate* (`Dead Estate.exe`, `data.win`, `audiogroup1.dat`, `audiogroup2.dat`, ~500–800 MB) using **Select Folder**, **Select ZIP Pack**, or USB copy into:
   ```text
   Android/data/ch.plum.deadestate/files/game/
   ```
3. Tap **Play**. On first launch, the on-device Cranelift ARM64 JIT compiles encountered x86-64 functions into a persistent cache (`files/user/jit_cache/`). Subsequent launches reload the cached ARM64 code almost instantly.

---

## Features & Controls

- **Graphics**: Direct3D 11 (DXBC shaders) → DXVK Native 1.9.2b → Vulkan (`ANativeWindow`), crisp pixel-art scaling with auto-configured mobile tiled-GPU `dxvk.conf` (`d3d11.disableMsaa = True`, `d3d11.relaxedBarriers = True`).
- **Vulkan driver selection**: `Auto | System | Custom (<driver>)` in the launcher. Import a driver pack (Adrenotools `.zip` with `meta.json` + `.so`, or a plain ARM64 `.so`) via the system file picker; it is unpacked into the app-internal `drivers/` directory and can be removed again with one tap. A driver that cannot create a Vulkan instance is logged and the port falls back to the system driver instead of crashing (`runtime/src/vk_driver.c`, DXVK entry-point redirection in `gfx/dxvk/prepare.py`). Useful for Adreno 6xx/7xx devices whose stock driver renders Dead Estate's D3D11 path incorrectly.
- **Diagnostics**: **Copy log** puts a 6-line header (APK/JIT, device, GPU, active Vulkan driver + path, render size, game dir) plus the filtered `runtime.log` tail on the clipboard; the same driver line is the first entry of `files/user/runtime.log`. **Export log (GitHub)** saves the same report — full filtered log, no length limit — as `deadestate-log-<timestamp>.txt` via the system file picker (SAF, no storage permission), ready to attach to a GitHub issue.
- **Audio**: GameMaker Studio 2 OpenAL Soft → WASAPI (`runtime/src/wasapi.c`) → SDL3 stereo float audio (`0 of 1000 blocks short`).
- **Twin-Stick Controls**:
  - **Hardware Controllers**: Native Bluetooth/USB gamepad support via SDL3 → XInput (Dead Estate automatically activates full controller prompts and 360° aiming).
  - **On-Screen Twin-Stick Pad**: Left stick to move, right stick to aim with optional automatic firing (`RT` engages past 35% deflection), dedicated Fire/Jump/Swap/Interact/Map/Pause buttons, compact D-Pad for menus, and a top-right toggle button.
- **Saves & Settings**: Persisted locally under `Android/data/ch.plum.deadestate/files/user/C/Users/Player/AppData/Local/Dead_Estate/` (`save.sav`, `settings.sav`).

---

## Building From Source

Requires Docker (or Linux with Rust + `aarch64-linux-android`, Java 17, Python 3, `glslang-tools`, and Android SDK/NDK `27.3.13750724` + CMake `3.31.6`):

```sh
./build.sh --lazy
# Output: out/DeadEstate-Android-Lazy-<version>.apk   (on-device Cranelift JIT)
```

`./build.sh` builds the Docker image on first use, so a fresh clone needs only Docker plus the
arguments passed through (`JOBS=…`, `DEADESTATE_KEYSTORE…` for your own release key). On Windows use
Git Bash or WSL2 inside the repository directory.

### Self-Build AOT (harvested ARM64 code cache)

The prebuilt APK compiles the guest code on the device. If you want to skip that (weak/mid-range
SoCs, instant first start), bake a cache that was compiled once on your own device into your own APK:

1. Install the Lazy APK, import your copy, and play for a while (the JIT cache grows while you play;
   the launcher status shows its size).
2. Launcher → **Export AOT cache (for self-build)** → save `dejit-v1-aarch64-<hash>.bin` on the phone
   or PC.
3. Build your own APK with that cache inside:

```sh
./build.sh --aot dejit-v1-aarch64-<hash>.bin
# Output: out/DeadEstate-Android-AOT-<version>.apk
```

The cache is baked into `assets/jit_cache/` and installed into `files/user/jit_cache/` on first
start. It is machine code compiled from **your** game copy, so it never enters this repository
(`.gitignore`, and `audit-clean-tree.py` skips that directory) and it is **not** part of any
published APK — only your own build contains it. A cache that does not match your `Dead Estate.exe`
is ignored by the runtime, and the Lazy JIT keeps compiling every function the harvested cache does
not contain, so an AOT build never loses compatibility.

### Pre-Release Clean-Tree Audit

```sh
python3 scripts/audit-clean-tree.py
```

Verifies that zero copyrighted game binaries/assets, compiled objects, private keys, or internal paths exist in the repository.

---

## Architecture Overview

- **`jit/`** — Clean-room Rust Cranelift ARM64/x86-64 JIT (`iced-x86 1.22` + `cranelift-codegen 0.138`) with W^X-safe per-function emission, `.pdata` C++ EH3/EH4 frame tagging, and an ASLR-safe relocatable binary disk cache (`DEESTJT1`).
- **`runtime/`** — Win64-to-POSIX compatibility runtime: PE loader with relocation & IAT binding (`modules.c`), Win64 C++ EH3/EH4 (`eh64.c`), synchronization (`k32_sync.c`), GMS2/Win32 API layer (`gms2_compat.c`: `DwmEnableMMCSS`, `DirectInput8Create` stub for clean `WM_DEVICECHANGE` XInput detection, WinMM/RPCRT4/GDI32/Winsock/Media Foundation stubs), WASAPI audio (`wasapi.c`), XInput (`xinput.c`), and offline Steam stub (`steam.c`).
- **`gfx/`** — D3D11/DXGI bridge (`hp_d3d11.cpp`) and DXVK Native 1.9.2b Android WSI (`gfx/dxvk/`).
- **`android/`** — Android app (`ch.plum.deadestate`), SDL3 native entry (`android_main.c`), EN/DE localized launcher (`Launcher.java`), SAF folder / ZIP64 importer (`GameImporter.java`), and twin-stick touch overlay (`PadView.java`).
- **`port/RECOMP_STATUS.md`** — Verified PC binary checksums, compatibility notes, and host verification results.

## License & Legal

Code in this repository is licensed under the **MIT License** ([LICENSE](LICENSE)). Third-party open-source components (Cranelift, `iced-x86`, DXVK Native, SDL3) are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

*Dead Estate* is © Milkbar Lads / 2 Left Thumbs. This project is an independent, unofficial open-source compatibility port and is not affiliated with or endorsed by the game's developers or publisher.
