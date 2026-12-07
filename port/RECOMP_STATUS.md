# Dead Estate — Recompilation & Compatibility Status

## Verified PC Build
- **Game**: Dead Estate (`v1.7.8`, Milkbar Lads / 2 Left Thumbs)
- **Engine**: GameMaker Studio 2 (Win64 PE32+, Direct3D 11, OpenAL Soft via WASAPI, XInput)
- **Tested Binary Hashes (SHA-256)**:
  - `Dead Estate.exe` (13,220,352 bytes, 36,925 `.pdata` functions, 388 PE imports):
    `de6cb94d6a6fdecb561252c3816f37bccfcb2575d5dc3ebaeea142321f938ac4`
  - `data.win` (76,636,556 bytes, GEN8 bytecode v17):
    `038a636ce7d1b3d677a4ff5a317f5f522bf5cc31d86b0024a601ea0d2e4d119e`

## Key Compatibility Fixes
1. **Unchecked `DwmEnableMMCSS` call (`0x140007f85`)**: GMS2 resolves `DwmEnableMMCSS` from `dwmapi.dll` and invokes it without a null check; exported in `runtime/src/gms2_compat.c` alongside `DwmGetCompositionTimingInfo`.
2. **DirectInput8 null dereference on `WM_DEVICECHANGE` (`0x14001a5f2`)**: GMS2's gamepad hotplug handler calls `g_pDirectInput8->EnumDevices` unconditionally when `WM_DEVICECHANGE` arrives; added a minimal `dinput8.dll` (`DirectInput8Create` + empty `IDirectInput8` COM vtable) so GMS2 cleanly enumerates 0 DirectInput devices and activates full native XInput pad 0 support.
3. **XInput hotplug notification**: `w64_xinput_set()` posts `WM_DEVICECHANGE` (`DBT_DEVNODES_CHANGED`) on initial pad connection, and `android_main.c` connects XInput pad 0 before game boot so Dead Estate starts directly in twin-stick controller mode.
4. **Full GMS2 Win32 import coverage (`388/388`, 0 unimplemented)**: Added `runtime/src/gms2_compat.c` plus missing `USER32`/`KERNEL32` aliases (`MsgWaitForMultipleObjectsEx`, `CreateWaitableTimerW`, `CreateEventExA`, `EnumDisplayDevicesW`, `IntersectRect`, `MapWindowPoints`, `wsprintfW`, `UuidCreate`/`UuidToStringW`, `timeGetDevCaps`, `joyGetPosEx`, `inet_pton`/`inet_ntop`, GDI32 regions, offline WinINet & Media Foundation stubs).
5. **DXVK state cache fallback**: `gfx/hp_d3d11.cpp` defaults `DXVK_STATE_CACHE_PATH` to `w64_userdir` if unset, preventing `std::filesystem_error` on read-only game directories.

## Host Verification (Linux x86-64, Xvfb + Mesa Lavapipe Vulkan, Clean-Room Lazy JIT)
- **Boot & Splashes**: Milk Bar Lads & Newgrounds splashes render cleanly; intro cutscene animates smoothly and skips cleanly via XInput `B` double-press.
- **Title Screen & Main Menu**: Renders crisp 1280x720 (`v1.7.8`), full XInput menu navigation (`D-Pad` + `A`).
- **Character Select & Live Mansion Gameplay**: Selected Jeff (`PLAY! / NORMAL / COSTUME A`), procedural floor 1 generation completed (`8 normal screens`), live isometric movement, jumping, 360° right-stick aiming, shooting (`RT`), and destructible pot physics (`broken pots: 1, 2`) all verified visually with screenshots (`docs/shot_*.jpg`).
- **Performance**: Locked **58–60.0 fps** even on CPU software Vulkan (Mesa Lavapipe), ~4,800 JIT-compiled functions cached in ~11 MB.
- **Audio**: Both `audiogroup1.dat` and `audiogroup2.dat` load cleanly; live WASAPI stereo output (`peak 0.44–0.845`, **`0 of 1000 blocks short`**).
- **Saves & Settings**: `save.sav` and `settings.sav` persist and reload (`LOADED SETTINGS`) cleanly under `user/C/Users/Player/AppData/Local/Dead_Estate/`.

## Custom Vulkan driver support (v0.2.0)

- Launcher: `Auto | System | Custom (<driver>)`. **Import driver (ZIP / .so)** takes an Adrenotools
  pack (`.zip` with `meta.json` + `.so`) or a plain ARM64 `.so` through SAF, validates the ELF
  (`EM_AARCH64`), unpacks it into the app-internal `drivers/<name>/` and writes `user/driver.conf`;
  **Remove custom driver** resets to `Auto`. All new strings exist in EN and DE.
- Native (`runtime/src/vk_driver.c`): `dlopen`s the driver, probes `vkCreateInstance` +
  `vkEnumeratePhysicalDevices`, and only then redirects DXVK's Vulkan entry point
  (`dxvkAndroidSetInstanceProcAddr`, patched into `src/vulkan/vulkan_loader.cpp` by
  `gfx/dxvk/prepare.py`). Every failure path logs the reason and keeps the system driver.
  `TMPDIR`/`MESA_SHADER_CACHE_DIR` point at `user/driver_cache` so Mesa caches shaders.
- Diagnostics: the active driver is line 1 of `user/runtime.log` (`[android] Vulkan driver: …`)
  and part of the **Copy log** header (APK/JIT, device, GPU, driver + path, render size, game dir).
- Build: `versionCode 2` / `0.2.0`, same keystore, v3-signed (v1/v4 off) and 16 KiB-aligned;
  `scripts/audit-clean-tree.py` PASS. No device was connected for the on-device check.

## Mali / Valhall startup crash fix (v0.2.1, GitHub issue #1)

- DXVK 1.9.2 requested `geometryShader`, `depthClamp`, `fillModeNonSolid`, `shaderClipDistance`,
  `shaderCullDistance` and `textureCompressionBC` unconditionally from feature level 9_1 on.
  Mali-G52/G57/G76 (MediaTek Dimensity 6080, Tecno Pova 5 Pro) have none of depthClamp,
  fillModeNonSolid, shaderCullDistance or BC compression, so `checkFeatureSupport()` failed for
  **every** feature level, DXVK threw `DxvkError` and the app died during startup — independent of
  how the game data was imported.
- `gfx/dxvk/prepare.py` now requests each of those features only when the adapter reports it
  (`supported.core.features.*`) and logs the ones a GPU lacks once ("tm: GPU lacks optional
  features: …"). Adreno/Turnip/lavapipe support all of them → unchanged there.
- Verified: full rebuild, patch present in the prepared DXVK source, APK 0.2.1 (`versionCode 3`,
  same keystore, 16 KiB aligned, audit PASS). **Not verified on Mali hardware** — no device here.

## Mali black-screen workaround + log filtering (v0.2.2, GitHub issue #1 follow-up)

- v0.2.1 boots on Mali-G57 (Mali-G57/Dimensity 6080: audio, touch pad, 50+ fps presented) but the
  screen stayed black and the game ended by itself. Likely cause: `wsi::resizeWindow` called
  `ANativeWindow_setBuffersGeometry()` while the swap chain was presenting, so the compositor kept
  reading buffers of the previous size (`[user32] resize … -> 995x560`, then `1280x560`, while
  `[dxgi]` counted 1000+ presents).
- `gfx/dxvk/hp_wsi.cpp` now keeps the surface geometry fixed on ARM/Mali GPUs (detected through the
  active Vulkan driver, `runtime/src/vk_driver.c`: `ds_vk_is_mali()`) and lets DXVK scale the game's
  back buffer into the surface — the behaviour of a normal Android game. Adreno/Turnip keep the
  previous resize path.
- Diagnostics: the GPU is now named from Vulkan (`[android] GPU: Mali-G57 MC2 (ARM) [mali: fixed
  surface]`), surface geometry changes are logged, and **Copy log** filters the `[guest] … (ref
  instance …)` / ogg-decode spam and keeps 800 lines, so the startup lines survive in a report.

## Dual mode: prebuilt Lazy-JIT APK + self-build AOT (v0.2.3)

- `./build.sh --lazy` → `out/DeadEstate-Android-Lazy-<ver>.apk` (unchanged, what the releases carry).
- `./build.sh --aot <dejit-v1-aarch64-<hash>.bin>` → `out/DeadEstate-Android-AOT-<ver>.apk`: the
  cache is baked into `assets/jit_cache/` (`tools/build.sh`, arg parsing in `build.sh`), installed to
  `files/user/jit_cache/` on first start (`JitCache.java`, called from `GameActivity.onCreate` and the
  launcher), and the Lazy JIT keeps compiling every function it lacks — no `exit code=90` risk.
- Harvest path: launcher button **Export AOT cache (for self-build)** writes the device-compiled
  cache via SAF (`ACTION_CREATE_DOCUMENT`), EN/DE strings included.
- The cache is generated from the builder's own game copy: `.gitignore`d, skipped by
  `audit-clean-tree.py`, never in a published APK. A cache that does not match the imported
  `Dead Estate.exe` is ignored by `jit/src/cache.rs` (magic/version/helper-count/PE-size checks).
- Tested: `--aot` produces an APK containing exactly `assets/jit_cache/<cache>.bin`, `--lazy`
  contains none; audit PASS; versionCode 5 / 0.2.3.
