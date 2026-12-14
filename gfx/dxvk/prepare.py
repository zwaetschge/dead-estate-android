"""Prepare the pinned zlib-licensed DXVK native 1.9.2b (d3d11 + dxgi) for
ARM64 Android and a headless Linux host.

  prepare.py <dxvk-native checkout> <output dir>

Generic ARM64/Android adaptations follow nfsu2-recompiled's
ports/dxvk_android/prepare.py (MIT); the Direct3D 11 parts are this project's.
Every patch asserts its anchor text, so a different DXVK revision fails loudly.
"""
import argparse, hashlib, pathlib, shutil, subprocess

PIN = "c8dc91fabd00cac11d697ccf07426e798393cd40"
ap = argparse.ArgumentParser()
ap.add_argument("source", type=pathlib.Path)
ap.add_argument("output", type=pathlib.Path)
args = ap.parse_args()
rev = subprocess.check_output(["git", "-C", str(args.source), "rev-parse", "HEAD"], text=True).strip()
if rev != PIN:
    raise SystemExit("Unexpected DXVK revision: " + rev)
if args.output.exists():
    shutil.rmtree(args.output)
args.output.mkdir(parents=True)
for d in ("src", "include"):
    shutil.copytree(args.source / d, args.output / d)
shutil.copy2(args.source / "LICENSE", args.output / "LICENSE")
here = pathlib.Path(__file__).parent
nfs = here / ".." / ".." / "third_party" / "dxvk_android_include"
for h in ("vulkan_android.h", "vulkan_xlib.h"):
    # Platform-surface headers matching the Vulkan core header dxvk-native vendors
    # (VK_HEADER_VERSION 182). They live in third_party/dxvk_android_include (gitignored);
    # a newer system header from libvulkan-dev does not compile against this core.
    src = nfs / h
    if not src.is_file():
        raise SystemExit(
            f"Missing {src}. Copy Khronos v182 platform headers (vulkan_android.h, "
            "vulkan_xlib.h) there, e.g. from a sibling port's third_party/dxvk_android_include/.")
    shutil.copy2(src, args.output / "include/vulkan" / h)


def replace(path, old, new, count=1):
    f = args.output / path
    t = f.read_text()
    if t.count(old) < 1:
        raise SystemExit(f"Patch mismatch: {path}: {old[:60]!r}")
    f.write_text(t.replace(old, new, count) if count else t.replace(old, new))


# ---- ARM64: no x86 intrinsics -------------------------------------------
replace("src/util/util_bit.h", "#pragma once", "#pragma once\n#include <cstdint>")
replace("src/util/util_bit.h", "#ifndef _MSC_VER", "#if defined(__i386__) || defined(__x86_64__)\n#ifndef _MSC_VER")
replace("src/util/util_bit.h", '#include "util_likely.h"', '#endif // x86 intrinsics\n#include "util_likely.h"')
replace("src/util/util_bit.h", "#elif defined(__GNUC__) || defined(__clang__)\n    uint32_t res;",
        "#elif defined(__aarch64__) || defined(__arm__)\n    return n ? __builtin_ctz(n) : 32;\n    #elif defined(__GNUC__) || defined(__clang__)\n    uint32_t res;")
replace("src/util/util_bit.h", "#if defined(__GNUC__) || defined(__clang__) || defined(_MSC_VER)", "#if defined(__i386__) || defined(__x86_64__)")
replace("src/util/sync/sync_spinlock.h", "_mm_pause();",
        '#if defined(__aarch64__) || defined(__arm__)\n        asm volatile("yield");\n#else\n        _mm_pause();\n#endif')
replace("src/util/util_vector.h", "    __m128 value = _mm_load_ps(a.data);",
        "#if defined(__aarch64__) || defined(__arm__)\n    for (unsigned i = 0; i < 4; ++i) result.data[i] = a.data[i] == a.data[i] ? a.data[i] : 0.0f;\n#else\n    __m128 value = _mm_load_ps(a.data);")
replace("src/util/util_vector.h", "    _mm_store_ps(result.data, value);", "    _mm_store_ps(result.data, value);\n#endif")

# ---- logging: everything through one host hook (logcat / runtime log) ----
replace("src/util/log/log.cpp", '#include "log.h"\n',
        '#include "log.h"\nextern "C" __attribute__((weak)) void hp_dxvk_log(int level, const char* line);\n')
replace("src/util/log/log.cpp", "        std::cerr << prefix << line << std::endl;\n",
        "        std::cerr << prefix << line << std::endl;\n        if (hp_dxvk_log) hp_dxvk_log(int(level), line.c_str());\n")

# ---- Android presents landscape images as SUBOPTIMAL every frame ----------
replace("src/d3d11/d3d11_swapchain.cpp",
        "    if (status != VK_SUCCESS)\n      RecreateSwapChain(m_vsync);",
        "    if (status != VK_SUCCESS && status != VK_SUBOPTIMAL_KHR)\n      RecreateSwapChain(m_vsync);")

# ---- d3d11 and dxgi live in one library here: one logger instance ---------
replace("src/dxgi/dxgi_main.cpp", '  Logger Logger::s_instance("dxgi.log");\n', '  // logger instance: see d3d11_main.cpp (single library)\n')

# DXVK caps allocations at 80% of the reported heap on unified-memory devices.
# That presumes a real heap size; lavapipe (host tests) reports a fixed 2 GB,
# less than the game uses for one track. HP_DXVK_NO_HEAP_BUDGET=1 lifts the cap.
replace("src/dxvk/dxvk_memory.cpp",
        "        m_memHeaps[i].budget = (8 * m_memProps.memoryHeaps[i].size) / 10;",
        "        m_memHeaps[i].budget = env::getEnvVar(\"HP_DXVK_NO_HEAP_BUDGET\").empty() ? (8 * m_memProps.memoryHeaps[i].size) / 10 : 0;")

# Qualcomm's proprietary driver (seen on Adreno 830, driver 512.800.72): a fragment
# shader that declares the SignedZeroInfNanPreserve execution mode
# (VK_KHR_shader_float_controls) reads gl_FragCoord as (0,0). Every full-screen
# pass of the engine derives its texture coordinates from SV_Position, so the
# whole post-processing chain collapsed to one texel. d3d11.floatControls
# therefore defaults to off on that driver (a dxvk.conf entry still overrides).
replace("src/d3d11/d3d11_options.cpp",
        "    this->floatControls         = config.getOption<bool>(\"d3d11.floatControls\", true);",
        "    this->floatControls         = config.getOption<bool>(\"d3d11.floatControls\",\n"
        "      devInfo.khrDeviceDriverProperties.driverID != VK_DRIVER_ID_QUALCOMM_PROPRIETARY_KHR);")
# ---- implicit flush at render-target changes under the bridge's control ----------
replace("src/d3d11/d3d11_context_imm.cpp", '          ID3D11DepthStencilView*           pDepthStencilView) {\n    FlushImplicit(TRUE);\n    \n    D3D11DeviceContext::OMSetRenderTargets(', '          ID3D11DepthStencilView*           pDepthStencilView) {\n    if (int m = hp_rp_mode()) { if (m == 2) Flush(); else TmBarrier(); } else if (hp_rt_change_flush()) FlushImplicit(TRUE);\n    \n    D3D11DeviceContext::OMSetRenderTargets(')
replace("src/d3d11/d3d11_context_imm.cpp", '    const UINT*                             pUAVInitialCounts) {\n    FlushImplicit(TRUE);\n\n    D3D11DeviceContext::OMSetRenderTargetsAndUnorderedAccessViews(', '    const UINT*                             pUAVInitialCounts) {\n    if (int m = hp_rp_mode()) { if (m == 2) Flush(); else TmBarrier(); } else if (hp_rt_change_flush()) FlushImplicit(TRUE);\n\n    D3D11DeviceContext::OMSetRenderTargetsAndUnorderedAccessViews(')
replace("src/d3d11/d3d11_context_imm.cpp", 'namespace dxvk {\n  \n  D3D11ImmediateContext::D3D11ImmediateContext(', '// tm: the bridge places the submission boundaries between render passes itself (rp_split\n// in gfx/d3d11_bridge.cpp), because on Adreno a boundary between certain passes decides\n// whether a frame comes out right. DXVK\'s timer-driven flush at a render-target change\n// would add one wherever 750 us happen to have passed. g_hp_dxvk_implicit_flush = 0 turns\n// that one off (the other implicit flushes -- query polls, busy resources -- stay);\n// HP_DXVK_IMPLICIT_FLUSH sets it, the bridge chooses the default.\nextern "C" { int g_hp_dxvk_implicit_flush = -1; int hp_rp_mode(void); }\nstatic inline bool hp_rt_change_flush() {\n  if (g_hp_dxvk_implicit_flush < 0) {\n    const char* e = getenv("HP_DXVK_IMPLICIT_FLUSH");\n    g_hp_dxvk_implicit_flush = e && *e ? atoi(e) : 1;\n  }\n  return g_hp_dxvk_implicit_flush != 0;\n}\n\nnamespace dxvk {\n  \n  D3D11ImmediateContext::D3D11ImmediateContext(')
replace("src/d3d11/d3d11_context_imm.cpp", '#include "d3d11_cmdlist.h"', '#include <cstdlib>\n#include "d3d11_cmdlist.h"')

# ---- Command buffers in flight ---------------------------------------------
# The bridge splits render passes with a Flush (one submission each) where Adreno needs it
# (gfx/d3d11_bridge.cpp, rp_split): ~40 submissions per frame in a race. DXVK 1.9 lets only
# 18 command buffers be submitted-but-unfinished; beyond that the CS thread waits for the
# GPU, so the next frame could not be recorded while the GPU drew this one and CPU and GPU
# ran one after the other (frame time = CPU + GPU, "in Present" ~ GPU time). 96 covers
# about two frames; the frame latency limit (3 frames) still bounds how far ahead the CPU runs.
replace("src/dxvk/dxvk_limits.h", "    MaxNumQueuedCommandBuffers  =    18,", "    MaxNumQueuedCommandBuffers  =    96,")

# ---- Render-pass split without a submission (TM_RP_BARRIER) --------------------
# The bridge's Adreno render-pass splits (rp_split) were Flushes: ~40 submissions per frame,
# costing CPU time and about a third of the GPU time. hp_dxvk_barrier() ends the render
# pass and records a full memory barrier instead, in the same command buffer.
replace("src/dxvk/dxvk_context.h", "    void flushCommandList();\n",
        "    void flushCommandList();\n\n    /** tm: end the render pass, full memory barrier (render-pass split without a submission) */\n    void tmFullBarrier();\n")
replace("src/dxvk/dxvk_context.cpp", "  void DxvkContext::beginQuery(const Rc<DxvkGpuQuery>& query) {",
        "  void DxvkContext::tmFullBarrier() {\n"
        "    this->spillRenderPass(true);\n"
        "    m_execBarriers.recordCommands(m_cmd);\n"
        "    this->emitMemoryBarrier(0,\n"
        "      VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, VK_ACCESS_MEMORY_WRITE_BIT,\n"
        "      VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, VK_ACCESS_MEMORY_READ_BIT | VK_ACCESS_MEMORY_WRITE_BIT);\n"
        "  }\n\n\n"
        "  void DxvkContext::beginQuery(const Rc<DxvkGpuQuery>& query) {")
replace("src/d3d11/d3d11_context_imm.h", "    void STDMETHODCALLTYPE Flush();\n",
        "    void STDMETHODCALLTYPE Flush();\n\n    void TmBarrier();\n")
replace("src/d3d11/d3d11_context_imm.cpp", "  void STDMETHODCALLTYPE D3D11ImmediateContext::Flush() {",
        "  void D3D11ImmediateContext::TmBarrier() {\n"
        "    D3D10DeviceLock lock = LockContext();\n"
        "    EmitCs([] (DxvkContext* ctx) { ctx->tmFullBarrier(); });\n"
        "  }\n\n\n"
        "  void STDMETHODCALLTYPE D3D11ImmediateContext::Flush() {")
f = args.output / "src/d3d11/d3d11_context_imm.cpp"
f.write_text(f.read_text() + '\n// tm: called by the bridge (gfx/d3d11_bridge.cpp, rp_split)\n'
             'extern "C" void hp_dxvk_barrier(ID3D11DeviceContext* c) {\n'
             '  if (c->GetType() == D3D11_DEVICE_CONTEXT_IMMEDIATE) static_cast<dxvk::D3D11ImmediateContext*>(c)->TmBarrier();\n'
             '  else c->Flush();\n'
             '}\n')

# ---- Feature levels on smaller Adreno GPUs --------------------------------
# DXVK 1.9 asks for a set of Vulkan features per D3D feature level and offers the highest
# level whose set the GPU has. The Adreno 710 driver of the iPlay60 mini Turbo (driver
# 0615.84) lacks some of the 9_3..11_0 ones, so the game got level 9_2, took its low-end
# render path and crashed in it (0x007D1F40). Trackmania does not use stream output,
# multiple viewports or the other "nice to have" features below, so they are enabled when
# present and no longer decide the level. GPUs that have them all (Odin3, Adreno 830)
# behave exactly as before. The ones a GPU lacks are logged once.
D = "src/d3d11/d3d11_device.cpp"
import re
for feat in ("independentBlend", "multiViewport", "shaderImageGatherExtended", "dualSrcBlend", "imageCubeArray",
             "drawIndirectFirstInstance", "fragmentStoresAndAtomics", "multiDrawIndirect", "tessellationShader"):
    m = re.search(r"\n( +enabled\.core\.features\.%s +)= VK_TRUE;" % feat, (args.output / D).read_text())
    if not m:
        raise SystemExit("Patch mismatch: %s: %s" % (D, feat))
    replace(D, m.group(1) + "= VK_TRUE;", m.group(1) + "= supported.core.features.%s;" % feat)
replace(D, "      enabled.extTransformFeedback.transformFeedback              = VK_TRUE;\n      enabled.extTransformFeedback.geometryStreams                = VK_TRUE;",
        "      enabled.extTransformFeedback.transformFeedback              = supported.extTransformFeedback.transformFeedback;\n"
        "      enabled.extTransformFeedback.geometryStreams                = supported.extTransformFeedback.geometryStreams;")
replace(D, "      enabled.core.features.vertexPipelineStoresAndAtomics        = VK_TRUE;\n    }\n    \n    return enabled;",
        "      enabled.core.features.vertexPipelineStoresAndAtomics        = VK_TRUE;\n    }\n    \n"
        "    static bool tmLogged = false;\n"
        "    if (!tmLogged && featureLevel >= D3D_FEATURE_LEVEL_11_0) {\n"
        "      tmLogged = true;\n"
        "      std::string m;\n"
        "      const auto& f = supported.core.features;\n"
        "      if (!f.independentBlend) m += \" independentBlend\";\n"
        "      if (!f.multiViewport) m += \" multiViewport\";\n"
        "      if (!f.shaderImageGatherExtended) m += \" shaderImageGatherExtended\";\n"
        "      if (!f.dualSrcBlend) m += \" dualSrcBlend\";\n"
        "      if (!f.imageCubeArray) m += \" imageCubeArray\";\n"
        "      if (!f.drawIndirectFirstInstance) m += \" drawIndirectFirstInstance\";\n"
        "      if (!f.fragmentStoresAndAtomics) m += \" fragmentStoresAndAtomics\";\n"
        "      if (!f.multiDrawIndirect) m += \" multiDrawIndirect\";\n"
        "      if (!f.tessellationShader) m += \" tessellationShader\";\n"
        "      if (!supported.extTransformFeedback.transformFeedback) m += \" transformFeedback\";\n"
        "      if (!m.empty()) Logger::warn(str::format(\"tm: GPU lacks optional features:\", m));\n"
        "    }\n"
        "    return enabled;")

# ---- Mali/Valhall: request only the device features the GPU really has -----------------------
# DXVK 1.9 asks for depthClamp, fillModeNonSolid, shaderClipDistance, shaderCullDistance and
# textureCompressionBC unconditionally from feature level 9_1 on, and for geometryShader at the
# top. Mali-G52/G57/G76 (e.g. MediaTek Dimensity 6080) have none of depthClamp, fillModeNonSolid,
# shaderCullDistance or BC texture compression, so adapter->checkFeatureSupport() failed for
# EVERY feature level, DXVK threw DxvkError and the app died before the first frame
# (GitHub issue #1: "crashes upon startup on a Mali g57"). Requesting each feature only when the
# adapter reports it keeps vkCreateDevice succeeding; the missing ones are logged once. Adreno,
# Turnip and lavapipe support them all, so their behaviour is unchanged.
replace(D, "    enabled.core.features.geometryShader                          = VK_TRUE;",
        "    // Mali has no geometry stage requirement here (Valhall has GS, older Utgard does not).\n"
        "    enabled.core.features.geometryShader                          = supported.core.features.geometryShader;")
for feat in ("depthClamp", "depthBiasClamp", "fillModeNonSolid", "sampleRateShading",
             "shaderClipDistance", "shaderCullDistance", "textureCompressionBC"):
    m = re.search(r"\n( +enabled\.core\.features\.%s +)= VK_TRUE;" % feat, (args.output / D).read_text())
    if not m:
        raise SystemExit("Patch mismatch: %s: %s" % (D, feat))
    replace(D, m.group(1) + "= VK_TRUE;", m.group(1) + "= supported.core.features.%s;" % feat)
replace(D, '      if (!supported.extTransformFeedback.transformFeedback) m += " transformFeedback";',
        '      if (!supported.extTransformFeedback.transformFeedback) m += " transformFeedback";\n'
        '      if (!f.depthClamp) m += " depthClamp";\n'
        '      if (!f.fillModeNonSolid) m += " fillModeNonSolid";\n'
        '      if (!f.shaderClipDistance) m += " shaderClipDistance";\n'
        '      if (!f.shaderCullDistance) m += " shaderCullDistance";\n'
        '      if (!f.textureCompressionBC) m += " textureCompressionBC";\n'
        '      if (!f.geometryShader) m += " geometryShader";')

# ---- House Party: Win32 waitable objects through the recompiled runtime ---------------------
# DXVK native has no Win32 events, so the frame latency waitable object (Unity's flip-model
# swap chain asks for one) threw, and ID3D11DeviceContext3::Flush1 never signalled its event.
# The runtime provides them as guest handles (runtime/src/k32_sync.c, hp_dxvk_* hooks).
HOOKS = ('#include <cstdint>\n'
         'extern "C" void* hp_dxvk_sem_create(uint32_t initial, uint32_t max);\n'
         'extern "C" void hp_dxvk_sem_release(void* h);\n'
         'extern "C" void hp_dxvk_event_set(void* h);\n'
         'extern "C" void hp_dxvk_handle_close(void* h);\n')
SW = "src/d3d11/d3d11_swapchain.cpp"
replace(SW, '#include "d3d11_swapchain.h"\n', '#include "d3d11_swapchain.h"\n' + HOOKS, 1)
replace(SW, '      throw DxvkError("DXGI_SWAP_CHAIN_FLAG_FRAME_LATENCY_WAITABLE_OBJECT not supported on this platform.");',
        '      if (const char* hpMin = getenv("HP_FRAME_LATENCY")) m_frameLatency = std::max<uint32_t>(m_frameLatency, uint32_t(std::atoi(hpMin)));\n'
        '      m_frameLatencyEvent = hp_dxvk_sem_create(m_frameLatency ? m_frameLatency : 1, 16);')
replace(SW, '  void D3D11SwapChain::DestroyFrameLatencyEvent() {\n#ifndef DXVK_NATIVE\n    CloseHandle(m_frameLatencyEvent);\n#endif',
        '  void D3D11SwapChain::DestroyFrameLatencyEvent() {\n#ifndef DXVK_NATIVE\n    CloseHandle(m_frameLatencyEvent);\n#else\n'
        '    if (m_frameLatencyEvent) hp_dxvk_handle_close(m_frameLatencyEvent);\n#endif')
replace(SW, '        ReleaseSemaphore(cFrameLatencyEvent, 1, nullptr);\n      });\n    }\n#endif',
        '        ReleaseSemaphore(cFrameLatencyEvent, 1, nullptr);\n      });\n    }\n#else\n'
        '    if (m_frameLatencyEvent) {\n'
        '      m_frameLatencySignal->setCallback(m_frameId, [cFrameLatencyEvent = m_frameLatencyEvent] () {\n'
        '        hp_dxvk_sem_release(cFrameLatencyEvent);\n'
        '      });\n'
        '    }\n#endif')
CI = "src/d3d11/d3d11_context_imm.cpp"
replace(CI, '#include <cstdlib>\n', '#include <cstdlib>\n' + HOOKS, 1)
replace(CI, '  void D3D11ImmediateContext::SignalEvent(HANDLE hEvent) {\n#ifndef DXVK_NATIVE',
        '  void D3D11ImmediateContext::SignalEvent(HANDLE hEvent) {\n#ifdef DXVK_NATIVE\n#define SetEvent(h) hp_dxvk_event_set(h)\n#endif\n#if 1')

# ---- HP_DXVK_ADRENO_SIM=1: a desktop GPU reports what the Adreno 730 lacks ----------------
# Host test aid (lavapipe): without these the game takes other paths than on the device.
AD = "src/dxvk/dxvk_adapter.cpp"
replace(AD, "    m_deviceExtensions = DxvkNameSet::enumDeviceExtensions(m_vki, m_handle);",
        "    m_deviceExtensions = DxvkNameSet::enumDeviceExtensions(m_vki, m_handle);\n"
        "    if (!env::getEnvVar(\"HP_DXVK_ADRENO_SIM\").empty()) {\n"
        "      DxvkExt a = { VK_EXT_SHADER_VIEWPORT_INDEX_LAYER_EXTENSION_NAME, DxvkExtMode::Optional };\n"
        "      DxvkExt b = { VK_EXT_DEPTH_CLIP_ENABLE_EXTENSION_NAME, DxvkExtMode::Optional };\n"
        "      DxvkExt c = { VK_EXT_4444_FORMATS_EXTENSION_NAME, DxvkExtMode::Optional };\n"
        "      m_deviceExtensions.disableExtension(a); m_deviceExtensions.disableExtension(b); m_deviceExtensions.disableExtension(c);\n"
        "    }")
replace(AD, "    this->queryDeviceFeatures();\n    this->queryDeviceQueues();",
        "    this->queryDeviceFeatures();\n"
        "    if (!env::getEnvVar(\"HP_DXVK_ADRENO_SIM\").empty()) {\n"
        "      auto& f = m_deviceFeatures.core.features;\n"
        "      f.multiViewport = VK_FALSE; f.shaderFloat64 = VK_FALSE; f.shaderInt64 = VK_FALSE;\n"
        "      Logger::warn(\"HP_DXVK_ADRENO_SIM: no multiViewport, float64/int64, viewport index layer, depth clip enable, 4444\");\n"
        "    }\n"
        "    this->queryDeviceQueues();")

# ---- HP_DXVK_EDS=0: without VK_EXT_extended_dynamic_state (dynamic vertex strides) -----------
# A debugging switch: some Qualcomm drivers are reported to fetch vertices with wrong dynamic
# strides. It was not the cause of the Tab S8 mosaic (odd swap chain height, HouseActivity).
replace(AD, "    this->queryDeviceFeatures();\n    if (!env::getEnvVar(\"HP_DXVK_ADRENO_SIM\").empty()) {",
        "    {\n"
        "      std::string eds = env::getEnvVar(\"HP_DXVK_EDS\");\n"
                "      if (eds == \"0\") {\n"
        "        DxvkExt e = { VK_EXT_EXTENDED_DYNAMIC_STATE_EXTENSION_NAME, DxvkExtMode::Optional };\n"
        "        m_deviceExtensions.disableExtension(e);\n"
        "        Logger::info(\"VK_EXT_extended_dynamic_state disabled (HP_DXVK_EDS=0)\");\n"
        "      }\n"
        "    }\n"
        "    this->queryDeviceFeatures();\n    if (!env::getEnvVar(\"HP_DXVK_ADRENO_SIM\").empty()) {")

# ---- free empty memory chunks ----------------------------------------------------------------
# DXVK 1.9 never returns a 128 MB chunk to the driver once allocated, so loading peaks (staging
# buffers for texture uploads) stay resident: House Party's menu held 2.8 GB of GPU memory for
# 1.25 GB in use, and Android killed the game while it loaded the house on an 8 GB tablet.
# Empty chunks are freed now, keeping one spare per memory type.
MH = "src/dxvk/dxvk_memory.h"
replace(MH, "    void free(\n            VkDeviceSize  offset,\n            VkDeviceSize  length);\n    \n  private:\n    \n    struct FreeSlice {",
        "    void free(\n            VkDeviceSize  offset,\n            VkDeviceSize  length);\n\n"
        "    /** hp: true when nothing in the chunk is allocated */\n"
        "    bool isEmpty() const {\n"
        "      return m_freeList.size() == 1 && m_freeList[0].offset == 0 && m_freeList[0].length == m_memory.memSize;\n"
        "    }\n    \n  private:\n    \n    struct FreeSlice {")
MC = "src/dxvk/dxvk_memory.cpp"
replace(MC, "          VkDeviceSize          length) {\n    chunk->free(offset, length);\n  }",
        "          VkDeviceSize          length) {\n    chunk->free(offset, length);\n\n"
        "    if (chunk->isEmpty()) {\n"
        "      uint32_t empty = 0;\n"
        "      for (const auto& c : type->chunks)\n"
        "        empty += c->isEmpty() ? 1 : 0;\n"
        "      if (empty > 1) {\n"
        "        for (auto i = type->chunks.begin(); i != type->chunks.end(); i++) {\n"
        "          if (i->ptr() == chunk) { type->chunks.erase(i); break; }   // the destructor frees the device memory\n"
        "        }\n"
        "      }\n"
        "    }\n  }")

# ---- HP_MEMLOG: device memory allocations (sizes, memory type, heap totals) ---------------------
replace(MC, "namespace dxvk {\n", "namespace dxvk {\n\n"
        "  // hp: HP_MEMLOG=1 logs device memory allocations of 8 MB and more and every 64 MB step of a heap\n"
        "  static void hpMemLog(const char* op, uint32_t typeId, VkDeviceSize size, bool dedicated, VkDeviceSize heapTotal) {\n"
        "    static int on = -1;\n"
        "    if (on < 0) on = env::getEnvVar(\"HP_MEMLOG\").empty() ? 0 : 1;\n"
        "    static VkDeviceSize lastStep = 0;\n"
        "    VkDeviceSize step = heapTotal >> 26;\n"
        "    if (!on || (size < (8u << 20) && step == lastStep)) return;\n"
        "    lastStep = step;\n"
        "    Logger::warn(str::format(\"hp mem \", op, \" type \", typeId, dedicated ? \" dedicated \" : \" \", size >> 10, \" KB, heap now \", heapTotal >> 20, \" MB\"));\n"
        "  }\n", 1)
replace(MC, "    type->heap->stats.memoryAllocated += size;\n    m_device->adapter()->notifyHeapMemoryAlloc(type->heapId, size);\n",
        "    type->heap->stats.memoryAllocated += size;\n    m_device->adapter()->notifyHeapMemoryAlloc(type->heapId, size);\n"
        "    hpMemLog(\"alloc\", type->memTypeId, size, dedAllocInfo != nullptr, type->heap->stats.memoryAllocated);\n")
replace(MC, "    type->heap->stats.memoryAllocated -= memory.memSize;\n    m_device->adapter()->notifyHeapMemoryFree(type->heapId, memory.memSize);\n",
        "    type->heap->stats.memoryAllocated -= memory.memSize;\n    m_device->adapter()->notifyHeapMemoryFree(type->heapId, memory.memSize);\n"
        "    hpMemLog(\"free\", type->memTypeId, memory.memSize, false, type->heap->stats.memoryAllocated);\n")

# ---- smaller memory chunks ----------------------------------------------------------------------
# 128 MB chunks per memory type (and per priority) cost hundreds of MB on a phone where GPU memory
# is system memory: a D3D11 device that Unity only creates to probe the GPU held 768 MB. Chunks
# are 32 MB now (HP_DXVK_CHUNK_MB overrides); bigger allocations get their own device memory.
replace(MC, "#include \"dxvk_device.h\"\n", "#include <cstdlib>\n\n#include \"dxvk_device.h\"\n", 1)
replace(MC, "    // Default to a chunk size of 128 MiB\n    VkDeviceSize chunkSize = 128 << 20;\n",
        "    // hp: 32 MiB chunks (HP_DXVK_CHUNK_MB)\n    VkDeviceSize chunkSize = 32 << 20;\n"
        "    std::string hpChunk = env::getEnvVar(\"HP_DXVK_CHUNK_MB\");\n"
        "    if (!hpChunk.empty() && std::atoi(hpChunk.c_str()) > 0)\n"
        "      chunkSize = VkDeviceSize(std::atoi(hpChunk.c_str())) << 20;\n")
replace(MC, "  DxvkMemoryAllocator::~DxvkMemoryAllocator() {\n    \n  }",
        "  DxvkMemoryAllocator::~DxvkMemoryAllocator() {\n"
        "    if (!env::getEnvVar(\"HP_MEMLOG\").empty())\n"
        "      Logger::warn(\"hp mem allocator destroyed\");\n  }")

# Device-local resources of a quarter chunk and more get their own device memory: freed render
# targets and shadow maps would otherwise leave holes in the chunks that smaller allocations rarely
# fill. Host-visible memory (staging, dynamic buffers - short-lived, every frame) stays in chunks:
# a vkAllocateMemory per upload cost ~5 % of the main thread on Adreno (kgsl ioctls).
replace(MC, "    if (size >= type->chunkSize || dedAllocInfo) {\n      DxvkDeviceMemory devMem = this->tryAllocDeviceMemory(",
        "    if (size >= (isDeviceLocal && !(flags & VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT) ? type->chunkSize / 4 : type->chunkSize) || dedAllocInfo) {\n      DxvkDeviceMemory devMem = this->tryAllocDeviceMemory(")

# ---- GetFrameStatistics: a real SyncQPCTime ------------------------------------------------------
# DXVK native fills SyncQPCTime only on Windows. Unity derives its unscaled clock from it: with the
# caller's uninitialised stack value Time.unscaledTime froze (43080.6 s) and unscaledDeltaTime sat at
# its 1e-5 minimum, so every UI pop-in animation (settings, dialogue, game menu) stayed at ~0 scale.
# The guest's QueryPerformanceCounter clock (runtime) is used now; the refresh counts follow the
# present count (one refresh per present).
DS = "src/dxgi/dxgi_swapchain.cpp"
replace(DS, '#include "dxgi_swapchain.h"\n', '#include "dxgi_swapchain.h"\n\nextern "C" uint64_t w64_qpc(void);\n', 1)
replace(DS, "    pStats->PresentRefreshCount = 0;\n    pStats->SyncRefreshCount = 0;\n#ifdef _WIN32\n    QueryPerformanceCounter(&pStats->SyncQPCTime);\n#endif\n",
        "    pStats->PresentRefreshCount = m_presentCount;\n    pStats->SyncRefreshCount = m_presentCount;\n#ifdef _WIN32\n    QueryPerformanceCounter(&pStats->SyncQPCTime);\n#else\n"
        "    pStats->SyncQPCTime.QuadPart = int64_t(w64_qpc());\n#endif\n")

# ---- SetMaximumFrameLatency on the waitable object --------------------------------------------
# DXVK native raised the waitable semaphore only on Windows: when Unity asked for 2 queued frames
# after creating the swap chain the guest still waited for every frame to be presented before
# starting the next (CPU and GPU each ~30 % busy on the Odin 3). The runtime semaphore is raised
# now; HP_FRAME_LATENCY sets a minimum.
replace(SW, "#ifdef _WIN32\n    if (m_frameLatencyEvent) {\n      // Windows DXGI does not seem to handle the case where the new maximum\n",
        "    if (const char* hpMin = getenv(\"HP_FRAME_LATENCY\"))\n      MaxLatency = std::max<UINT>(MaxLatency, UINT(std::atoi(hpMin)));\n"
        "    Logger::warn(str::format(\"hp: SetMaximumFrameLatency \", MaxLatency, \" (was \", m_frameLatency, \")\"));\n"
        "#ifndef _WIN32\n    if (m_frameLatencyEvent && MaxLatency > m_frameLatency) {\n"
        "      for (UINT i = m_frameLatency; i < MaxLatency; i++)\n        hp_dxvk_sem_release(m_frameLatencyEvent);\n    }\n#endif\n"
        "#ifdef _WIN32\n    if (m_frameLatencyEvent) {\n      // Windows DXGI does not seem to handle the case where the new maximum\n")

# ---- Android background/resume: recreate VkSurfaceKHR when ANativeWindow changes ----------------
# On Android, leaving the app destroys the ANativeWindow and returning provides a new one. DXVK 1.9
# only recreates m_surface when vkGetPhysicalDeviceSurfaceCapabilitiesKHR returns SURFACE_LOST,
# which Adreno does not reliably return before vkCreateSwapchainKHR fails (killing Unity on resume).
PH = "src/vulkan/vulkan_presenter.h"
PC = "src/vulkan/vulkan_presenter.cpp"
replace(PH, "    bool hasSwapChain() const {\n      return m_swapchain;\n    }\n",
        "    bool hasSwapChain() const {\n      return m_swapchain;\n    }\n\n"
        "    bool surfaceStale() const;\n")
replace(PH, "    uint32_t m_imageIndex = 0;\n",
        "    uint64_t m_surfaceGen = 0;\n    uint32_t m_imageIndex = 0;\n")
replace(PC, '#include "../wsi/wsi_presenter.h"\n',
        '#include "../wsi/wsi_presenter.h"\n\n'
        'extern "C" __attribute__((weak)) uint64_t hp_wsi_surface_gen(void);\n')
replace(PC, "  PresenterInfo Presenter::info() const {\n",
        "  bool Presenter::surfaceStale() const {\n"
        "    return hp_wsi_surface_gen && m_surfaceGen != hp_wsi_surface_gen();\n"
        "  }\n\n"
        "  PresenterInfo Presenter::info() const {\n")
replace(PC, "    if (m_swapchain)\n      destroySwapchain();\n",
        "    if (m_swapchain)\n      destroySwapchain();\n\n"
        "#ifdef __ANDROID__\n"
        "    if (m_surface)\n"
        "      destroySurface();\n"
        "    {\n"
        "      VkResult sr = createSurface();\n"
        "      if (sr != VK_SUCCESS) {\n"
        "        m_info.imageCount = 0;\n"
        "        m_info.format     = { VK_FORMAT_UNDEFINED, VK_COLOR_SPACE_SRGB_NONLINEAR_KHR };\n"
        "        return sr == VK_ERROR_SURFACE_LOST_KHR ? VK_SUCCESS : sr;\n"
        "      }\n"
        "      if (hp_wsi_surface_gen)\n"
        "        m_surfaceGen = hp_wsi_surface_gen();\n"
        "    }\n"
        "#endif\n")
replace(PC, "    if ((status = m_vkd->vkCreateSwapchainKHR(m_vkd->device(),\n        &swapInfo, nullptr, &m_swapchain)) != VK_SUCCESS)\n      return status;\n",
        "    if ((status = m_vkd->vkCreateSwapchainKHR(m_vkd->device(),\n        &swapInfo, nullptr, &m_swapchain)) != VK_SUCCESS) {\n"
        "#ifdef __ANDROID__\n"
        "      if (status == VK_ERROR_SURFACE_LOST_KHR || status == VK_ERROR_NATIVE_WINDOW_IN_USE_KHR) {\n"
        "        m_info.imageCount = 0;\n"
        "        m_info.format     = { VK_FORMAT_UNDEFINED, VK_COLOR_SPACE_SRGB_NONLINEAR_KHR };\n"
        "        return VK_SUCCESS;\n"
        "      }\n"
        "#endif\n"
        "      return status;\n"
        "    }\n")
replace(SW, "    if (status != VK_SUCCESS && status != VK_SUBOPTIMAL_KHR)\n      RecreateSwapChain(m_vsync);",
        "    if ((status != VK_SUCCESS && status != VK_SUBOPTIMAL_KHR) || !m_presenter->hasSwapChain() || m_presenter->surfaceStale())\n      RecreateSwapChain(m_vsync);")

CH = "src/d3d11/d3d11_context_imm.h"
replace(CH, '#ifndef DXVK_NATIVE\n#include "../util/sync/sync_signal.h"\n#endif', '#include "../util/sync/sync_signal.h"')
replace(CH, '#ifndef DXVK_NATIVE\n    Rc<sync::CallbackFence> m_eventSignal;\n#endif', '    Rc<sync::CallbackFence> m_eventSignal;')

# ---- HP_STUTTER: lightweight pipeline compile timing hook (no-op when HP_STUTTER unset) --------
for _pf, _is_c in (("src/dxvk/dxvk_graphics.cpp", "0"), ("src/dxvk/dxvk_compute.cpp", "1")):
    replace(_pf, "namespace dxvk {\n", 'extern "C" __attribute__((weak)) void hp_stutter_add_pipe(int is_compute, uint64_t us);\n\nnamespace dxvk {\n', 1)
    replace(_pf,
            "    // Time pipeline compilation for debugging purposes\n"
            "    dxvk::high_resolution_clock::time_point t0, t1;\n\n"
            "    if (Logger::logLevel() <= LogLevel::Debug)\n"
            "      t0 = dxvk::high_resolution_clock::now();\n",
            "    // Time pipeline compilation for debugging purposes\n"
            "    dxvk::high_resolution_clock::time_point t0 = dxvk::high_resolution_clock::now(), t1;\n", 1)
    replace(_pf,
            "    if (Logger::logLevel() <= LogLevel::Debug) {\n"
            "      t1 = dxvk::high_resolution_clock::now();\n",
            "    t1 = dxvk::high_resolution_clock::now();\n"
            "    if (hp_stutter_add_pipe) {\n"
            "      auto us = std::chrono::duration_cast<std::chrono::microseconds>(t1 - t0).count();\n"
            f"      hp_stutter_add_pipe({_is_c}, uint64_t(us > 0 ? us : 0));\n"
            "    }\n"
            "    if (Logger::logLevel() <= LogLevel::Debug) {\n", 1)

# ---- Persistent Vulkan pipeline cache (VkPipelineCache -> vk_pipeline.cache) --------------------
# DXVK 1.9 creates an empty VkPipelineCache every launch and never persists Adreno's compiled
# binary shaders to disk, so every launch recompiles all SPIR-V pipelines from scratch.
PCH = "src/dxvk/dxvk_pipecache.h"
PCC = "src/dxvk/dxvk_pipecache.cpp"
replace(PCH,
        "#include <fstream>\n",
        "#include <fstream>\n#include <mutex>\n")
replace(PCH,
        "    VkPipelineCache handle() const {\n      return m_handle;\n    }\n",
        "    VkPipelineCache handle() const {\n      return m_handle;\n    }\n\n"
        "    void noteCompiled();\n"
        "    void saveToDisk();\n")
replace(PCH,
        "    Rc<vk::DeviceFn>        m_vkd;\n    VkPipelineCache         m_handle;\n",
        "    Rc<vk::DeviceFn>        m_vkd;\n    VkPipelineCache         m_handle;\n"
        "    std::string             m_path;\n"
        "    std::mutex              m_saveMu;\n"
        "    std::atomic<uint32_t>   m_dirty{0};\n"
        "    std::atomic<bool>       m_anyCompiled{false};\n"
        "    std::atomic<int64_t>    m_lastSaveMs{0};\n"
        "    std::atomic<bool>       m_saving{false};\n")
replace(PCC,
        '#include "dxvk_pipecache.h"\n\nnamespace dxvk {',
        '#include "dxvk_pipecache.h"\n'
        '#include <cstdio>\n#include <mutex>\n#include <thread>\n#include <vector>\n\n'
        'namespace dxvk {\n'
        '  static std::mutex g_hpPipeCacheMu;\n'
        '  static DxvkPipelineCache* g_hpPipeCache = nullptr;\n'
        '}\n'
        'extern "C" void hp_dxvk_save_pipeline_cache(void) {\n'
        '  std::lock_guard<std::mutex> l(dxvk::g_hpPipeCacheMu);\n'
        '  if (dxvk::g_hpPipeCache) dxvk::g_hpPipeCache->saveToDisk();\n'
        '}\n\n'
        'namespace dxvk {')
replace(PCC,
        "    info.initialDataSize  = 0;\n    info.pInitialData     = nullptr;\n    \n"
        "    if (m_vkd->vkCreatePipelineCache(m_vkd->device(),\n        &info, nullptr, &m_handle) != VK_SUCCESS)\n"
        "      throw DxvkError(\"DxvkPipelineCache: Failed to create cache\");\n  }",
        "    std::vector<char> blob;\n"
        "    std::string dir = env::getEnvVar(\"DXVK_STATE_CACHE_PATH\");\n"
        "    if (!dir.empty()) {\n"
        "      m_path = dir + (*dir.rbegin() == '/' ? \"\" : \"/\") + \"vk_pipeline.cache\";\n"
        "      std::ifstream in(m_path, std::ios::binary | std::ios::ate);\n"
        "      if (in) {\n"
        "        auto sz = in.tellg();\n"
        "        if (sz > 0 && sz <= (64 << 20)) {\n"
        "          blob.resize(size_t(sz));\n"
        "          in.seekg(0);\n"
        "          if (!in.read(blob.data(), sz)) blob.clear();\n"
        "        }\n"
        "      }\n"
        "    }\n"
        "    info.initialDataSize  = blob.size();\n"
        "    info.pInitialData     = blob.empty() ? nullptr : blob.data();\n"
        "    if (m_vkd->vkCreatePipelineCache(m_vkd->device(),\n        &info, nullptr, &m_handle) != VK_SUCCESS) {\n"
        "      info.initialDataSize = 0; info.pInitialData = nullptr;\n"
        "      if (m_vkd->vkCreatePipelineCache(m_vkd->device(),\n          &info, nullptr, &m_handle) != VK_SUCCESS)\n"
        "        throw DxvkError(\"DxvkPipelineCache: Failed to create cache\");\n"
        "    } else if (!blob.empty()) {\n"
        "      Logger::warn(str::format(\"hp: loaded VkPipelineCache (\", blob.size() >> 10, \" KB)\"));\n"
        "    }\n"
        "    std::lock_guard<std::mutex> l(g_hpPipeCacheMu);\n"
        "    g_hpPipeCache = this;\n"
        "  }\n\n"
        "  void DxvkPipelineCache::noteCompiled() {\n"
        "    if (m_path.empty()) return;\n"
        "    m_anyCompiled.store(true, std::memory_order_relaxed);\n"
        "    uint32_t d = m_dirty.fetch_add(1, std::memory_order_relaxed) + 1;\n"
        "    if (d < 32) return;\n"
        "    auto nowMs = std::chrono::duration_cast<std::chrono::milliseconds>(\n"
        "      dxvk::high_resolution_clock::now().time_since_epoch()).count();\n"
        "    int64_t prev = m_lastSaveMs.load(std::memory_order_relaxed);\n"
        "    if (nowMs - prev < 15000) return;\n"
        "    if (!m_lastSaveMs.compare_exchange_strong(prev, nowMs)) return;\n"
        "    m_dirty.store(0, std::memory_order_relaxed);\n"
        "    if (m_saving.exchange(true)) return;\n"
        "    Rc<DxvkPipelineCache> self(this);\n"
        "    std::thread([self] () {\n"
        "      self->saveToDisk();\n"
        "      self->m_saving.store(false);\n"
        "    }).detach();\n"
        "  }\n\n"
        "  void DxvkPipelineCache::saveToDisk() {\n"
        "    if (m_path.empty() || !m_handle || !m_anyCompiled.load(std::memory_order_relaxed)) return;\n"
        "    std::lock_guard<std::mutex> sl(m_saveMu);\n"
        "    size_t sz = 0;\n"
        "    if (m_vkd->vkGetPipelineCacheData(m_vkd->device(), m_handle, &sz, nullptr) != VK_SUCCESS || sz == 0)\n"
        "      return;\n"
        "    std::vector<char> buf(sz);\n"
        "    if (m_vkd->vkGetPipelineCacheData(m_vkd->device(), m_handle, &sz, buf.data()) != VK_SUCCESS || sz == 0)\n"
        "      return;\n"
        "    std::string tmp = m_path + \".tmp\";\n"
        "    std::ofstream out(tmp, std::ios::binary | std::ios::trunc);\n"
        "    if (out && out.write(buf.data(), std::streamsize(sz))) {\n"
        "      out.close();\n"
        "      std::rename(tmp.c_str(), m_path.c_str());\n"
        "    }\n"
        "  }")
replace(PCC,
        "  DxvkPipelineCache::~DxvkPipelineCache() {\n"
        "    m_vkd->vkDestroyPipelineCache(\n      m_vkd->device(), m_handle, nullptr);\n  }",
        "  DxvkPipelineCache::~DxvkPipelineCache() {\n"
        "    { std::lock_guard<std::mutex> l(g_hpPipeCacheMu);\n"
        "      if (g_hpPipeCache == this) g_hpPipeCache = nullptr; }\n"
        "    saveToDisk();\n"
        "    m_vkd->vkDestroyPipelineCache(\n      m_vkd->device(), m_handle, nullptr);\n  }")

# ---- Lock-free pipeline compile + Async graphics pipeline compilation (dxvk-async) --------------
# 1) Never hold sync::Spinlock m_mutex across vkCreateGraphicsPipelines / vkCreateComputePipelines
#    (previously a background state-cache compile stalled the render thread on a 100%-CPU spinlock).
# 2) Compile new graphics pipelines asynchronously on low-priority worker threads (default on
#    Android; DXVK_ASYNC=0 disables) so camera turns / new NPCs don't hitch for 30-150 ms.
GH = "src/dxvk/dxvk_graphics.h"
GC = "src/dxvk/dxvk_graphics.cpp"
CC = "src/dxvk/dxvk_compute.cpp"
PMH = "src/dxvk/dxvk_pipemanager.h"
PMC = "src/dxvk/dxvk_pipemanager.cpp"
SCC = "src/dxvk/dxvk_state_cache.cpp"

replace(GH,
        "    VkPipeline pipeline() const {\n      return m_pipeline;\n    }\n",
        "    VkPipeline pipeline() const {\n      return m_pipeline;\n    }\n\n"
        "    void setPipeline(VkPipeline pipe) {\n      m_pipeline = pipe;\n    }\n")
replace(GH,
        "    void compilePipeline(\n      const DxvkGraphicsPipelineStateInfo&    state,\n      const DxvkRenderPass*                   renderPass);\n",
        "    void compilePipeline(\n      const DxvkGraphicsPipelineStateInfo&    state,\n      const DxvkRenderPass*                   renderPass);\n\n"
        "    void compilePipelineAsync(\n      const DxvkGraphicsPipelineStateInfo&    state,\n      const DxvkRenderPass*                   renderPass);\n")

replace(PMH,
        "#include <mutex>\n#include <unordered_map>\n",
        "#include <atomic>\n#include <condition_variable>\n#include <mutex>\n#include <queue>\n#include <unordered_map>\n#include <vector>\n")
replace(PMH,
        "    void stopWorkerThreads() const;\n",
        "    void stopWorkerThreads();\n\n"
        "    bool asyncEnabled() const { return m_asyncEnabled; }\n\n"
        "    void queueAsyncCompile(\n"
        "            DxvkGraphicsPipeline*           pipe,\n"
        "      const DxvkGraphicsPipelineStateInfo&  state,\n"
        "      const DxvkRenderPass*                 renderPass);\n")
replace(PMH,
        "    std::unordered_map<\n"
        "      DxvkGraphicsPipelineShaders,\n"
        "      DxvkGraphicsPipeline,\n"
        "      DxvkHash, DxvkEq> m_graphicsPipelines;\n",
        "    std::unordered_map<\n"
        "      DxvkGraphicsPipelineShaders,\n"
        "      DxvkGraphicsPipeline,\n"
        "      DxvkHash, DxvkEq> m_graphicsPipelines;\n\n"
        "    struct AsyncJob {\n"
        "      DxvkGraphicsPipeline*         pipe;\n"
        "      DxvkGraphicsPipelineStateInfo state;\n"
        "      const DxvkRenderPass*         renderPass;\n"
        "    };\n"
        "    bool                            m_asyncEnabled = false;\n"
        "    std::atomic<bool>               m_asyncStop{false};\n"
        "    dxvk::mutex                     m_asyncMu;\n"
        "    dxvk::condition_variable        m_asyncCv;\n"
        "    std::queue<AsyncJob>            m_asyncQueue;\n"
        "    std::vector<dxvk::thread>       m_asyncThreads;\n"
        "    void asyncWorkerFunc();\n")

replace(PMC,
        '#include "dxvk_state_cache.h"\n',
        '#include "dxvk_state_cache.h"\n#include <sys/resource.h>\n')
replace(PMC,
        "    if (useStateCache != \"0\" && device->config().enableStateCache)\n      m_stateCache = new DxvkStateCache(device, this, passManager);\n  }",
        "    if (useStateCache != \"0\" && device->config().enableStateCache)\n      m_stateCache = new DxvkStateCache(device, this, passManager);\n\n"
        "    std::string asyncEnv = env::getEnvVar(\"DXVK_ASYNC\");\n"
        "#ifdef __ANDROID__\n"
        "    m_asyncEnabled = asyncEnv.empty() || asyncEnv != \"0\";\n"
        "#else\n"
        "    m_asyncEnabled = !asyncEnv.empty() && asyncEnv != \"0\";\n"
        "#endif\n"
        "    if (m_asyncEnabled) {\n"
        "      uint32_t n = 2;\n"
        "      Logger::warn(str::format(\"hp: DXVK async pipeline compiler enabled (\", n, \" threads)\"));\n"
        "      for (uint32_t i = 0; i < n; i++)\n"
        "        m_asyncThreads.emplace_back([this] () { asyncWorkerFunc(); });\n"
        "    }\n  }")
replace(PMC,
        "  DxvkPipelineManager::~DxvkPipelineManager() {\n    \n  }",
        "  DxvkPipelineManager::~DxvkPipelineManager() {\n    stopWorkerThreads();\n  }\n\n"
        "  void DxvkPipelineManager::queueAsyncCompile(\n"
        "          DxvkGraphicsPipeline*           pipe,\n"
        "    const DxvkGraphicsPipelineStateInfo&  state,\n"
        "    const DxvkRenderPass*                 renderPass) {\n"
        "    { std::lock_guard<dxvk::mutex> lock(m_asyncMu);\n"
        "      if (m_asyncStop.load()) return;\n"
        "      m_asyncQueue.push({ pipe, state, renderPass });\n"
        "    }\n"
        "    m_asyncCv.notify_one();\n"
        "  }\n\n"
        "  void DxvkPipelineManager::asyncWorkerFunc() {\n"
        "    env::setThreadName(\"dxvk-async\");\n"
        "    setpriority(PRIO_PROCESS, 0, 10);\n"
        "    for (;;) {\n"
        "      AsyncJob job;\n"
        "      { std::unique_lock<dxvk::mutex> lock(m_asyncMu);\n"
        "        m_asyncCv.wait(lock, [this] () { return !m_asyncQueue.empty() || m_asyncStop.load(); });\n"
        "        if (m_asyncQueue.empty()) break;\n"
        "        job = std::move(m_asyncQueue.front());\n"
        "        m_asyncQueue.pop();\n"
        "      }\n"
        "      job.pipe->compilePipelineAsync(job.state, job.renderPass);\n"
        "    }\n"
        "  }")
replace(PMC,
        "  void DxvkPipelineManager::stopWorkerThreads() const {\n"
        "    if (m_stateCache != nullptr)\n"
        "      m_stateCache->stopWorkerThreads();\n  }",
        "  void DxvkPipelineManager::stopWorkerThreads() {\n"
        "    if (m_stateCache != nullptr)\n"
        "      m_stateCache->stopWorkerThreads();\n"
        "    { std::lock_guard<dxvk::mutex> lock(m_asyncMu);\n"
        "      m_asyncStop.store(true);\n"
        "    }\n"
        "    m_asyncCv.notify_all();\n"
        "    for (auto& t : m_asyncThreads)\n"
        "      if (t.joinable()) t.join();\n"
        "    m_asyncThreads.clear();\n  }")

replace(GC,
        "  DxvkGraphicsPipeline::~DxvkGraphicsPipeline() {\n"
        "    for (const auto& instance : m_pipelines)\n"
        "      this->destroyPipeline(instance.pipeline());\n  }",
        "  DxvkGraphicsPipeline::~DxvkGraphicsPipeline() {\n"
        "    for (const auto& instance : m_pipelines)\n"
        "      if (instance.pipeline())\n"
        "        this->destroyPipeline(instance.pipeline());\n  }")
replace(GC,
        "  VkPipeline DxvkGraphicsPipeline::getPipelineHandle(\n"
        "    const DxvkGraphicsPipelineStateInfo& state,\n"
        "    const DxvkRenderPass*                renderPass) {\n"
        "    DxvkGraphicsPipelineInstance* instance = nullptr;\n\n"
        "    { std::lock_guard<sync::Spinlock> lock(m_mutex);\n"
        "    \n"
        "      instance = this->findInstance(state, renderPass);\n"
        "      \n"
        "      if (instance)\n"
        "        return instance->pipeline();\n"
        "      \n"
        "      instance = this->createInstance(state, renderPass);\n"
        "    }\n"
        "    \n"
        "    if (!instance)\n"
        "      return VK_NULL_HANDLE;\n\n"
        "    this->writePipelineStateToCache(state, renderPass->format());\n"
        "    return instance->pipeline();\n"
        "  }\n\n\n"
        "  void DxvkGraphicsPipeline::compilePipeline(\n"
        "    const DxvkGraphicsPipelineStateInfo& state,\n"
        "    const DxvkRenderPass*                renderPass) {\n"
        "    std::lock_guard<sync::Spinlock> lock(m_mutex);\n\n"
        "    if (!this->findInstance(state, renderPass))\n"
        "      this->createInstance(state, renderPass);\n"
        "  }",
        "  VkPipeline DxvkGraphicsPipeline::getPipelineHandle(\n"
        "    const DxvkGraphicsPipelineStateInfo& state,\n"
        "    const DxvkRenderPass*                renderPass) {\n"
        "    { std::lock_guard<sync::Spinlock> lock(m_mutex);\n"
        "      DxvkGraphicsPipelineInstance* instance = this->findInstance(state, renderPass);\n"
        "      if (instance)\n"
        "        return instance->pipeline();\n"
        "      if (m_pipeMgr->asyncEnabled()\n"
        "       && !m_flags.test(DxvkGraphicsPipelineFlag::HasTransformFeedback)\n"
        "       && this->validatePipelineState(state)) {\n"
        "        m_pipelines.emplace_back(state, renderPass, VK_NULL_HANDLE);\n"
        "        m_pipeMgr->queueAsyncCompile(this, state, renderPass);\n"
        "        return VK_NULL_HANDLE;\n"
        "      }\n"
        "    }\n"
        "    if (!this->validatePipelineState(state))\n"
        "      return VK_NULL_HANDLE;\n"
        "    VkPipeline handle = this->createPipeline(state, renderPass);\n"
        "    if (!handle)\n"
        "      return VK_NULL_HANDLE;\n"
        "    bool inserted = false;\n"
        "    { std::lock_guard<sync::Spinlock> lock(m_mutex);\n"
        "      DxvkGraphicsPipelineInstance* instance = this->findInstance(state, renderPass);\n"
        "      if (instance) {\n"
        "        if (!instance->pipeline()) { instance->setPipeline(handle); inserted = true; }\n"
        "        else { this->destroyPipeline(handle); handle = instance->pipeline(); }\n"
        "      } else {\n"
        "        m_pipelines.emplace_back(state, renderPass, handle);\n"
        "        inserted = true;\n"
        "      }\n"
        "    }\n"
        "    if (inserted) {\n"
        "      m_pipeMgr->m_numGraphicsPipelines += 1;\n"
        "      this->writePipelineStateToCache(state, renderPass->format());\n"
        "      m_pipeMgr->m_cache->noteCompiled();\n"
        "    }\n"
        "    return handle;\n"
        "  }\n\n\n"
        "  void DxvkGraphicsPipeline::compilePipeline(\n"
        "    const DxvkGraphicsPipelineStateInfo& state,\n"
        "    const DxvkRenderPass*                renderPass) {\n"
        "    { std::lock_guard<sync::Spinlock> lock(m_mutex);\n"
        "      DxvkGraphicsPipelineInstance* instance = this->findInstance(state, renderPass);\n"
        "      if (instance && instance->pipeline())\n"
        "        return;\n"
        "    }\n"
        "    if (!this->validatePipelineState(state))\n"
        "      return;\n"
        "    VkPipeline handle = this->createPipeline(state, renderPass);\n"
        "    if (!handle)\n"
        "      return;\n"
        "    bool inserted = false;\n"
        "    { std::lock_guard<sync::Spinlock> lock(m_mutex);\n"
        "      DxvkGraphicsPipelineInstance* instance = this->findInstance(state, renderPass);\n"
        "      if (instance) {\n"
        "        if (!instance->pipeline()) { instance->setPipeline(handle); inserted = true; }\n"
        "        else { this->destroyPipeline(handle); }\n"
        "      } else {\n"
        "        m_pipelines.emplace_back(state, renderPass, handle);\n"
        "        inserted = true;\n"
        "      }\n"
        "    }\n"
        "    if (inserted) {\n"
        "      m_pipeMgr->m_numGraphicsPipelines += 1;\n"
        "      m_pipeMgr->m_cache->noteCompiled();\n"
        "    }\n"
        "  }\n\n\n"
        "  void DxvkGraphicsPipeline::compilePipelineAsync(\n"
        "    const DxvkGraphicsPipelineStateInfo& state,\n"
        "    const DxvkRenderPass*                renderPass) {\n"
        "    this->compilePipeline(state, renderPass);\n"
        "    this->writePipelineStateToCache(state, renderPass->format());\n"
        "  }")

# Also release spinlock during compute pipeline creation & mark cache dirty
replace(CC,
        "  VkPipeline DxvkComputePipeline::getPipelineHandle(\n"
        "    const DxvkComputePipelineStateInfo& state) {\n"
        "    DxvkComputePipelineInstance* instance = nullptr;\n\n"
        "    { std::lock_guard<sync::Spinlock> lock(m_mutex);\n\n"
        "      instance = this->findInstance(state);\n\n"
        "      if (instance)\n"
        "        return instance->pipeline();\n"
        "    \n"
        "      // If no pipeline instance exists with the given state\n"
        "      // vector, create a new one and add it to the list.\n"
        "      instance = this->createInstance(state);\n"
        "    }\n"
        "    \n"
        "    if (!instance)\n"
        "      return VK_NULL_HANDLE;\n\n"
        "    this->writePipelineStateToCache(state);\n"
        "    return instance->pipeline();\n"
        "  }\n\n\n"
        "  void DxvkComputePipeline::compilePipeline(\n"
        "    const DxvkComputePipelineStateInfo& state) {\n"
        "    std::lock_guard<sync::Spinlock> lock(m_mutex);\n\n"
        "    if (!this->findInstance(state))\n"
        "      this->createInstance(state);\n"
        "  }",
        "  VkPipeline DxvkComputePipeline::getPipelineHandle(\n"
        "    const DxvkComputePipelineStateInfo& state) {\n"
        "    { std::lock_guard<sync::Spinlock> lock(m_mutex);\n"
        "      DxvkComputePipelineInstance* instance = this->findInstance(state);\n"
        "      if (instance)\n"
        "        return instance->pipeline();\n"
        "    }\n"
        "    VkPipeline handle = this->createPipeline(state);\n"
        "    if (!handle)\n"
        "      return VK_NULL_HANDLE;\n"
        "    bool inserted = false;\n"
        "    { std::lock_guard<sync::Spinlock> lock(m_mutex);\n"
        "      DxvkComputePipelineInstance* instance = this->findInstance(state);\n"
        "      if (instance) { this->destroyPipeline(handle); handle = instance->pipeline(); }\n"
        "      else { m_pipelines.emplace_back(state, handle); inserted = true; }\n"
        "    }\n"
        "    if (inserted) {\n"
        "      m_pipeMgr->m_numComputePipelines += 1;\n"
        "      this->writePipelineStateToCache(state);\n"
        "      m_pipeMgr->m_cache->noteCompiled();\n"
        "    }\n"
        "    return handle;\n"
        "  }\n\n\n"
        "  void DxvkComputePipeline::compilePipeline(\n"
        "    const DxvkComputePipelineStateInfo& state) {\n"
        "    { std::lock_guard<sync::Spinlock> lock(m_mutex);\n"
        "      if (this->findInstance(state)) return;\n"
        "    }\n"
        "    VkPipeline handle = this->createPipeline(state);\n"
        "    if (!handle) return;\n"
        "    bool inserted = false;\n"
        "    { std::lock_guard<sync::Spinlock> lock(m_mutex);\n"
        "      if (this->findInstance(state)) this->destroyPipeline(handle);\n"
        "      else { m_pipelines.emplace_back(state, handle); inserted = true; }\n"
        "    }\n"
        "    if (inserted) {\n"
        "      m_pipeMgr->m_numComputePipelines += 1;\n"
        "      m_pipeMgr->m_cache->noteCompiled();\n"
        "    }\n"
        "  }")

# Lower state-cache compiler thread count (2 on Android) & priority (nice +10) so pre-warming
# does not starve Unity's main thread or job workers.
replace(SCC,
        '#include "dxvk_state_cache.h"\n',
        '#include "dxvk_state_cache.h"\n#include <sys/resource.h>\n')
replace(SCC,
        "    if (numWorkers <  1) numWorkers =  1;\n    if (numWorkers > 32) numWorkers = 32;\n",
        "    if (numWorkers <  1) numWorkers =  1;\n"
        "#ifdef __ANDROID__\n"
        "    if (numWorkers >  2) numWorkers =  2;\n"
        "#else\n"
        "    if (numWorkers > 32) numWorkers = 32;\n"
        "#endif\n")
replace(SCC,
        '    env::setThreadName("dxvk-shader");\n',
        '    env::setThreadName("dxvk-shader");\n    setpriority(PRIO_PROCESS, 0, 10);\n')

# ---- Custom Vulkan driver (imported .so / Adrenotools pack) -----------------------------------
# DXVK native resolves every Vulkan entry point through the linked loader's vkGetInstanceProcAddr.
# Routing it through a settable pointer lets the launcher swap in a driver .so that
# runtime/src/vk_driver.c opened with dlopen() (see gfx/dxvk/hp_wsi.cpp); with no driver
# selected the pointer stays null and the system loader is used unchanged.
replace("src/vulkan/vulkan_loader.cpp",
        "  static const PFN_vkGetInstanceProcAddr GetInstanceProcAddr = vkGetInstanceProcAddr;",
        "  // HP: the launcher-selected driver (system loader or an imported .so), see vk_driver.c.\n"
        "  extern \"C\" PFN_vkGetInstanceProcAddr dxvkAndroidGetInstanceProcAddr();\n"
        "  static PFN_vkVoidFunction GetInstanceProcAddr(VkInstance instance, const char* name) {\n"
        "    return dxvkAndroidGetInstanceProcAddr()(instance, name);\n"
        "  }")

# ---- Mali / Android swap chain: extent, composite alpha, opaque present ------------------------
# GitHub issue #2 (Mali-G57 MC2, Android 16): the game runs at 60 fps with audio but the panel
# stays black on every build from 0.2.1 to 0.2.4, i.e. presents "succeed" and nothing is shown.
# Three things can produce exactly that on a Mali WSI and all three are fixed here:
#  1. The swap chain extent must equal the ANativeWindow buffer geometry. DXVK prefers
#     surfaceCapabilities.currentExtent and only falls back to the game's size when the surface
#     reports an undefined extent; when the game then resizes DXGI the surface and the swap chain
#     drift apart and Mali presents into buffers nobody composites. Always pin the extent to the
#     surface size the runtime set (hp_wsi_get_screen) and let DXVK scale the back buffer.
#  2. supportedCompositeAlpha is not honoured: OPAQUE was requested unconditionally. A driver that
#     only offers INHERIT then takes the alpha channel from the image, and GameMaker's back buffer
#     alpha is 0 -> fully transparent, i.e. black over the wallpaper. Pick from the supported mask
#     and force alpha 1.0 in the present shaders (below).
#  3. A failed vkCreateSwapchainKHR was swallowed (returned as success with imageCount 0), so the
#     launcher log could not tell "swap chain never existed" from "swap chain presents black".
VP = "src/vulkan/vulkan_presenter.cpp"
replace(VP, '#include "vulkan_presenter.h"\n',
        '#include "vulkan_presenter.h"\n\n'
        '#ifdef __ANDROID__\n'
        'extern "C" void w64_log(const char* fmt, ...);\n'
        'extern "C" void hp_wsi_surface_geometry(uint32_t* w, uint32_t* h);\n'
        '#endif\n', 1)

replace(VP, "    m_info.imageCount   = pickImageCount(caps, m_info.presentMode, desc.imageCount);\n",
        "    m_info.imageCount   = pickImageCount(caps, m_info.presentMode, desc.imageCount);\n"
        "#ifdef __ANDROID__\n"
        "    {\n"
        "      uint32_t sw = 0, sh = 0;\n"
        "      hp_wsi_surface_geometry(&sw, &sh);\n"
        "      w64_log(\"[vk] present: currentExtent %ux%u (min %ux%u max %ux%u) surface %ux%u\"\n"
        "              \" | picked %ux%u fmt %d cs %d mode %d images %u compositeAlpha 0x%x (supported 0x%x)\",\n"
        "              caps.currentExtent.width, caps.currentExtent.height,\n"
        "              caps.minImageExtent.width, caps.minImageExtent.height,\n"
        "              caps.maxImageExtent.width, caps.maxImageExtent.height, sw, sh,\n"
        "              m_info.imageExtent.width, m_info.imageExtent.height,\n"
        "              int(m_info.format.format), int(m_info.format.colorSpace),\n"
        "              int(m_info.presentMode), m_info.imageCount,\n"
        "              uint32_t(caps.supportedCompositeAlpha), uint32_t(caps.supportedCompositeAlpha));\n"
        "      w64_log(\"[vk] transform: current 0x%x supported 0x%x\",\n"
        "              uint32_t(caps.currentTransform), uint32_t(caps.supportedTransforms));\n"
        "      for (uint32_t i = 0; i < formats.size(); i++)\n"
        "        w64_log(\"[vk] surface format %u: %d / colorspace %d\", i,\n"
        "                int(formats[i].format), int(formats[i].colorSpace));\n"
        "      if (sw && sh && (m_info.imageExtent.width != sw || m_info.imageExtent.height != sh)) {\n"
        "        // Mali presents nothing when the swap chain extent and the buffer geometry differ.\n"
        "        w64_log(\"[vk] pinning swap chain extent %ux%u to the surface size\", sw, sh);\n"
        "        m_info.imageExtent.width  = sw;\n"
        "        m_info.imageExtent.height = sh;\n"
        "      }\n"
        "    }\n"
        "#endif\n")

replace(VP, "    swapInfo.compositeAlpha         = VK_COMPOSITE_ALPHA_OPAQUE_BIT_KHR;\n",
        "#ifdef __ANDROID__\n"
        "    // OPAQUE where the driver offers it, otherwise INHERIT - paired with an opaque present\n"
        "    // shader so a 0-alpha back buffer cannot make the window transparent (issue #2).\n"
        "    swapInfo.compositeAlpha = (caps.supportedCompositeAlpha & VK_COMPOSITE_ALPHA_OPAQUE_BIT_KHR)\n"
        "      ? VK_COMPOSITE_ALPHA_OPAQUE_BIT_KHR : VK_COMPOSITE_ALPHA_INHERIT_BIT_KHR;\n"
        "#else\n"
        "    swapInfo.compositeAlpha         = VK_COMPOSITE_ALPHA_OPAQUE_BIT_KHR;\n"
        "#endif\n")

# the swallowed creation failure: keep the resume tolerance, but never hide it again
replace(VP,
        "      if (status == VK_ERROR_SURFACE_LOST_KHR || status == VK_ERROR_NATIVE_WINDOW_IN_USE_KHR) {\n"
        "        m_info.imageCount = 0;\n"
        "        m_info.format     = { VK_FORMAT_UNDEFINED, VK_COLOR_SPACE_SRGB_NONLINEAR_KHR };\n"
        "        return VK_SUCCESS;\n"
        "      }\n",
        "      if (status == VK_ERROR_SURFACE_LOST_KHR || status == VK_ERROR_NATIVE_WINDOW_IN_USE_KHR) {\n"
        "        w64_log(\"[vk] vkCreateSwapchainKHR: %d (surface lost/in use) - retrying after resume\",\n"
        "                int(status));\n"
        "        m_info.imageCount = 0;\n"
        "        m_info.format     = { VK_FORMAT_UNDEFINED, VK_COLOR_SPACE_SRGB_NONLINEAR_KHR };\n"
        "        return VK_SUCCESS;\n"
        "      }\n")

# First-present diagnostics: with a swap chain that never reaches the panel, "present returns
# VK_SUCCESS" and "present is a no-op" look identical in the launcher log. Log the first few
# acquire/present results once, then stay silent.
replace(VP, "    VkResult status = m_vkd->vkQueuePresentKHR(m_device.queue, &info);\n",
        "    VkResult status = m_vkd->vkQueuePresentKHR(m_device.queue, &info);\n"
        "#ifdef __ANDROID__\n"
        "    {\n"
        "      static int s_presentLog = 0;\n"
        "      if (status != VK_SUCCESS && s_presentLog < 5) {\n"
        "        s_presentLog++;\n"
        "        w64_log(\"[vk] vkQueuePresentKHR: %d (image %u of %u)\", int(status),\n"
        "                m_imageIndex, uint32_t(m_images.size()));\n"
        "      }\n"
        "    }\n"
        "#endif\n")

# A rotated Android surface reports currentTransform = ROTATE_90/270; with the hardcoded IDENTITY
# Mali answers every present with VK_SUBOPTIMAL_KHR (1000001003, exactly what issue #2's log shows
# from the very first frame) and composites nothing. Use the surface's transform when the driver
# lists it.
# 0.2.6 honoured surfaceCapabilities.currentTransform to get rid of Mali's per-frame
# VK_SUBOPTIMAL_KHR. That was a dead end (the black screen stayed, so the suboptimal result was
# cosmetic) and it broke orientation on tablets whose surface reports ROTATE_90 while the app is
# already landscape: the driver rotated the image again and the game came out portrait (issue #3,
# Tab A9+ / Adreno 619). preTransform stays IDENTITY; the value is logged for the record only.
replace(VP, "    swapInfo.preTransform           = VK_SURFACE_TRANSFORM_IDENTITY_BIT_KHR;\n",
        "    // HP: IDENTITY on purpose - see issue #3 (portrait regression with currentTransform).\n"
        "    swapInfo.preTransform           = VK_SURFACE_TRANSFORM_IDENTITY_BIT_KHR;\n")

# ---- Present shader gamma: never sample a null gamma texture -----------------------------------
# dxvk-native never sets a gamma ramp, so DxvkSwapchainBlitter::m_gammaView is null while the present
# shaders default `s_gamma_bound` to true. DxvkGraphicsPipeline uploads every spec constant from the
# state array (default 0), so the lookup is already compiled out - this explicit set only makes that
# guarantee visible and survives a driver that keys pipelines differently. (Measured: 0.2.8 changed
# nothing, so the null gamma sampler was NOT the black-screen cause.)
replace("src/dxvk/dxvk_swapchain_blitter.cpp",
        "    ctx->setSpecConstant(VK_PIPELINE_BIND_POINT_GRAPHICS, 0, srcView->imageInfo().sampleCount);\n"
        "    ctx->draw(3, 1, 0, 0);\n",
        "    ctx->setSpecConstant(VK_PIPELINE_BIND_POINT_GRAPHICS, 0, srcView->imageInfo().sampleCount);\n"
        "    // HP: skip the gamma lookup when no ramp is bound (never on Linux/Android).\n"
        "    ctx->setSpecConstant(VK_PIPELINE_BIND_POINT_GRAPHICS, 1, m_gammaView != nullptr ? 1u : 0u);\n"
        "    ctx->draw(3, 1, 0, 0);\n")

# ---- Frame content probe (HP_BACKBUFFER_PROBE, enabled by the launcher test-pattern switch) ---
# "Presents succeed" and "the panel shows black" look identical in a log, so measure the pixels:
# on frames 1, 601 and 900 the whole D3D11 back buffer and the whole presented swap chain image are
# copied into staging buffers and reduced to "how many sampled pixels are non-black + max RGB", plus
# DXVK's own draw/render-pass/pipeline counters. That separates
#   game renders nothing (draws 0 / back buffer max 0),
#   game renders but DXVK drops it (back buffer has pixels, presented image max 0),
#   game renders and blit works (both have pixels -> it is a compositor/panel issue).
SW_PRE2 = "src/d3d11/d3d11_swapchain.cpp"

replace(SW_PRE2, '#include "d3d11_swapchain.h"\n',
        '#include "d3d11_swapchain.h"\n'
        '\n'
        '#ifdef __ANDROID__\n'
        'extern "C" void w64_log(const char* fmt, ...);\n'
        '// Reduces a BGRA image to one log line: sampled pixels with any colour, and the max channel.\n'
        'static void hp_dump_frame(const char* tag, const uint8_t* p, uint32_t w, uint32_t h) {\n'
        '  uint64_t nz = 0, n = 0;\n'
        '  uint32_t mr = 0, mg = 0, mb = 0, ma = 0;\n'
        '  for (uint32_t y = 0; y + 4 <= h; y += 8) {\n'
        '    for (uint32_t x = 0; x + 4 <= w; x += 8) {\n'
        '      const uint8_t* q = p + (size_t(y) * w + x) * 4;\n'
        '      n++;\n'
        '      if (q[0] | q[1] | q[2]) nz++;\n'
        '      if (q[0] > mb) mb = q[0];\n'
        '      if (q[1] > mg) mg = q[1];\n'
        '      if (q[2] > mr) mr = q[2];\n'
        '      if (q[3] > ma) ma = q[3];\n'
        '    }\n'
        '  }\n'
        '  dxvk::Logger::warn(dxvk::str::format("hp: ", tag, " ", w, "x", h, ": non-black ", nz, "/", n,\n'
        '    " maxRGB ", mr, ",", mg, ",", mb, " maxA ", ma));\n'
        '}\n'
        '#endif\n')

# keep the presented-image staging buffer alive across frames
replace("src/d3d11/d3d11_swapchain.h",
        "    std::vector<Rc<DxvkImageView>> m_imageViews;\n",
        "    std::vector<Rc<DxvkImageView>> m_imageViews;\n"
        "\n"
        "    // HP: frame content probe state (HP_BACKBUFFER_PROBE)\n"
        "    Rc<DxvkBuffer> m_probeBuf;\n"
        "    bool           m_probePending = false;\n")

# dump the previous frame's presented image once its submission has completed
replace(SW_PRE2, "      SynchronizePresent();\n",
        "      SynchronizePresent();\n"
        "#ifdef __ANDROID__\n"
        "      if (getenv(\"HP_BACKBUFFER_PROBE\") && m_probePending && m_probeBuf != nullptr) {\n"
        "        m_probePending = false;\n"
        "        hp_dump_frame(\"presented image\",\n"
        "          reinterpret_cast<const uint8_t*>(m_probeBuf->mapPtr(0)),\n"
        "          m_probeExtent.width, m_probeExtent.height);\n"
        "      }\n"
        "#endif\n", 2)

replace("src/d3d11/d3d11_swapchain.h",
        "    bool           m_probePending = false;\n",
        "    bool           m_probePending = false;\n"
        "    VkExtent2D     m_probeExtent  = { 0, 0 };\n")

# probe the back buffer + engine counters on the probe frames
replace(SW_PRE2, "      // Resolve back buffer if it is multisampled. We\n",
        "#ifdef __ANDROID__\n"
        "      static int s_probeFrame = 0;\n"
        "      s_probeFrame++;\n"
        "      bool probeNow = getenv(\"HP_BACKBUFFER_PROBE\") != nullptr\n"
        "        && (s_probeFrame == 1 || s_probeFrame == 601 || s_probeFrame == 900);\n"
        "      if (probeNow) {\n"
        "        DxvkStatCounters sc = m_device->getStatCounters();\n"
        "        Logger::warn(str::format(\"hp: engine frame \", s_probeFrame, \": draw calls \",\n"
        "          sc.getCtr(DxvkStatCounter::CmdDrawCalls), \" render passes \",\n"
        "          sc.getCtr(DxvkStatCounter::CmdRenderPassCount), \" gfx pipelines \",\n"
        "          sc.getCtr(DxvkStatCounter::PipeCountGraphics), \" presents \",\n"
        "          sc.getCtr(DxvkStatCounter::QueuePresentCount), \" emitted \",\n"
        "          g_hpDrawsEmitted, \" skipped \", g_hpDrawsSkipped));\n"
        "\n"
        "        VkExtent3D se = m_swapImageView->image()->info().extent;\n"
        "        DxvkBufferCreateInfo bi;\n"
        "        bi.size   = VkDeviceSize(se.width) * se.height * 4;\n"
        "        bi.usage  = VK_BUFFER_USAGE_TRANSFER_DST_BIT;\n"
        "        bi.stages = VK_PIPELINE_STAGE_TRANSFER_BIT;\n"
        "        bi.access = VK_ACCESS_TRANSFER_WRITE_BIT;\n"
        "        auto rb = m_device->createBuffer(bi,\n"
        "          VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);\n"
        "        m_context->beginRecording(m_device->createCommandList());\n"
        "        m_context->copyImageToBuffer(rb, 0, 16, 16, m_swapImageView->image(),\n"
        "          VkImageSubresourceLayers { VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1 },\n"
        "          VkOffset3D { 0, 0, 0 }, se);\n"
        "        m_device->submitCommandList(m_context->endRecording(), VK_NULL_HANDLE, VK_NULL_HANDLE);\n"
        "        m_device->waitForIdle();\n"
        "        hp_dump_frame(str::format(\"back buffer frame \", s_probeFrame).c_str(),\n"
        "          reinterpret_cast<const uint8_t*>(rb->mapPtr(0)), se.width, se.height);\n"
        "        // The engine draws into its own surfaces first; without their content we cannot tell\n"
        "        // 'engine draws nothing' from 'composite into the back buffer is dropped'.\n"
        "        if (g_hpSmallRtImage != nullptr) {\n"
        "          Rc<DxvkImage> si = reinterpret_cast<DxvkImage*>(g_hpSmallRtImage);\n"
        "          VkExtent3D sse = si->info().extent;\n"
        "          if (sse.width && sse.height && sse.width <= 4096 && sse.height <= 4096) {\n"
        "            DxvkBufferCreateInfo bi2 = bi;\n"
        "            bi2.size = VkDeviceSize(sse.width) * sse.height * 4;\n"
        "            auto rb2 = m_device->createBuffer(bi2,\n"
        "              VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);\n"
        "            m_context->beginRecording(m_device->createCommandList());\n"
        "            m_context->copyImageToBuffer(rb2, 0, 16, 16, si,\n"
        "              VkImageSubresourceLayers { VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1 },\n"
        "              VkOffset3D { 0, 0, 0 }, sse);\n"
        "            m_device->submitCommandList(m_context->endRecording(), VK_NULL_HANDLE, VK_NULL_HANDLE);\n"
        "            m_device->waitForIdle();\n"
        "            hp_dump_frame(str::format(\"engine surface frame \", s_probeFrame).c_str(),\n"
        "              reinterpret_cast<const uint8_t*>(rb2->mapPtr(0)), sse.width, sse.height);\n"
        "          }\n"
        "        }\n"
        "      }\n"
        "#endif\n"
        "      // Resolve back buffer if it is multisampled. We\n")

# and the presented swap chain image of the same frame
replace(SW_PRE2, "      if (m_hud != nullptr)\n        m_hud->render(m_context, info.format, info.imageExtent);\n",
        "      if (m_hud != nullptr)\n        m_hud->render(m_context, info.format, info.imageExtent);\n"
        "#ifdef __ANDROID__\n"
        "      if (probeNow) {\n"
        "        VkExtent3D de = m_imageViews.at(imageIndex)->image()->info().extent;\n"
        "        if (m_probeBuf == nullptr || m_probeExtent.width != de.width\n"
        "         || m_probeExtent.height != de.height) {\n"
        "          DxvkBufferCreateInfo pbi;\n"
        "          pbi.size   = VkDeviceSize(de.width) * de.height * 4;\n"
        "          pbi.usage  = VK_BUFFER_USAGE_TRANSFER_DST_BIT;\n"
        "          pbi.stages = VK_PIPELINE_STAGE_TRANSFER_BIT;\n"
        "          pbi.access = VK_ACCESS_TRANSFER_WRITE_BIT;\n"
        "          m_probeBuf = m_device->createBuffer(pbi,\n"
        "            VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);\n"
        "          m_probeExtent = { de.width, de.height };\n"
        "        }\n"
        "        m_context->copyImageToBuffer(m_probeBuf, 0, 16, 16,\n"
        "          m_imageViews.at(imageIndex)->image(),\n"
        "          VkImageSubresourceLayers { VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1 },\n"
        "          VkOffset3D { 0, 0, 0 }, de);\n"
        "        m_probePending = true;\n"
        "      }\n"
        "#endif\n")

# the swap chain must be readable for the presented-image probe (only where the surface allows it)
replace("src/vulkan/vulkan_presenter.cpp",
        "    swapInfo.imageUsage             = VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT\n"
        "                                    | VK_IMAGE_USAGE_TRANSFER_DST_BIT;\n",
        "    swapInfo.imageUsage             = VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT\n"
        "                                    | VK_IMAGE_USAGE_TRANSFER_DST_BIT;\n"
        "#ifdef __ANDROID__\n"
        "    if (getenv(\"HP_BACKBUFFER_PROBE\") && (caps.supportedUsageFlags & VK_IMAGE_USAGE_TRANSFER_SRC_BIT))\n"
        "      swapInfo.imageUsage |= VK_IMAGE_USAGE_TRANSFER_SRC_BIT;\n"
        "#endif\n")

# ---- Draw state probe (HP_DRAW_PROBE) --------------------------------------------------------
# Issue #2's frame probe shows thousands of draw calls and a completely empty back buffer, so the
# question is whether DXVK issues the draws at all and in which state. Logs the first ten draws
# (topology, render target, viewport, shaders bound) and every draw that DXVK's state machine
# refuses to emit.
DC = "src/dxvk/dxvk_context.cpp"
replace(DC, '#include "dxvk_context.h"\n',
        '#include "dxvk_context.h"\n'
        '\n'
        '#ifdef __ANDROID__\n'
        'extern "C" void w64_log(const char* fmt, ...);\n'
        '#endif\n', 1)
replace(DC, "    if (this->commitGraphicsState<false, false>()) {\n"
            "      m_cmd->cmdDraw(\n"
            "        vertexCount, instanceCount,\n"
            "        firstVertex, firstInstance);\n"
            "    }\n",
        "#ifdef __ANDROID__\n"
        "    {\n"
        "      static int s_drawProbe = 0;\n"
        "      if (s_drawProbe < 10 && getenv(\"HP_DRAW_PROBE\")) {\n"
        "        s_drawProbe++;\n"
        "        auto& rt = m_state.om.renderTargets.color[0];\n"
        "        w64_log(\"[draw] #%d %u verts topo %d rt %dx%d vp %.0fx%.0f@%.0f,%.0f vs %d fs %d\",\n"
        "          s_drawProbe, vertexCount, int(m_state.gp.state.ia.primitiveTopology()),\n"
        "          rt.view.ptr() ? int(rt.view->imageInfo().extent.width) : -1,\n"
        "          rt.view.ptr() ? int(rt.view->imageInfo().extent.height) : -1,\n"
        "          m_state.vp.viewports[0].width, m_state.vp.viewports[0].height,\n"
        "          m_state.vp.viewports[0].x, m_state.vp.viewports[0].y,\n"
        "          int(m_state.gp.shaders.vs.ptr() != nullptr),\n"
        "          int(m_state.gp.shaders.fs.ptr() != nullptr));\n"
        "      }\n"
        "    }\n"
        "#endif\n"
        "    bool hpEmitted = this->commitGraphicsState<false, false>();\n"
        "#ifdef __ANDROID__\n"
        "    if (!hpEmitted) {\n"
        "      static int s_drawSkipped = 0;\n"
        "      if (s_drawSkipped < 10 && getenv(\"HP_DRAW_PROBE\")) {\n"
        "        s_drawSkipped++;\n"
        "        w64_log(\"[draw] DXVK state machine skipped a draw of %u vertices\", vertexCount);\n"
        "      }\n"
        "    }\n"
        "#endif\n"
        "    if (hpEmitted) {\n"
        "      m_cmd->cmdDraw(\n"
        "        vertexCount, instanceCount,\n"
        "        firstVertex, firstInstance);\n"
        "    }\n"
        "#ifdef __ANDROID__\n"
        "    if (hpEmitted) g_hpDrawsEmitted++; else g_hpDrawsSkipped++;\n"
        "#endif\n")

# ---- Back buffer write probe (HP_DRAW_PROBE) --------------------------------------------------
# 0.3.1 shows the guest drawing into 480x270 and 1024x576 render targets while the 1280x576 D3D11
# back buffer stays exactly as CreateBackBuffer() cleared it (alpha 0 everywhere). So the question is
# whether anything ever binds/writes the back buffer at all, and through which operation. The image
# pointer is published here and checked in the context's RT bind / copy / blit / resolve paths.
DW = "src/dxvk/dxvk_context.cpp"
replace(DW, '#include "dxvk_context.h"\n',
        '#include "dxvk_context.h"\n'
        '\n'
        '#ifdef __ANDROID__\n'
        'extern "C" void w64_log(const char* fmt, ...);\n'
        'extern "C" void* g_hpBackbufferImage;\n'
        'void* g_hpSmallRtImage = nullptr;\n'
        'namespace dxvk {\n'
        'static inline bool hp_is_backbuffer(const Rc<DxvkImageView>& v) {\n'
        '  return v.ptr() && g_hpBackbufferImage\n'
        '      && v->image().ptr() == reinterpret_cast<DxvkImage*>(g_hpBackbufferImage);\n'
        '}\n'
        'static inline bool hp_is_backbuffer_image(const Rc<DxvkImage>& i) {\n'
        '  return i.ptr() && g_hpBackbufferImage\n'
        '      && i.ptr() == reinterpret_cast<DxvkImage*>(g_hpBackbufferImage);\n'
        '}\n'
        'extern "C" uint64_t g_hpDrawsEmitted = 0;\n'
        'extern "C" uint64_t g_hpDrawsSkipped = 0;\n'
        'static Rc<DxvkImageView> g_hpSmallRtView;\n'
        'static void hp_note_image_write(const char* what, const Rc<DxvkImage>& img) {\n'
        '  if (hp_is_backbuffer_image(img)) {\n'
        '    static int s_n = 0;\n'
        '    if (s_n < 5) { s_n++; w64_log(\"[draw] %s writes the back buffer\", what); }\n'
        '  }\n'
        '}\n'
        '}\n'
        '#endif\n', 1)

# publish the back buffer image pointer + log that it was cleared
replace("src/d3d11/d3d11_swapchain.cpp",
        "    m_swapImage = GetCommonTexture(m_backBuffer)->GetImage();\n",
        "    m_swapImage = GetCommonTexture(m_backBuffer)->GetImage();\n"
        "#ifdef __ANDROID__\n"
        "    g_hpBackbufferImage = m_swapImage.ptr();\n"
        "    w64_log(\"[draw] back buffer is %ux%u samples %u fmt %d (created and cleared to 0,0,0,0)\",\n"
        "      m_swapImage->info().extent.width, m_swapImage->info().extent.height,\n"
        "      unsigned(m_swapImage->info().sampleCount), int(m_swapImage->info().format));\n"
        "#endif\n")

replace("src/d3d11/d3d11_swapchain.cpp",
        '#include "d3d11_swapchain.h"\n',
        '#include "d3d11_swapchain.h"\n'
        '\n'
        '#ifdef __ANDROID__\n'
        'extern "C" void* g_hpBackbufferImage;\n'
        'extern void* g_hpSmallRtImage;\n'
        'extern "C" uint64_t g_hpDrawsEmitted;\n'
        'extern "C" uint64_t g_hpDrawsSkipped;\n'
        '#endif\n', 1)

# RT binding of the back buffer
replace(DW, "    // Set up default render pass ops\n    m_state.om.renderTargets = targets;\n",
        "    // Set up default render pass ops\n    m_state.om.renderTargets = targets;\n"
        "#ifdef __ANDROID__\n"
        "    if (getenv(\"HP_DRAW_PROBE\") && hp_is_backbuffer(targets.color[0].view)) {\n"
        "      static int s_bind = 0;\n"
        "      if (s_bind < 5) { s_bind++; w64_log(\"[draw] back buffer bound as render target\"); }\n"
        "    }\n"
        "    if (targets.color[0].view.ptr() && !hp_is_backbuffer(targets.color[0].view)) {\n"
        "      auto hpInfo = targets.color[0].view->imageInfo();\n"
        "      if (hpInfo.extent.width <= 1024 && hpInfo.extent.height <= 1024) {\n"
        "        g_hpSmallRtView = targets.color[0].view;  // keeps the image alive for the probe\n"
        "        g_hpSmallRtImage = targets.color[0].view->image().ptr();\n"
        "      }\n"
        "    }\n"
        "#endif\n")

# draw into the back buffer
replace(DW, "    if (hpEmitted) {\n      m_cmd->cmdDraw(\n",
        "#ifdef __ANDROID__\n"
        "    if (hpEmitted && getenv(\"HP_DRAW_PROBE\")\n"
        "     && hp_is_backbuffer(m_state.om.renderTargets.color[0].view)) {\n"
        "      static int s_drawBB = 0;\n"
        "      if (s_drawBB < 5) { s_drawBB++; w64_log(\"[draw] draw into the back buffer\"); }\n"
        "    }\n"
        "#endif\n"
        "    if (hpEmitted) {\n      m_cmd->cmdDraw(\n")


# Copies/blits/resolves that write the back buffer: if the engine composites the application surface
# with CopyResource/StretchRect instead of a draw, it shows up here (issue #2).
_HP_DST_HOOK = '#ifdef __ANDROID__\n    hp_note_image_write("%s", dstImage);\n#endif\n'

replace(DW,
        "    this->prepareImage(m_execBarriers, dstImage, vk::makeSubresourceRange(region.dstSubresource));\n",
        _HP_DST_HOOK % "blitImage" +
        "    this->prepareImage(m_execBarriers, dstImage, vk::makeSubresourceRange(region.dstSubresource));\n", 1)
replace(DW,
        "    if (this->copyImageClear(dstImage, dstSubresource, dstOffset, extent, srcImage, srcSubresource))\n",
        _HP_DST_HOOK % "copyImage" +
        "    if (this->copyImageClear(dstImage, dstSubresource, dstOffset, extent, srcImage, srcSubresource))\n", 1)
replace(DW,
        "    if (format == VK_FORMAT_UNDEFINED)\n",
        _HP_DST_HOOK % "resolveImage" +
        "    if (format == VK_FORMAT_UNDEFINED)\n", 1)


# ---- Diagnostic test pattern (HP_TEST_PATTERN) ----------------------------------------------
# Splits "the swap chain never reaches the panel" from "DXVK blits a black image": with
# HP_TEST_PATTERN set (launcher: 'Test pattern'), the game frame is replaced by a magenta clear
# of the swap chain image. Magenta on screen => the WSI works and the blit is the problem;
# still black => the surface/compositor path is broken.
SW_PRE = "src/d3d11/d3d11_swapchain.cpp"
replace(SW_PRE, "      m_blitter->presentImage(m_context.ptr(),\n        m_imageViews.at(imageIndex), VkRect2D(),\n        m_swapImageView, VkRect2D());\n",
        "      static const bool s_testPattern = getenv(\"HP_TEST_PATTERN\") != nullptr;\n"
        "      static int s_testFrames = 0;\n"
        "      if (s_testPattern && s_testFrames++ < 600) {\n"
        "        if (s_testFrames == 1)\n"
        "          Logger::warn(\"hp: HP_TEST_PATTERN active - presenting a magenta test image\");\n"
        "        VkClearValue clear;\n"
        "        clear.color = { { 1.0f, 0.0f, 1.0f, 1.0f } };\n"
        "        m_context->clearImageView(m_imageViews.at(imageIndex), VkOffset3D(),\n"
        "          VkExtent3D { info.imageExtent.width, info.imageExtent.height, 1 },\n"
        "          VK_IMAGE_ASPECT_COLOR_BIT, clear);\n"
        "      } else if (getenv(\"HP_PRESENT_SRC_FILL\") && atoi(getenv(\"HP_PRESENT_SRC_FILL\")) >= 5) {\n"
        "      // Mode 5 (issue #1/#2): does ANY write to a DXVK-allocated image land? Clears the swap\n"
        "      // chain image magenta, the D3D11 back buffer green, reads both back synchronously (wait\n"
        "      // for idle), then hardware-blits back buffer -> swap chain image and reads the\n"
        "      // destination again. The panel then shows the verdict as a steady colour (blitter\n"
        "      // skipped): white = all three landed, cyan = clears land but the hw blit does not,\n"
        "      // red = the back buffer clear does not land, yellow = swap chain readback broken.\n"
        "      static int s_m5Frame = 0;\n"
        "      static bool s_m5Done = false;\n"
        "      static VkClearValue s_m5Color = { };\n"
        "      s_m5Frame++;\n"
        "      if (!s_m5Done && s_m5Frame >= 30) {\n"
        "        Rc<DxvkImage> dstImg = m_imageViews.at(imageIndex)->image();\n"
        "        Rc<DxvkImage> srcImg = m_swapImageView->image();\n"
        "        VkExtent3D de = dstImg->info().extent;\n"
        "        VkExtent3D se = srcImg->info().extent;\n"
        "        DxvkBufferCreateInfo bi;\n"
        "        bi.usage  = VK_BUFFER_USAGE_TRANSFER_DST_BIT;\n"
        "        bi.stages = VK_PIPELINE_STAGE_TRANSFER_BIT;\n"
        "        bi.access = VK_ACCESS_TRANSFER_WRITE_BIT;\n"
        "        bi.size   = VkDeviceSize(de.width) * de.height * 4;\n"
        "        auto rb1 = m_device->createBuffer(bi, VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);\n"
        "        bi.size   = VkDeviceSize(se.width) * se.height * 4;\n"
        "        auto rb2 = m_device->createBuffer(bi, VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);\n"
        "        bi.size   = VkDeviceSize(de.width) * de.height * 4;\n"
        "        auto rb3 = m_device->createBuffer(bi, VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);\n"
        "        Logger::warn(str::format(\"hp: mode5 dst \", de.width, \"x\", de.height,\n"
        "          \" samples \", uint32_t(dstImg->info().sampleCount), \" fmt \", uint32_t(dstImg->info().format),\n"
        "          \" | src \", se.width, \"x\", se.height, \" samples \", uint32_t(srcImg->info().sampleCount),\n"
        "          \" fmt \", uint32_t(srcImg->info().format)));\n"
        "        VkClearValue mc; mc.color = { { 1.0f, 0.0f, 1.0f, 1.0f } };\n"
        "        VkClearValue gc; gc.color = { { 0.0f, 1.0f, 0.0f, 1.0f } };\n"
        "        VkImageSubresourceLayers sl = { VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1 };\n"
        "        m_context->clearImageView(m_imageViews.at(imageIndex), VkOffset3D(), de,\n"
        "          VK_IMAGE_ASPECT_COLOR_BIT, mc);\n"
        "        m_context->copyImageToBuffer(rb1, 0, 16, 16, dstImg, sl, VkOffset3D { 0, 0, 0 }, de);\n"
        "        m_context->clearImageView(m_swapImageView, VkOffset3D(), se,\n"
        "          VK_IMAGE_ASPECT_COLOR_BIT, gc);\n"
        "        m_context->copyImageToBuffer(rb2, 0, 16, 16, srcImg, sl, VkOffset3D { 0, 0, 0 }, se);\n"
        "        VkImageBlit blit = { };\n"
        "        blit.srcSubresource = sl;\n"
        "        blit.srcOffsets[0] = { 0, 0, 0 };\n"
        "        blit.srcOffsets[1] = { int32_t(se.width), int32_t(se.height), 1 };\n"
        "        blit.dstSubresource = sl;\n"
        "        blit.dstOffsets[0] = { 0, 0, 0 };\n"
        "        blit.dstOffsets[1] = { int32_t(de.width), int32_t(de.height), 1 };\n"
        "        VkComponentMapping idMap = { VK_COMPONENT_SWIZZLE_IDENTITY, VK_COMPONENT_SWIZZLE_IDENTITY,\n"
        "          VK_COMPONENT_SWIZZLE_IDENTITY, VK_COMPONENT_SWIZZLE_IDENTITY };\n"
        "        m_context->blitImage(dstImg, idMap, srcImg, idMap, blit, VK_FILTER_NEAREST);\n"
        "        m_context->copyImageToBuffer(rb3, 0, 16, 16, dstImg, sl, VkOffset3D { 0, 0, 0 }, de);\n"
        "        m_device->submitCommandList(m_context->endRecording(), VK_NULL_HANDLE, VK_NULL_HANDLE);\n"
        "        m_device->waitForIdle();\n"
        "        const uint8_t* p1 = reinterpret_cast<const uint8_t*>(rb1->mapPtr(0));\n"
        "        const uint8_t* p2 = reinterpret_cast<const uint8_t*>(rb2->mapPtr(0));\n"
        "        const uint8_t* p3 = reinterpret_cast<const uint8_t*>(rb3->mapPtr(0));\n"
        "        hp_dump_frame(\"mode5 dst after clear\", p1, de.width, de.height);\n"
        "        hp_dump_frame(\"mode5 src after clear\", p2, se.width, se.height);\n"
        "        hp_dump_frame(\"mode5 dst after blit\", p3, de.width, de.height);\n"
        "        bool ok1 = p1[2] > 200 && p1[0] > 200 && p1[1] < 50;\n"
        "        bool ok2 = p2[1] > 200 && p2[2] < 50 && p2[0] < 50;\n"
        "        bool ok3 = p3[1] > 200 && p3[2] < 50;\n"
        "        const char* verdict = !ok1 ? \"yellow\" : !ok2 ? \"red\" : !ok3 ? \"cyan\" : \"white\";\n"
        "        Logger::warn(str::format(\"hp: mode5 verdict \", verdict, \" (dst clear \", int(ok1),\n"
        "          \" src clear \", int(ok2), \" hw blit \", int(ok3), \")\"));\n"
        "        if (!ok1)      s_m5Color.color = { { 1.0f, 1.0f, 0.0f, 1.0f } };\n"
        "        else if (!ok2) s_m5Color.color = { { 1.0f, 0.0f, 0.0f, 1.0f } };\n"
        "        else if (!ok3) s_m5Color.color = { { 0.0f, 1.0f, 1.0f, 1.0f } };\n"
        "        else           s_m5Color.color = { { 1.0f, 1.0f, 1.0f, 1.0f } };\n"
        "        s_m5Done = true;\n"
        "        m_context->beginRecording(m_device->createCommandList());\n"
        "      }\n"
        "      m_context->clearImageView(m_imageViews.at(imageIndex), VkOffset3D(),\n"
        "        VkExtent3D { info.imageExtent.width, info.imageExtent.height, 1 },\n"
        "        VK_IMAGE_ASPECT_COLOR_BIT, s_m5Color);\n"
        "      } else {\n"
        "      // Present-stage classification (issue #1/#2). Mode 1: green source only. Mode 2: paint\n"
        "      // the destination magenta as well, so the screen alone tells what the blit did -\n"
        "      // magenta left => the blit never ran, black => it ran and sampled zeros, green => fine.\n"
        "      static const int s_fillMode = getenv(\"HP_PRESENT_SRC_FILL\")\n"
        "        ? atoi(getenv(\"HP_PRESENT_SRC_FILL\")) : 0;\n"
        "      static int s_fillLog = 0;\n"
        "      if (s_fillMode > 0) {\n"
        "        if (s_fillLog++ < 3)\n"
        "          Logger::warn(str::format(\"hp: HP_PRESENT_SRC_FILL mode \", s_fillMode,\n"
        "            \": source green\", s_fillMode > 1 ? \", destination magenta\" : \"\"));\n"
        "        if (s_fillMode > 1) {\n"
        "          VkClearValue mc;\n"
        "          mc.color = { { 1.0f, 0.0f, 1.0f, 1.0f } };\n"
        "          m_context->clearImageView(m_imageViews.at(imageIndex), VkOffset3D(),\n"
        "            VkExtent3D { info.imageExtent.width, info.imageExtent.height, 1 },\n"
        "            VK_IMAGE_ASPECT_COLOR_BIT, mc);\n"
        "        }\n"
        "        VkClearValue gc;\n"
        "        gc.color = { { 0.0f, 1.0f, 0.0f, 1.0f } };\n"
        "        VkExtent3D ge = m_swapImageView->image()->info().extent;\n"
        "        m_context->clearImageView(m_swapImageView, VkOffset3D(), ge,\n"
        "          VK_IMAGE_ASPECT_COLOR_BIT, gc);\n"
        "      }\n"
        "      if (s_fillMode > 2) {\n"
        "        // Mode 3: present through vkCmdBlitImage - no shader, no descriptors. Tells whether the\n"
        "        // hardware blit path writes the swap chain image while the shader blit does not.\n"
        "        VkExtent3D sse3 = m_swapImageView->image()->info().extent;\n"
        "        VkImageBlit blit = { };\n"
        "        blit.srcSubresource = { VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1 };\n"
        "        blit.srcOffsets[0] = { 0, 0, 0 };\n"
        "        blit.srcOffsets[1] = { int32_t(sse3.width), int32_t(sse3.height), 1 };\n"
        "        blit.dstSubresource = { VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1 };\n"
        "        blit.dstOffsets[0] = { 0, 0, 0 };\n"
        "        blit.dstOffsets[1] = { int32_t(info.imageExtent.width), int32_t(info.imageExtent.height), 1 };\n"
        "        VkComponentMapping idMap = { VK_COMPONENT_SWIZZLE_IDENTITY, VK_COMPONENT_SWIZZLE_IDENTITY,\n"
        "          VK_COMPONENT_SWIZZLE_IDENTITY, VK_COMPONENT_SWIZZLE_IDENTITY };\n"
        "        m_context->blitImage(m_imageViews.at(imageIndex)->image(), idMap,\n"
        "          m_swapImageView->image(), idMap, blit, VK_FILTER_NEAREST);\n"
        "      } else {\n"
        "      m_blitter->presentImage(m_context.ptr(),\n        m_imageViews.at(imageIndex), VkRect2D(),\n"
        "        m_swapImageView, VkRect2D());\n"
        "      }\n"
        "      }\n")

# ---- Opaque present: alpha 1.0 regardless of the back buffer alpha ----------------------------
# GameMaker never writes a meaningful alpha into its back buffer; INHERIT then composites nothing.
for shader in ("dxvk_present_frag.frag", "dxvk_present_frag_blit.frag",
               "dxvk_present_frag_ms.frag", "dxvk_present_frag_ms_amd.frag"):
    path = f"src/dxvk/shaders/{shader}"
    original = (args.output / path).read_text()
    if "o_color.a = 1.0f;" in original:
        continue
    body = original.replace("  o_color = vec4(\n    texture(s_gamma, o_color.r).r,\n"
                            "    texture(s_gamma, o_color.g).g,\n"
                            "    texture(s_gamma, o_color.b).b,\n"
                            "    o_color.a);\n",
                            "  o_color = vec4(\n    texture(s_gamma, o_color.r).r,\n"
                            "    texture(s_gamma, o_color.g).g,\n"
                            "    texture(s_gamma, o_color.b).b,\n"
                            "    1.0f);\n")
    body = body.replace("  o_color.a = o_color.a;\n", "")
    # final: force the alpha channel before the closing brace of main()
    idx = body.rindex("}")
    body = body[:idx] + "  o_color.a = 1.0f;  // HP: opaque present (Mali/INHERIT, issue #2)\n" + body[idx:]
    (args.output / path).write_text(body)

(args.output / "version.h").write_text('#define DXVK_VERSION "native-1.9.2b-hp-android"\n')
(args.output / "PINNED_REVISION").write_text(PIN + "\n")
(args.output / "PREPARE_SHA256").write_text(hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest() + "\n")
print("Prepared DXVK", PIN, "->", args.output)
