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

## GitHub issue #2 — Mali-G57 MC2 black screen with working audio (v0.2.5)

Reporter log (`deadestate-log-20261207-163437.txt`, SMART SM-A075M / MT6789, Android 16):
runtime healthy — 4352 cached functions, D3D11 device at feature level 11_0, `[android] GPU: Mali-G57
MC2 (ARM) [mali: fixed surface]`, `ResizeBuffers(2, 1280x576)`, 60 fps, audio peak 0.46. So presents
report success but nothing reaches the panel; the v0.2.2 fixed-surface guard was active (no
`kept fixed surface` line => DXVK never even asked for a resize).

Missing from that log: DXVK's `Presenter: Actual swap chain properties` (Logger::info is filtered),
so extent/format/compositeAlpha were invisible. Fixed in 0.2.5 (`gfx/dxvk/prepare.py`):

1. **Extent pinned to the surface** — DXVK takes `surfaceCapabilities.currentExtent`; when it and the
   ANativeWindow buffer geometry drift apart Mali presents into buffers nobody composites. The
   swap chain extent is now forced to `hp_wsi_surface_geometry()` (buffer geometry, render size
   before the first surface) and DXVK scales the back buffer into it.
2. **compositeAlpha honoured** — OPAQUE was requested unconditionally; a driver that only offers
   INHERIT takes alpha from the image, and GameMaker's back buffer alpha is 0 => fully transparent
   surface (black over the wallpaper, audio unaffected). Now `OPAQUE if supported else INHERIT`, and
   all four present shaders (`dxvk_present_frag*.frag`) force `o_color.a = 1.0f`.
3. **Failure is logged instead of swallowed** — a failed `vkCreateSwapchainKHR` used to be returned
   as success with `imageCount = 0`; it now logs the VkResult, and `[vk] present:` /
   `[vk] surface format` / `[vk] vkQueuePresentKHR:` lines make the next report conclusive.

## Issue #2, second report (v0.2.5 log, 2026-12-07 18:22) — what it proved

The new swap chain diagnostics landed, and they rule out the 0.2.5 guesses while exposing the real
anomaly:

```
[vk] present: currentExtent 1280x576 (min 1x1 max 4096x4096) surface 1280x576
    | picked 1280x576 fmt 37 cs 0 mode 1 images 5 compositeAlpha 0x8 (supported 0x8)
[vk] surface format 0: 37 / colorspace 0   (R8G8B8A8_UNORM / SRGB_NONLINEAR)
[vk] vkQueuePresentKHR: 1000001003 (image 0 of 6)      <- VK_SUBOPTIMAL_KHR, every frame
```

- extent == surface == currentExtent, format RGBA8 + SRGB nonlinear are the driver's first choice,
  `compositeAlpha` 0x8 = INHERIT (the only mode the driver supports) and the 0.2.5 present shaders
  force alpha 1.0 — none of that is the cause.
- `VK_SUBOPTIMAL_KHR` on **every** present from the first frame is the smoking gun: the swap chain
  is created with a property the surface disagrees with. The only property DXVK guesses is
  `preTransform`, which was hardcoded to `VK_SURFACE_TRANSFORM_IDENTITY_BIT_KHR`.
- v0.2.6 therefore passes `caps.currentTransform` (when listed in `supportedTransforms`) and logs
  `[vk] transform: current 0x… supported 0x…` plus `[android] window WxH format F` so the next log
  distinguishes "transform was the cause" (presents become VK_SUCCESS) from anything else.
- Side finding from the same log: the reporter's PanVK pack failed to load —
  `library "libhardware.so" not found ... in namespace clns-9`. Dependencies that live in
  `/vendor/lib64` (libhardware, libcutils, libsync, libhidlbase) are now pre-loaded with
  `RTLD_GLOBAL` before the custom driver is dlopen'ed (`runtime/src/vk_driver.c`), which is what
  makes Android-built Mesa PanVK packs loadable without libadrenotools.

## Issue #2, third report (v0.2.6 log) — preTransform was real, blackness is elsewhere

```
[android] window 1280x576 format 4 (buffers geometry 1280x576)   <- WINDOW_FORMAT_RGB_565!
[vk] transform: current 0x2 supported 0x1ff                     <- ROTATE_90, all transforms
[vk] present: ... compositeAlpha 0x8 (supported 0x8)             <- INHERIT only
(no [vk] vkQueuePresentKHR lines at all)                         <- presents are VK_SUCCESS now
```
- 0.2.6 removed the per-frame `VK_SUBOPTIMAL_KHR`: with `preTransform = ROTATE_90` the swap chain
  matches the surface, so `vkQueuePresentKHR` succeeds on every frame. The screen stays black all
  the same, so the WSI-side properties are no longer the suspect.
- New suspect: `ANativeWindow_getFormat() == 4` = `WINDOW_FORMAT_RGB_565` while the swap chain is
  `R8G8B8A8_UNORM`. `ANativeWindow_setBuffersGeometry(w, h, 0)` only means "keep the current
  format", and this device's queue sat on 565. 0.2.7 requests `WINDOW_FORMAT_RGBA_8888` explicitly.
- 0.2.7 also adds a decisive diagnostic instead of more guessing: launcher checkbox
  **Test pattern (diagnose black screen)** → `user/test_pattern` → `HP_TEST_PATTERN=1` →
  `D3D11SwapChain` clears the swap chain image to magenta for the first 600 frames instead of
  blitting the game frame. Magenta on the panel = WSI/compositor fine, the DXVK blit is black;
  still black = the surface path itself is broken.
- PanVK still fails to load (`libhardware.so` not found): 0.2.7 logs every preload attempt
  (`[vk] platform preload: N ok, unloadable: …`) so the next report shows whether the vendor libs
  exist at all on this Samsung build.

## Issue #2 root cause (v0.2.7 test pattern) — present shader sampled a null gamma texture

The magenta test pattern **showed up** on the reporter's Mali-G57, and only after the first present
(the game's first frame). That splits the problem in two halves and settles it:

* surface / Vulkan WSI / compositor path = **works** (magenta gets displayed, with ROTATE_90,
  INHERIT compositing and pinned extent),
* the present **blit** = produces black.

Reading `src/dxvk/dxvk_swapchain_blitter.cpp` gives the mechanism: dxvk-native never sets a gamma
ramp, so `m_gammaView` is null, but the present shaders declare
`layout(constant_id = 1) const bool s_gamma_bound = true` and the blitter always does
`bindResourceView(BindingIds::Gamma, m_gammaView, nullptr)` — it samples a **null 1D combined image
sampler** on every present. Sampling an unbound descriptor is undefined behaviour: Adreno returns
white (so the image looks correct there), Mali returns 0, which zeroes R/G/B of every presented
frame -> black screen at 60 fps with working audio.

Fix (v0.2.8): set specialization constant 1 to 0 in `DxvkSwapchainBlitter::draw()` when no gamma
view is bound, so the shader skips the gamma lookup entirely.

Second diagnostic in the same build: with the test pattern on, the first three frames log
`hp: back buffer probe N of 3: WxH centre BGRA r g b a` (a 4x4 readback of the D3D11 back buffer),
which proves whether the game rendered into the back buffer at all.

## Issue #2, v0.2.8 report — the gamma theory is disproven, probes were too early

- `[dxvk] hp: back buffer probe 1 of 3: 1024x576 centre BGRA 0 0 0 0` — the D3D11 back buffer is
  fully black (alpha 0 too) at the first presents. Those are startup frames (the game presents before
  it has drawn), so this is **not** yet proof that the game renders nothing.
- The 0.2.8 hypothesis (null gamma sampler) is dead: `DxvkGraphicsPipeline::compileGraphicsPipeline`
  uploads *every* spec constant from `state.sc.specConstants[...]`, which defaults to 0, so
  `s_gamma_bound` was already compiled out. The explicit `setSpecConstant(1, …)` stays only as
  documentation.
- What v0.2.8 *did* establish: with the test pattern the panel is magenta for exactly the first 600
  presents and black afterwards, i.e. writing into the swap chain image displays, running the present
  blit does not.

v0.2.9 moves the probe to frames 1, 601 and 900 (after the test pattern) and adds a second probe of
the **presented swap chain image** (TRANSFER_SRC usage added when the surface allows it, read back one
frame later). The pair decides it: back buffer black + presented black = the game renders nothing on
Mali; back buffer has pixels + presented black = the present blit/presenter is at fault.

## Issue #2, v0.2.9 report — the single-pixel probes were too coarse

```
frame 1   back buffer 1024x576 centre BGRA 0 0 0 0 | presented 0 0 0 0
frame 601 back buffer 1280x576 centre BGRA 0 0 0 0 | presented 0 0 0 0
frame 900 back buffer 1280x576 centre BGRA 0 0 0 0 | presented 0 0 0 255
```
- Frame 900's presented alpha 255 is our opaque present shader working, so the blit runs and writes.
- The back-buffer readings are centre texels only: Dead Estate's intro/loading frames are dark and
  GameMaker clears alpha to 0, so "0 0 0 0" at one pixel proves nothing either way.
- Host reference: `work/shots/menu_009.png` shows the same build rendering the game correctly on the
  Linux host, so the port's D3D11 path itself is sound.

v0.3.0 replaces the texel probe with a frame-content probe (HP_BACKBUFFER_PROBE, behind the launcher
test-pattern switch): on frames 1/601/900 it copies the **entire** back buffer and the **entire**
presented swap chain image into staging buffers and logs `non-black N/M maxRGB r,g,b maxA a`, plus
DXVK's own `draw calls / render passes / gfx pipelines / presents` counters. That distinguishes
"game draws nothing" from "game draws, DXVK drops it" from "everything works, panel/compositor".

## Issue #2 v0.3.0 frame probe + Issue #3 portrait regression (v0.3.1)

v0.3.0 whole-frame probe (test pattern on, frames 1/601/900):
```
engine frame 601: draw calls 5213 render passes 5404 gfx pipelines 9 presents 600
back buffer frame 601 1280x576: non-black 0/11520 maxRGB 0,0,0 maxA 0
engine frame 900: draw calls 9044 ... | back buffer: non-black 0/11520 maxRGB 0,0,0 maxA 0
```
So the guest issues thousands of draw calls but **not one pixel of the D3D11 back buffer is
written** on Mali — not even a clear colour (alpha 0 everywhere). The present path is fine, the
rendering is not producing output. Next probe is therefore draw state, not pixels.

Issue #3 (Tab A9+ / Adreno 619): stuck in portrait since 0.2.6 - that is exactly the release that
honoured `surfaceCapabilities.currentTransform` (ROTATE_90 on that tablet), so the driver rotated the
image a second time. Reverted to `VK_SURFACE_TRANSFORM_IDENTITY_BIT_KHR`; the transform is only
logged now. The per-frame `VK_SUBOPTIMAL_KHR` on Mali that motivated the change was decorative - the
black screen stayed - so nothing is lost.

v0.3.1 adds `HP_DRAW_PROBE` (enabled together with the test-pattern switch): the first ten draws log
`[draw] #N verts topo rt WxH vp WxH@x,y vs fs` and any draw that DXVK's state machine refuses to
emit is logged as `[draw] DXVK state machine skipped a draw of N vertices`.

### v0.3.2 — which operation (if any) writes the back buffer

v0.3.1's draw-state log (issue #2, Mali-G57):
```
[draw] #3 6 verts topo 3 rt 1024x576 vp 1024x-576@0,576 vs 1 fs 1
[draw] #5 4 verts topo 4 rt 480x270  vp 480x-270@0,270  vs 1 fs 1
engine frame 900: draw calls 8236 ... | back buffer: non-black 0/11520
```
Draws are emitted correctly (negative viewport height is DXVK's y-flip, normal), but every one of
them targets the game's own 480x270 / 1024x576 surfaces. Nothing targets the 1280x576 back buffer
that `CreateBackBuffer()` clears to (0,0,0,0) — hence alpha 0 everywhere and a black screen while
audio and the present path work.

v0.3.2 publishes the back buffer image pointer (`g_hpBackbufferImage`, set in `CreateBackBuffer`)
and logs, when `HP_DRAW_PROBE` is on:
- `[draw] back buffer is WxH (created and cleared to 0,0,0,0)`
- `[draw] back buffer bound as render target` (max 5)
- `[draw] draw into the back buffer` (max 5)

### v0.3.3 — copy/blit/resolve hooks

0.3.2 covered render-target binding and draws only. If the engine composites the application surface
with `CopyResource`/`StretchRect` (a copy, not a draw), the probe would stay silent for the wrong
reason. v0.3.3 adds `hp_note_image_write()` to `DxvkContext::copyImage`, `blitImage` and
`resolveImage`, so any image write into the back buffer is logged as
`[draw] <op> writes the back buffer`.

### v0.3.4 — engine surface probe + green source fill (issue #1/#2)

v0.3.3 log from the TECNO (Mali-G57 MC2) settled one thing and opened a second:
```
[draw] back buffer bound as render target
[draw] #3 6 verts topo 3 rt 995x560 vp 995x-560@0,560 vs 1 fs 1
[draw] draw into the back buffer
[dxvk] hp: back buffer frame 601 1280x560: non-black 0/11200 maxRGB 0,0,0 maxA 0
[dxvk] hp: engine frame 601: draw calls 7051 render passes 6666 ... presents 600
```
The engine *does* render into the D3D11 back buffer (bound + drawn, sane state), the present path
runs, and the image still reads all-zero. Meanwhile the magenta test pattern (a Vulkan
`clearImageView`, no shader) always reaches the panel. So either the shader-based present blit does
not run on this GPU, or the engine's own pixels never exist.

v0.3.4 splits those two:
- `Test pattern 2` (launcher) / `HP_PRESENT_SRC_FILL`: clear the game frame green, then present with
  the normal DXVK blit. Green on screen => the blit works and the engine's pixels are missing; still
  black => the blit itself is broken on Mali.
- the content probe now also dumps `engine surface frame N WxH` - the last non-swap-chain render
  target the engine bound (kept alive via an `Rc` in `DxvkContext`) - so we can see whether the
  game's 480x270 surface ever gets pixels.

### v0.3.5 — the engine surface is empty too; classify the present path

v0.3.4 log (SM-A075M, Mali-G57 MC2, `Test pattern 2` = green source fill, screen stayed black):
```
[dxvk] hp: back buffer frame 601 1280x576: non-black 0/11520 maxRGB 0,0,0 maxA 0
[dxvk] hp: engine surface frame 601 1024x576: non-black 0/9216 maxRGB 0,0,0 maxA 0
[dxvk] hp: engine surface frame 1 480x270: non-black 0/2040 maxRGB 0,0,0 maxA 0
```
So it is not the present path and not the composite: **the engine's own render targets never receive a single pixel** either, while a plain Vulkan clear (magenta test pattern) always reaches the panel. Thousands of draws are emitted with valid state; nothing rasterises.

v0.3.5 classifies the present stage from the screen alone (`Test pattern 2`, mode 3):
destination cleared magenta, source cleared green, then `vkCmdBlitImage` (no shader, no descriptors):
- magenta left  -> the blit never runs,
- green         -> hardware blit works, the shader/descriptor path is what fails,
- black         -> the blit runs and reads zeros.

## 16 KiB page alignment for *all* shared libraries (v0.3.6 source fix)

Independent APK inspection of the released v0.3.5 asset found `lib/arm64-v8a/libSDL3.so` built with
`p_align=4096` and two `PT_LOAD` segments whose `p_offset - p_vaddr` was not 0 mod 16384 (12288 and
8192), i.e. the library could not be mapped on an Android 15/16 device with 16 KiB pages.
`libmain.so` was correct. `zipalign -P 16` did not catch it: it only checks the start offset of an
*uncompressed* `.so` in the archive, and both libraries are compressed.

Cause: the 16 KiB link flag was a per-target option on `main`
(`target_link_options(main PRIVATE "-Wl,-z,max-page-size=16384")`), so the SDL3 shared library built
by the `third_party/SDL3-3.2.12` sub-project kept the NDK default of 4 KiB.

Fix: `android/native/CMakeLists.txt` now sets `HP_PAGE_LINK_FLAGS` as a global link option
(`CMAKE_SHARED/MODULE/EXE_LINKER_FLAGS` + `add_link_options`) before any `add_subdirectory`, so every
shared object in the tree is 16 KiB aligned.

Gate: new `tools/check_elf_16k.py` parses the program headers of every `.so` (from an APK or a bare
ELF), requires `p_align >= 16384` and `p_offset % 16384 == p_vaddr % 16384`, and is called from
`tools/build.sh` after signing (hard failure) and from `tools/build_android_so.sh` right after
`llvm-strip`.

Verified locally (v0.3.6 / versionCode 18, not released):
```
lib/arm64-v8a/libSDL3.so: PT_LOAD p_align=16384 ok ok ok
lib/arm64-v8a/libmain.so: PT_LOAD p_align=16384 ok ok ok
16 KiB ELF check: 2 libraries, 0 problem(s)
```

## v0.3.6 diagnostic: synchronous readback verdict (issue #1/#2)

Both Mali-G57 reporters ran v0.3.5 with "Test pattern 2" and reported a magenta screen
(@pureeuphony: "flashes of magenta accompanied by the in-game audio", @sussyidk: "the screen is
flickering in magenta"). In that mode the swap chain image is cleared magenta, the D3D11 back buffer
cleared green and then copied with `vkCmdBlitImage`; magenta on screen therefore means no green
reached the swap chain image. Two explanations remain: writes to DXVK-allocated images never land,
or the hardware blit is a no-op on this driver. The existing "presented image" probe could not
answer it (it reads the staging buffer from the next frame, unsynchronised).

Mode 5 replaces the colour guessing with three synchronous readbacks in one submission (clear swap
chain image -> copy, clear back buffer -> copy, `vkCmdBlitImage` -> copy), each dumped as
`hp: mode5 ...` lines, and then paints the *verdict* as a steady colour on the panel (present blit
skipped):

| panel | meaning |
|-------|---------|
| white | all three landed: clears and hardware blit work |
| cyan | clears land, the hardware blit does not |
| red | the back buffer clear does not land |
| yellow | reading the swap chain image back returns nothing |

Also added: `hp: mode5 dst ... samples N fmt F | src ... samples N fmt F` (to rule MSAA readback
artefacts in or out), `[draw] back buffer is WxH samples N fmt F`, and `emitted/skipped` draw
counters in the `hp: engine frame` line (to check whether DXVK's async pipeline compiler is still
skipping draws at frame 601/900 - the per-draw log was capped at 10).

Build v0.3.6 / versionCode 18 also contains the 16 KiB page alignment fix for libSDL3.so and the
`tools/check_elf_16k.py` gate.
