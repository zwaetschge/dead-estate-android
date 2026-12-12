#!/usr/bin/env python3
"""Verify 16 KiB page alignment of every shared library in an APK (Android 15/16 requirement).

zipalign only checks where the *uncompressed* .so starts inside the archive; it cannot see the
ELF program headers, so a library built without `-Wl,-z,max-page-size=16384` passes zipalign and
still fails to load on a 16 KiB-page device. For each PT_LOAD segment this checks
  * p_align >= 16384, and
  * p_offset % 16384 == p_vaddr % 16384   (congruence, as required by the bionic loader).

Usage: tools/check_elf_16k.py <apk|lib.so> [...]   (exit 1 on any violation)
"""
import struct
import sys
import zipfile

PAGE = 16384
PT_LOAD = 1
ET_DYN = 3


def check_elf(name, data, problems):
    if data[:4] != b"\x7fELF" or data[4] != 2:
        problems.append(f"{name}: not a 64-bit ELF")
        return []
    (e_type,) = struct.unpack_from("<H", data, 16)
    phoff, = struct.unpack_from("<Q", data, 32)
    phentsize, phnum = struct.unpack_from("<HH", data, 54)
    segments = []
    for i in range(phnum):
        base = phoff + i * phentsize
        p_type, = struct.unpack_from("<I", data, base)
        if p_type != PT_LOAD:
            continue
        p_offset, p_vaddr = struct.unpack_from("<QQ", data, base + 8)
        p_align, = struct.unpack_from("<Q", data, base + 48)
        ok = p_align >= PAGE and (p_offset - p_vaddr) % PAGE == 0
        segments.append((p_offset, p_vaddr, p_align, ok))
        if not ok:
            problems.append(
                f"{name}: PT_LOAD off=0x{p_offset:x} vaddr=0x{p_vaddr:x} p_align={p_align} "
                f"(offset-vaddr mod {PAGE} = {(p_offset - p_vaddr) % PAGE})")
    if e_type != ET_DYN:
        problems.append(f"{name}: not a shared object (e_type={e_type})")
    return segments


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    problems = []
    checked = 0
    for apk in argv[1:]:
        if zipfile.is_zipfile(apk):
            with zipfile.ZipFile(apk) as z:
                libs = [n for n in z.namelist() if n.endswith(".so")]
                if not libs:
                    problems.append(f"{apk}: contains no shared libraries")
                blobs = [(n, z.read(n)) for n in sorted(libs)]
        else:
            with open(apk, "rb") as f:
                blobs = [(apk, f.read())]
        for name, data in blobs:
            checked += 1
            for off, vaddr, align, ok in check_elf(name, data, problems):
                print(f"  {name}: PT_LOAD off=0x{off:x} vaddr=0x{vaddr:x} "
                      f"p_align={align} {'ok' if ok else 'FAIL'}")
    print(f"16 KiB ELF check: {checked} libraries, {len(problems)} problem(s)")
    for p in problems:
        print(f"  FAIL {p}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
