# Dead Estate — Android Compatibility Port (`arm64-v8a`)

## Architecture
- **Engine**: GameMaker Studio 2 (Win64 PE32+, v`1.7.8`, Milkbar Lads / 2 Left Thumbs).
- **Clean-Room Lazy JIT (`./build.sh --lazy`, ~3.8 MiB APK)**: Contains ZERO copyrighted game files or lifted code. Compiles `Dead Estate.exe` x86-64 functions on-device via Cranelift ARM64 JIT (`jit/` -> `libdejit.a`) into a persistent ASLR-safe binary cache (`user/jit_cache/dejit-v1-*.bin`).
- **Graphics**: Direct3D 11 -> DXVK Native 1.9.2b (`gfx/dxvk/`, `gfx/hp_d3d11.cpp`) -> Vulkan (`ANativeWindow` on Android, Xlib on Linux host).
- **Audio**: OpenAL Soft -> WASAPI (`runtime/src/wasapi.c`) -> SDL3 stereo float audio stream.
- **Controls**: Native XInput pad 0 (`runtime/src/xinput.c` + `dinput8.dll` stub in `runtime/src/gms2_compat.c`), hardware Bluetooth/USB gamepads via SDL3, and on-screen twin-stick overlay (`PadView.java`) with optional right-stick auto-fire.
- **Localization**: Android launcher and importer (`Launcher.java`, `GameImporter.java`, `PadView.java`) are fully localized in English (`res/values/strings.xml`) and German (`res/values-de/strings.xml`).

## Key Directories
- `jit/` — Clean-room Rust Cranelift ARM64/x86-64 JIT (`iced-x86` + `cranelift-codegen`).
- `runtime/` — Win64-to-POSIX guest runtime (`modules_lazy.c`, `w64_jit.c`, `gms2_compat.c`, `wasapi.c`, `xinput.c`, `user32.c`, `steam.c`).
- `gfx/` — D3D11 bridge and DXVK Native Android WSI & shader preparation.
- `host/` — Linux x86-64 Lazy JIT debug host (`tools/build_host_lazy.sh` -> `build/host-lazy/deadestate-lazy`).
- `android/` — Android app (`ch.plum.deadestate`), SDL3 entry (`android_main.c`), EN/DE launcher, SAF/ZIP64 importer, twin-stick overlay.
- `port/RECOMP_STATUS.md` — Verified PC binary checksums, compatibility notes, and verification results.

## Repository Rules
- Never commit copyrighted game files or build outputs (`build/`, `work/`, `out/`, `third_party/`, `jit/target/`, `*.apk`, `*.so`, `*.keystore`).
- Run `python3 scripts/audit-clean-tree.py` before every release; it must pass with 0 findings.
