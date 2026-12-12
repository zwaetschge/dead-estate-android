#!/bin/sh
# Build libmain.so + libSDL3.so for arm64-v8a with the NDK and copy them into jniLibs.
# env: ANDROID_SDK (default /sdk), JOBS (default 14)
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
SDK=${ANDROID_SDK:-/sdk}
NDK=$SDK/ndk/27.3.13750724
CMAKE=$SDK/cmake/3.31.6/bin/cmake
BD=$ROOT/build/android-lazy
mkdir -p "$BD"
$CMAKE -S "$ROOT/android/native" -B "$BD" -G Ninja -DCMAKE_MAKE_PROGRAM="$SDK/cmake/3.31.6/bin/ninja" \
  -DCMAKE_TOOLCHAIN_FILE="$NDK/build/cmake/android.toolchain.cmake" -DANDROID_ABI=arm64-v8a -DANDROID_PLATFORM=android-29 \
  -DANDROID_STL=c++_static -DCMAKE_BUILD_TYPE=Release -DW64_LAZY_JIT=ON > "$BD.cmake.log" 2>&1 || { tail -30 "$BD.cmake.log"; exit 1; }
if [ $# -gt 0 ]; then "$SDK/cmake/3.31.6/bin/ninja" -C "$BD" -j"${JOBS:-14}" "$@"; exit $?; fi
"$SDK/cmake/3.31.6/bin/ninja" -C "$BD" -j"${JOBS:-14}"
J="$ROOT/android/app/src/main/jniLibs/arm64-v8a"
mkdir -p "$J"
S="$NDK/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-strip"
"$S" --strip-unneeded -o "$J/libmain.so" "$BD/libmain.so"
"$S" --strip-unneeded -o "$J/libSDL3.so" "$(find "$BD" -name libSDL3.so | head -1)"
# llvm-strip keeps the original program headers, but fail loudly here rather than at APK time if a
# toolchain change ever drops the 16 KiB page size again (see tools/check_elf_16k.py).
python3 "$ROOT/tools/check_elf_16k.py" "$J/libmain.so" "$J/libSDL3.so" >/dev/null || {
  python3 "$ROOT/tools/check_elf_16k.py" "$J/libmain.so" "$J/libSDL3.so"; exit 1; }
ls -lh "$J"
