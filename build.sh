#!/bin/sh
# Build the clean-room Android APK for Dead Estate in Docker (no PC files needed at build time):
#   ./build.sh --lazy                  prebuilt Lazy-JIT APK (on-device Cranelift JIT)
#   ./build.sh --aot <cache.bin>       self-build AOT APK: a harvested ARM64 code cache (exported
#                                      from the launcher) is baked into the assets; the Lazy JIT
#                                      stays the fallback for functions the cache lacks
# Optional env: JOBS=8, FORCE=1, IMAGE=deadestate-build,
#               DEADESTATE_KEYSTORE, DEADESTATE_KEYSTORE_PASSWORD, DEADESTATE_KEY_ALIAS, DEADESTATE_KEY_PASSWORD
set -e
ROOT=$(cd "$(dirname "$0")" && pwd)
IMAGE=${IMAGE:-deadestate-build}

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  echo "== building Docker image $IMAGE (first run only)"
  docker build -t "$IMAGE" "$ROOT/docker"
fi

exec docker run --rm \
  -v "$ROOT":/w \
  -w /w \
  -e JOBS="${JOBS:-$(nproc 2>/dev/null || echo 8)}" \
  -e FORCE="${FORCE:-}" \
  -e DEADESTATE_KEYSTORE="${DEADESTATE_KEYSTORE:-}" \
  -e DEADESTATE_KEYSTORE_PASSWORD="${DEADESTATE_KEYSTORE_PASSWORD:-}" \
  -e DEADESTATE_KEY_ALIAS="${DEADESTATE_KEY_ALIAS:-}" \
  -e DEADESTATE_KEY_PASSWORD="${DEADESTATE_KEY_PASSWORD:-}" \
  "$IMAGE" sh tools/build.sh "$@"
