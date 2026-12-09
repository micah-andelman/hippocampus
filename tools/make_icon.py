"""Draw the Hippocampus icon (a brain made of points) and save it as assets/hippocampus.ico. Standard library only.

Run: python tools/make_icon.py
"""
import math
import random
import struct
import zlib
from pathlib import Path

SIZE = 256
NIGHT = (14, 20, 32)
COLORS = {"stem": (224, 161, 94), "frontal": (239, 111, 108), "cerebellum": (92, 200, 194),
          "temporal": (176, 140, 240), "parietal": (106, 169, 255), "occipital": (168, 214, 114)}


def ell(x, y, z, c, r):
    return ((x - c[0]) / r[0]) ** 2 + ((y - c[1]) / r[1]) ** 2 + ((z - c[2]) / r[2]) ** 2


def brain_points(count, rnd):
    pts = []
    while len(pts) < count:
        if rnd.random() < 0.05:
            t, ang = rnd.random(), rnd.random() * math.tau
            rad = (0.15 - 0.075 * t) * math.sqrt(rnd.random())
            pts.append((-0.12 - 0.22 * t + math.cos(ang) * rad, -0.25 - 0.87 * t, math.sin(ang) * rad, "stem"))
            continue
        x, y, z = rnd.uniform(-1.05, 1.05), rnd.uniform(-0.75, 0.9), rnd.uniform(-0.82, 0.82)
        region = None
        if ell(x, y, z, (0, 0.18, 0), (1.02, 0.66, 0.80)) <= 1 and y > -0.24:
            region = "frontal" if x > 0.2 else "occipital" if x < -0.55 else "parietal"
        if ell(x, y, abs(z), (0.18, -0.30, 0.50), (0.52, 0.24, 0.26)) <= 1 and (region is None or (y < -0.1 and abs(z) > 0.3)):
            region = "temporal"
        if region is None and ell(x, y, z, (-0.60, -0.42, 0), (0.36, 0.25, 0.52)) <= 1:
            region = "cerebellum"
        if region:
            pts.append((x, y, z, region))
    return pts


def render():
    rnd = random.Random(5)
    px = [[list(NIGHT) for _ in range(SIZE)] for _ in range(SIZE)]
    scale, cx, cy = 104, 128, 112
    for x, y, z, region in brain_points(1500, rnd):
        sx, sy = cx - x * scale, cy - y * scale          # facing left, like the app
        big = rnd.random() < 0.06
        radius, strength = (5.0, 1.0) if big else (2.1, 0.55)
        color = COLORS[region]
        for j in range(int(sy - radius - 1), int(sy + radius + 2)):
            for i in range(int(sx - radius - 1), int(sx + radius + 2)):
                if 0 <= i < SIZE and 0 <= j < SIZE:
                    fall = max(0.0, 1 - math.hypot(i - sx, j - sy) / radius) ** 1.5 * strength
                    for k in range(3):
                        px[j][i][k] = min(255, px[j][i][k] + color[k] * fall)
    rows = bytearray()
    corner = 44
    for j in range(SIZE):
        rows.append(0)
        for i in range(SIZE):
            dx = max(corner - i, i - (SIZE - 1 - corner), 0)
            dy = max(corner - j, j - (SIZE - 1 - corner), 0)
            alpha = int(255 * max(0.0, min(1.0, corner + 0.5 - math.hypot(dx, dy))))   # rounded square
            rows += bytes((int(px[j][i][0]), int(px[j][i][1]), int(px[j][i][2]), alpha))
    return bytes(rows)


def png(raw):
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


if __name__ == "__main__":
    image = png(render())
    out = Path(__file__).resolve().parents[1] / "assets" / "hippocampus.ico"
    out.write_bytes(struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(image), 22) + image)
    out.with_name("icon.png").write_bytes(image)
    print(out)
