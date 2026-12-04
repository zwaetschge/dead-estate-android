#!/usr/bin/env python3
"""Original procedural launcher icon (haunted gothic manor under a full moon with crosshair)
for all Android mipmap densities. Pure Python (zero external deps, zero game assets).
usage: make_icon.py <res dir>"""
import math, os, struct, sys, zlib

def write_png(path, w, h, rgba):
    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xFFFFFFFF)
    raw = bytearray()
    row = w * 4
    for y in range(h):
        raw.append(0)
        raw.extend(rgba[y * row:(y + 1) * row])
    png = b'\x89PNG\r\n\x1a\n'
    png += chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0))
    png += chunk(b'IDAT', zlib.compress(bytes(raw), 9))
    png += chunk(b'IEND', b'')
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with open(path, 'wb') as f:
        f.write(png)

def render(size):
    out = bytearray(size * size * 4)
    s = size / 512.0
    for y in range(size):
        for x in range(size):
            px, py = (x + 0.5) / s, (y + 0.5) / s
            # Rounded square clip
            bx = max(16 + 108 - px, px - (496 - 108), 0.0)
            by = max(16 + 108 - py, py - (496 - 108), 0.0)
            if bx * bx + by * by > 108 * 108:
                continue
            # Deep twilight night sky gradient
            t = max(0.0, min(1.0, py / 512.0))
            r = int(20 + 28 * t)
            g = int(14 + 14 * t)
            b = int(46 + 24 * t)
            a = 255

            # Pale full moon upper-right
            md = math.hypot(px - 348.0, py - 148.0)
            if md < 86.0:
                r, g, b = 236, 232, 206
                if math.hypot(px - 328.0, py - 134.0) < 18.0 or math.hypot(px - 372.0, py - 168.0) < 13.0:
                    r, g, b = 204, 198, 174
            elif md < 120.0:
                glow = (1.0 - (md - 86.0) / 34.0) * 0.28
                r = min(255, int(r + 180 * glow))
                g = min(255, int(g + 170 * glow))
                b = min(255, int(b + 140 * glow))

            # Gothic haunted mansion silhouette
            in_house = False
            # Main body
            if 108 <= px <= 404 and 245 <= py <= 496:
                in_house = True
            # Center tower
            if 204 <= px <= 308 and 164 <= py <= 260:
                in_house = True
            # Center spire roof
            if 168 <= px <= 344 and 92 <= py <= 168:
                half = (py - 92.0) * (88.0 / 76.0)
                if abs(px - 256.0) <= half:
                    in_house = True
            # Left & right gables
            for gx in (148.0, 364.0):
                if 185 <= py <= 248 and abs(px - gx) <= (py - 185.0) * 0.85:
                    in_house = True
            if in_house:
                r, g, b = 16, 14, 28
                # Glowing crimson/amber windows
                wins = [
                    (236, 188, 276, 234),
                    (136, 282, 176, 336),
                    (336, 282, 376, 336),
                    (136, 372, 176, 424),
                    (336, 372, 376, 424),
                ]
                for x0, y0, x1, y1 in wins:
                    if x0 <= px <= x1 and y0 <= py <= y1:
                        # Window mullions
                        if abs(px - (x0 + x1) * 0.5) < 3.5 or abs(py - (y0 + y1) * 0.5) < 3.5:
                            r, g, b = 22, 16, 30
                        else:
                            r, g, b = 248, 198, 72
                # Arched crimson front door
                if 224 <= px <= 288 and 372 <= py <= 496:
                    if py >= 404 or math.hypot(px - 256.0, py - 404.0) <= 32.0:
                        r, g, b = 168, 36, 52

            # Subtle twin-stick crosshair emblem over lower-center-right
            cx, cy = 256.0, 314.0
            cd = math.hypot(px - cx, py - cy)
            if (38.0 <= cd <= 48.0 and (abs(px - cx) > 9.0 or abs(py - cy) > 9.0)) \
               or (abs(px - cx) <= 4.5 and 18.0 <= abs(py - cy) <= 58.0) \
               or (abs(py - cy) <= 4.5 and 18.0 <= abs(px - cx) <= 58.0):
                r, g, b = 242, 74, 88

            idx = (y * size + x) * 4
            out[idx:idx + 4] = bytes((r, g, b, a))
    return out

def main():
    res = sys.argv[1]
    sizes = {'mdpi': 48, 'hdpi': 72, 'xhdpi': 96, 'xxhdpi': 144, 'xxxhdpi': 192}
    for k, sz in sizes.items():
        write_png(f'{res}/mipmap-{k}/ic_launcher.png', sz, sz, render(sz))
    write_png('docs/icon_512.png', 512, 512, render(512))

if __name__ == '__main__':
    main()
