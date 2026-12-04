/*
 * modules_lazy.c - Clean-room module layout table for Lazy JIT builds (ZERO generated game code).
 *
 * Only specifies the filenames and fixed non-overlapping load addresses of the user's own
 * PC installation. Imports and function code are parsed and JIT-compiled directly from the
 * user's PE files on-device at runtime.
 */
#ifdef W64_LAZY_JIT
#include "w64_gen.h"

static const uint32_t k_zero_disp = 0;

const w64_modspec_t w64_modspecs[] = {
    { "Dead Estate", "Dead Estate.exe", 0x140000000ull, NULL, &k_zero_disp, NULL, 0 },
};

const int w64_nmodspecs = (int)(sizeof(w64_modspecs) / sizeof(w64_modspecs[0]));
#endif /* W64_LAZY_JIT */
