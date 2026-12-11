#!/usr/bin/env python3
"""Generate placeholder sprite sheets for example/assets (stdlib only).

Produces:
  terrain.png - 64x32 grid sheet: floor tiles
  walls.png   - 64x96 grid sheet: edge walls (ne/nw variants) and doors (closed/open)
  props.png   - 64x96 grid sheet: objects that stand on a tile
  pillar.png  - a standalone single-sprite image (64x112)

Sprite convention: the tile the sprite stands on occupies the bottom 64x32 of the
frame, so the default anchor (w/2, h-16) is the tile centre.
"""
import random
import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "example" / "assets"


class Image:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.px = [[(0, 0, 0, 0)] * w for _ in range(h)]

    def set(self, x, y, rgba):
        if 0 <= x < self.w and 0 <= y < self.h:
            self.px[y][x] = rgba

    def save(self, path):
        raw = b"".join(b"\x00" + bytes(c for p in row for c in p) for row in self.px)

        def chunk(tag, data):
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

        ihdr = struct.pack(">IIBBBBB", self.w, self.h, 8, 6, 0, 0, 0)
        path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
                         + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def color(rgb, f, rng, noise=0.05):
    f += rng.uniform(-noise, noise)
    return tuple(max(0, min(255, int(c * f))) for c in rgb) + (255,)


def inside(px, py, pts):
    """Even-odd point-in-polygon test."""
    hit = False
    for i in range(len(pts)):
        (x1, y1), (x2, y2) = pts[i], pts[i - 1]
        if (y1 > py) != (y2 > py) and px < (x2 - x1) * (py - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def poly(img, ox, oy, pts, rgb, f, rng, pattern=None):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    for y in range(int(min(ys)), int(max(ys)) + 1):
        for x in range(int(min(xs)), int(max(xs)) + 1):
            if inside(x + 0.5, y + 0.5, pts):
                g = f
                if pattern == "bricks" and ((y % 8 == 0) or ((x + (y // 8) * 6) % 12 == 0)):
                    g *= 0.72
                if pattern == "stones" and ((y % 10 == 0) or ((x + (y // 10) * 9) % 18 == 0)):
                    g *= 0.65
                if pattern == "planks" and x % 6 == 0:
                    g *= 0.75
                img.set(ox + x, oy + y, color(rgb, g, rng))


def add(a, b, k=1.0):
    return (a[0] + b[0] * k, a[1] + b[1] * k)


# ------------------------------------------------------------------ floors

def floor_tile(img, ox, oy, rgb, seed, pattern=None):
    rng = random.Random(seed)
    for y in range(32):
        for x in range(64):
            d = abs(x + 0.5 - 32) / 32 + abs(y + 0.5 - 16) / 16
            if d > 1:
                continue
            f = 0.78 if d > 0.93 else 1.0
            if pattern == "planks" and (x + 2 * y) % 16 < 1:
                f = 0.75
            if pattern == "stones" and (x % 8 == 0 or y % 4 == 0) and (x // 8 + y // 4) % 2 == 0:
                f = 0.7
            img.set(ox + x, oy + y, color(rgb, f, rng, 0.06))


# ------------------------------------------------------------------ edge walls

def edge_geometry(fh, edge):
    """Edge endpoints (back end, front end) and the inward thickness vector."""
    top = fh - 32                       # y of the tile's top vertex
    t = (32, top)
    if edge == "ne":
        return t, (64, top + 16), (-4, 2)    # inward = towards tile = down-left
    return t, (0, top + 16), (4, 2)          # nw: inward = down-right


def slab(img, ox, oy, a, b, d, height, rgb, rng, pattern=None):
    """A wall slab standing on segment a-b, thickness d, extruded up by height."""
    up = (0, -height)
    front = [add(a, d), add(b, d), add(add(b, d), up), add(add(a, d), up)]
    end = [b, add(b, d), add(add(b, d), up), add(b, up)]
    cap = [add(a, up), add(b, up), add(add(b, d), up), add(add(a, d), up)]
    poly(img, ox, oy, end, rgb, 0.6, rng)
    poly(img, ox, oy, front, rgb, 0.88, rng, pattern)
    poly(img, ox, oy, cap, rgb, 1.15, rng)


def lerp(a, b, k):
    return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k)


def wall(img, ox, oy, fh, edge, rgb, seed, pattern, height=60):
    a, b, d = edge_geometry(fh, edge)
    slab(img, ox, oy, a, b, d, height, rgb, random.Random(seed), pattern)


def door(img, ox, oy, fh, edge, wall_rgb, seed, is_open, height=60):
    rng = random.Random(seed)
    a, b, d = edge_geometry(fh, edge)
    wood = (140, 90, 45)
    door_h = height - 16
    p1, p2 = lerp(a, b, 0.22), lerp(a, b, 0.78)    # door opening between p1 and p2
    # posts and lintel (part of the wall)
    slab(img, ox, oy, a, p1, d, height, wall_rgb, rng, "bricks")
    slab(img, ox, oy, add(p1, (0, -door_h)), add(p2, (0, -door_h)), d, height - door_h, wall_rgb, rng, "bricks")
    if is_open:
        # panel swung inward, hinged at p1
        inward = (d[0] * 7, d[1] * 7)
        slab(img, ox, oy, add(p1, d), add(add(p1, d), inward), (1 if edge == "ne" else -1, 0), door_h, wood, rng,
             "planks")
    else:
        slab(img, ox, oy, p1, p2, (d[0] * 0.5, d[1] * 0.5), door_h, wood, rng, "planks")
    slab(img, ox, oy, p2, b, d, height, wall_rgb, rng, "bricks")


# ------------------------------------------------------------------ props

def cube(img, ox, oy, fh, a, height, rgb, seed, pattern=None):
    """Iso box whose base centre sits at the tile centre (32, fh-16)."""
    rng = random.Random(seed)
    cy = fh - 16
    top_c = (32, cy - height)
    top = [(32, top_c[1] - a / 2), (32 + a, top_c[1]), (32, top_c[1] + a / 2), (32 - a, top_c[1])]
    left = [top[3], top[2], add(top[2], (0, height)), add(top[3], (0, height))]
    right = [top[2], top[1], add(top[1], (0, height)), add(top[2], (0, height))]
    poly(img, ox, oy, left, rgb, 0.85, rng, pattern)
    poly(img, ox, oy, right, rgb, 0.62, rng, pattern)
    poly(img, ox, oy, top, rgb, 1.15, rng)


def main():
    OUT.mkdir(parents=True, exist_ok=True)

    terrain = Image(64 * 4, 32)
    floor_tile(terrain, 0, 0, (86, 150, 70), 1)
    floor_tile(terrain, 64, 0, (140, 140, 150), 2, "stones")
    floor_tile(terrain, 128, 0, (150, 105, 60), 3, "planks")
    floor_tile(terrain, 192, 0, (60, 110, 170), 4)
    terrain.save(OUT / "terrain.png")

    brick, stone = (165, 75, 60), (135, 135, 145)
    walls = Image(64 * 4, 96 * 2)
    wall(walls, 0, 0, 96, "ne", brick, 10, "bricks")
    wall(walls, 64, 0, 96, "nw", brick, 11, "bricks")
    wall(walls, 128, 0, 96, "ne", stone, 12, "stones")
    wall(walls, 192, 0, 96, "nw", stone, 13, "stones")
    door(walls, 0, 96, 96, "ne", brick, 14, False)
    door(walls, 64, 96, 96, "ne", brick, 15, True)
    door(walls, 128, 96, 96, "nw", brick, 16, False)
    door(walls, 192, 96, 96, "nw", brick, 17, True)
    walls.save(OUT / "walls.png")

    props = Image(64 * 2, 96)
    cube(props, 0, 0, 96, 20, 24, (170, 120, 60), 6, "planks")
    cube(props, 64, 0, 96, 22, 18, (50, 120, 50), 7)
    props.save(OUT / "props.png")

    pillar = Image(64, 112)
    cube(pillar, 0, 0, 112, 12, 84, (200, 200, 190), 8)
    pillar.save(OUT / "pillar.png")
    print(f"wrote sample sheets to {OUT}")


if __name__ == "__main__":
    main()
