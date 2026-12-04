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
