# libmain.so: Win64 runtime + clean-room Cranelift ARM64 JIT (libdejit.a) + Direct3D 11 bridge + DXVK,
# and libSDL3.so, for arm64-v8a. Built with tools/build_android_so.sh; results go to app/src/main/jniLibs.
cmake_minimum_required(VERSION 3.22)
project(deadestaterecomp C CXX)
set(ROOT ${CMAKE_CURRENT_SOURCE_DIR}/../..)
option(W64_LAZY_JIT "Clean-room on-device Cranelift ARM64 JIT (zero lifted game code)" ON)
set(DXVK_SOURCE "${ROOT}/build/dxvk-src" CACHE PATH "DXVK prepared by gfx/dxvk/prepare.py + shaders.py")
set(DE_JIT_LIB "${ROOT}/jit/target/aarch64-linux-android/release/libdejit.a" CACHE FILEPATH "Cranelift ARM64 static library for Lazy JIT")

# Android 15/16 devices with 16 KiB pages require every PT_LOAD of every shared library to be
# 16 KiB aligned (p_align >= 16384 and congruent offsets); a 4 KiB-aligned library fails to load
# with "empty/missing DT_HASH" / SIGSEGV. This must be a global linker option, not a per-target
# one: libmain.so had it, libSDL3.so (built by the SDL sub-project) did not.
set(HP_PAGE_LINK_FLAGS "-Wl,-z,max-page-size=16384")
set(CMAKE_SHARED_LINKER_FLAGS "${CMAKE_SHARED_LINKER_FLAGS} ${HP_PAGE_LINK_FLAGS}")
set(CMAKE_MODULE_LINKER_FLAGS "${CMAKE_MODULE_LINKER_FLAGS} ${HP_PAGE_LINK_FLAGS}")
set(CMAKE_EXE_LINKER_FLAGS    "${CMAKE_EXE_LINKER_FLAGS} ${HP_PAGE_LINK_FLAGS}")
add_link_options(${HP_PAGE_LINK_FLAGS})

# SDL3 (shared: SDLActivity loads libSDL3.so itself)
set(SDL_SHARED ON CACHE BOOL "" FORCE)
set(SDL_STATIC OFF CACHE BOOL "" FORCE)
set(SDL_TEST_LIBRARY OFF CACHE BOOL "" FORCE)
set(SDL_TESTS OFF CACHE BOOL "" FORCE)
set(SDL_EXAMPLES OFF CACHE BOOL "" FORCE)
add_subdirectory(${ROOT}/third_party/SDL3-3.2.12 sdl3)

# DXVK native 1.9.2b (d3d11 + dxgi), Android WSI
add_subdirectory(${ROOT}/gfx/dxvk dxvk)

file(GLOB RT_SOURCES CONFIGURE_DEPENDS ${ROOT}/runtime/src/*.c)
add_library(main SHARED ${CMAKE_CURRENT_SOURCE_DIR}/android_main.c ${RT_SOURCES} ${ROOT}/runtime/include/eh64.c
    ${ROOT}/gfx/hp_d3d11.cpp)
target_include_directories(main PRIVATE ${ROOT}/runtime/include ${ROOT}/runtime/src)
if(W64_LAZY_JIT)
  target_compile_definitions(main PRIVATE W64_LAZY_JIT=1)
endif()
# -fsigned-char: plain char is unsigned on arm64 but signed on x86-64.
target_compile_options(main PRIVATE $<$<COMPILE_LANGUAGE:C>:-O2 -g -fwrapv -fno-strict-aliasing -ffp-contract=off -fsigned-char -Wno-unused-function>
    $<$<COMPILE_LANGUAGE:CXX>:-O2 -std=c++17 -w>)
target_link_libraries(main PRIVATE SDL3::SDL3-shared hp_dxvk vulkan log android m)
if(W64_LAZY_JIT)
  target_link_libraries(main PRIVATE "${DE_JIT_LIB}" dl)
endif()
# (16 KiB page size is set globally above; kept per-target for clarity)
target_link_options(main PRIVATE ${HP_PAGE_LINK_FLAGS})
set_target_properties(main PROPERTIES LINKER_LANGUAGE CXX)
