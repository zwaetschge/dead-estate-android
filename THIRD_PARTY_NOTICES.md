# Third-Party Notices

This repository contains clean-room runtime, launcher, build tooling, and JIT glue code licensed under the MIT License (see `LICENSE`). It contains **no** copyrighted game binaries or game assets from *No, I'm not a Human* (© Trioskaz / CRITICAL REFLEX).

Building the Android APK fetches and links the following open-source third-party projects:

## Cranelift (`cranelift-codegen`, `cranelift-frontend`)
- **Project**: Bytecode Alliance / Wasmtime — <https://github.com/bytecodealliance/wasmtime>
- **License**: Apache License 2.0 with LLVM Exception
- **Usage**: On-device x86-64 → ARM64 / x86-64 code generation in the clean-room Lazy JIT (`jit/`).

## `iced-x86`
- **Project**: <https://github.com/icedland/iced>
- **License**: MIT License
- **Usage**: x86-64 instruction decoding in `jit/`.

## DXVK Native 1.9.2b
- **Project**: <https://github.com/Joshua-Ashton/dxvk-native> (upstream <https://github.com/doitsujin/dxvk>)
- **License**: zlib/libpng License
- **Usage**: Direct3D 11 & DXGI translation layer over Vulkan (with Android WSI in `gfx/dxvk/`).

## SDL3 (3.2.12)
- **Project**: <https://github.com/libsdl-org/SDL>
- **License**: zlib License
- **Usage**: Android Activity/window lifecycle, touch/mouse/gamepad input, and audio playback (`android/`).

## pcrecomp (Expert AOT build only)
- **Project**: <https://github.com/shish/pcrecomp>
- **License**: MIT / upstream license
- **Usage**: Optional static x86-64 PE → C lifter used only when building the local Expert AOT edition from the user's own PC game copy (`./build.sh "/path/to/game"`).

## Game Trademarks & Copyright
*No, I'm not a Human* is a trademark and copyrighted work of Trioskaz / CRITICAL REFLEX. Unity is a trademark of Unity Technologies. This is an independent, unofficial open-source compatibility project and is not affiliated with or endorsed by Trioskaz, CRITICAL REFLEX, or Unity Technologies. You must own a legal PC copy of the game to supply the game files.
