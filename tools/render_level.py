#!/usr/bin/env python3
"""Render a level to a PNG preview without a browser (stdlib only).

    python tools/render_level.py example/levels/demo.json preview.png [--open-doors]

Supports only non-interlaced 8-bit RGBA PNGs (what tools/make_sample_assets.py
writes); use the editor for anything else.
"""
import argparse
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "renpy"))
sys.path.insert(0, str(ROOT / "tools"))

import isolevel  # noqa: E402
from make_sample_assets import Image  # noqa: E402

MARGIN, HEADROOM = 24, 112


def read_png(path):
    b = Path(path).read_bytes()
    w, h, depth, ctype = struct.unpack(">IIBB", b[16:26])
    if (depth, ctype) != (8, 6):
        raise ValueError(f"{path}: only 8-bit RGBA supported")
    i, dat = 8, b""
    while i < len(b):
        n = struct.unpack(">I", b[i:i + 4])[0]
        if b[i + 4:i + 8] == b"IDAT":
            dat += b[i + 8:i + 8 + n]
        i += 12 + n
    raw, stride = zlib.decompress(dat), w * 4 + 1
    rows, prev = [], bytearray(w * 4)
    for y in range(h):
        ftype, line = raw[y * stride], bytearray(raw[y * stride + 1:(y + 1) * stride])
        for x in range(len(line)):
            a = line[x - 4] if x >= 4 else 0
            up = prev[x]
            c = prev[x - 4] if x >= 4 else 0
            if ftype == 1:
                line[x] = (line[x] + a) & 255
            elif ftype == 2:
                line[x] = (line[x] + up) & 255
            elif ftype == 3:
                line[x] = (line[x] + (a + up) // 2) & 255
            elif ftype == 4:
                p = a + up - c
                pa, pb, pc = abs(p - a), abs(p - up), abs(p - c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else up if pb <= pc else c)) & 255
        rows.append([tuple(line[x * 4:x * 4 + 4]) for x in range(w)])
        prev = line
    return w, h, rows


def render(level_path, manifest_path, open_doors=False):
    m = isolevel.load_manifest(str(manifest_path))
    lv = isolevel.load_level(str(level_path))
    tw, th = m.tile_w, m.tile_h
    w = 2 * MARGIN + (lv.width + lv.height) * tw // 2
    h = 2 * MARGIN + HEADROOM + (lv.width + lv.height) * th // 2
    out = Image(w, h)
    out.px = [[(30, 30, 36, 255)] * w for _ in range(h)]
    origin = (MARGIN + lv.height * tw / 2, MARGIN + HEADROOM)
    images = {}

    def blit(asset, x, y):
        file, rect, anchor = m.frame(asset, "open" if open_doors else None)
        if file not in images:
            images[file] = read_png(Path(manifest_path).parent / file)
        iw, ih, px = images[file]
        rx, ry, rw, rh = rect or (0, 0, iw, ih)
        ax, ay = anchor or (rw / 2, rh - th / 2)
        cx, cy = isolevel.to_screen(x, y, (tw, th), origin)
        bx, by = int(cx - ax), int(cy - ay)
        for j in range(rh):
            for i in range(rw):
                p = px[ry + j][rx + i]
                if p[3]:
                    out.set(bx + i, by + j, p)

    names = [layer["name"] for layer in m.layers]
    for x, y, a in lv.cells(names[0]):
        blit(a, x, y)
    items = []
    for li, name in enumerate(names[1:]):
        bias = -0.25 if m.edge_of(name) else 0
        items += [(x + y + bias, li, a, x, y) for x, y, a in lv.cells(name)]
    for *_, a, x, y in sorted(items):
        blit(a, x, y)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("level", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--assets", type=Path, default=ROOT / "example" / "assets" / "assets.json")
    ap.add_argument("--open-doors", action="store_true")
    args = ap.parse_args()
    render(args.level, args.assets, args.open_doors).save(args.output)
    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
