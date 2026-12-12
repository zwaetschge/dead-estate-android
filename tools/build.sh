#!/bin/sh
# One-shot clean-room Android APK build for Dead Estate (arm64-v8a):
#   tools/build.sh --lazy            -> out/DeadEstate-Android-Lazy-<version>.apk
#   tools/build.sh --aot <cache.bin> -> out/DeadEstate-Android-AOT-<version>.apk with the cache baked
#                                       into the APK assets (self-build AOT; the Lazy JIT stays the
#                                       fallback for anything the harvested cache does not contain)
#
# Run inside the build image (docker/Dockerfile), or on a Linux host with Rust + aarch64-linux-android,
# clang, python3, and ANDROID_SDK pointing at an SDK with NDK 27.3.13750724 and CMake 3.31.6.
# Optional signing env vars: DEADESTATE_KEYSTORE, DEADESTATE_KEYSTORE_PASSWORD,
# DEADESTATE_KEY_ALIAS, DEADESTATE_KEY_PASSWORD.
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"

MODE=lazy
CACHE=
while [ $# -gt 0 ]; do
  case "$1" in
    --lazy) MODE=lazy ;;
    --aot) MODE=aot; CACHE=${2:-}; [ $# -gt 1 ] && shift ;;
    --aot=*) MODE=aot; CACHE=${1#--aot=} ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done
ASSETS="$ROOT/android/app/src/main/assets/jit_cache"
rm -rf "$ASSETS"
if [ "$MODE" = aot ]; then
  [ -n "$CACHE" ] || { echo "--aot needs a cache file: ./build.sh --aot <cache.bin>" >&2; exit 2; }
  [ -s "$CACHE" ] || { echo "cache file not found or empty: $CACHE" >&2; exit 2; }
  case "$(basename "$CACHE")" in
    dejit-v*-aarch64-*.bin) ;;
    *) echo "warning: $(basename "$CACHE") is not named dejit-v<N>-aarch64-<pe-sha16>.bin;" \
            "the runtime ignores a cache that does not match the imported game copy" >&2 ;;
  esac
  mkdir -p "$ASSETS"
  cp "$CACHE" "$ASSETS/"
  echo "== AOT: baked $(basename "$CACHE") ($(wc -c < "$CACHE") bytes) into the APK assets"
fi

SDK=${ANDROID_SDK:-/sdk}
[ -d "$SDK/ndk/27.3.13750724" ] || { echo "ANDROID_SDK ($SDK) has no ndk/27.3.13750724"; exit 1; }

echo "== 1/6 third-party sources"
sh tools/fetch_deps.sh

echo "== 2/6 build clean-room Cranelift ARM64 JIT (libdejit.a)"
if [ ! -f jit/target/aarch64-linux-android/release/libdejit.a ] || [ -n "$FORCE" ]; then
  (cd jit && cargo build --release --target aarch64-linux-android)
fi

echo "== 3/6 prepare DXVK Native D3D11 & compile built-in Vulkan shaders"
SRC=build/dxvk-src
if [ ! -f "$SRC/PREPARE_SHA256" ] || [ "$(cat "$SRC/PREPARE_SHA256")" != "$(sha256sum gfx/dxvk/prepare.py | cut -d' ' -f1)" ]; then
  git config --global --add safe.directory '*' 2>/dev/null || true
  python3 gfx/dxvk/prepare.py third_party/dxvk-native "$SRC"
  python3 gfx/dxvk/shaders.py "$SRC"
fi

echo "== 4/6 compile native Android libraries (arm64-v8a)"
W64_LAZY_JIT=1 sh tools/build_android_so.sh

echo "== 5/6 generate procedural launcher icons"
if [ ! -f android/app/src/main/res/mipmap-xxxhdpi/ic_launcher.png ]; then
  python3 tools/make_icon.py android/app/src/main/res
fi

echo "== 6/6 build & sign APK"
if [ -z "$DEADESTATE_KEYSTORE" ]; then
  KS="$ROOT/work/release.keystore"
  mkdir -p "$ROOT/work"
  if [ ! -f "$KS" ]; then
    keytool -genkeypair -v -keystore "$KS" -storepass android -keypass android \
      -alias deadestate -keyalg RSA -keysize 2048 -validity 10000 \
      -dname "CN=DeadEstateAndroid, O=LocalBuild" >/dev/null 2>&1
  fi
  export DEADESTATE_KEYSTORE="$KS" DEADESTATE_KEYSTORE_PASSWORD=android DEADESTATE_KEY_ALIAS=deadestate DEADESTATE_KEY_PASSWORD=android
fi
export DEADESTATE_LAZY_JIT=1
echo "sdk.dir=$SDK" > android/local.properties
(cd android && sh ./gradlew -q --no-daemon assembleRelease)
VER=$(grep -o 'versionName = "[^"]*"' android/app/build.gradle.kts | cut -d'"' -f2)
mkdir -p out
if [ "$MODE" = aot ]; then
  OUT="out/DeadEstate-Android-AOT-$VER.apk"
else
  OUT="out/DeadEstate-Android-Lazy-$VER.apk"
fi

# Release signing: same keystore as before, v2 + v3 requested (v1 off, v4 off), 16 KiB aligned
# uncompressed libs for 16 KiB-page devices. apksigner omits the v2 block on its own once
# minSdk >= 28 (v3 supersedes it; minSdk here is 29), so v3 is what the APK carries.
BT="$SDK/build-tools/35.0.0"
ALIGNED="out/.aligned-$VER.apk"
"$BT/zipalign" -P 16 -f 4 android/app/build/outputs/apk/release/app-release.apk "$ALIGNED" >/dev/null
"$BT/apksigner" sign \
  --ks "$DEADESTATE_KEYSTORE" --ks-pass "pass:$DEADESTATE_KEYSTORE_PASSWORD" \
  --ks-key-alias "$DEADESTATE_KEY_ALIAS" --key-pass "pass:$DEADESTATE_KEY_PASSWORD" \
  --v1-signing-enabled false --v2-signing-enabled true --v3-signing-enabled true \
  --v4-signing-enabled false --out "$OUT" "$ALIGNED"
rm -f "$ALIGNED" "$OUT.idsig"
"$BT/zipalign" -c -P 16 4 "$OUT" >/dev/null && echo "16 KiB alignment: OK"
# zipalign only sees the start offset of an *uncompressed* .so, and our libraries are compressed,
# so it cannot catch a 4 KiB-aligned ELF. Check the program headers of every library in the APK:
# a single 4 KiB-aligned PT_LOAD makes the APK unloadable on Android 15/16 16-KiB-page devices.
python3 tools/check_elf_16k.py "$OUT" || { echo "ERROR: 16 KiB ELF alignment failed (see above)" >&2; exit 1; }
ls -lh "$OUT"
sha256sum "$OUT"
echo "done. Install with: adb install -r $OUT"
