#!/usr/bin/env python3
"""Build a grayscale glyph atlas from the system Noto Serif fonts.

Dev-time tool only (needs PIL). The entry program (main.py, pure stdlib)
reads the atlas back; it never needs PIL or the fonts.

Atlas format (atlas.bin):
  b"ATLS1\\n" | uint32 LE manifest length | manifest JSON | zlib(tile bytes)
Manifest: {"pairs": {"R:66": {"ascent": int, "descent": int,
  "glyphs": {"A": [ax, ay, w, h, ox, oy, adv], ...}}}, "atlas_w": int,
  "atlas_h": int}
  (ax, ay) = tile top-left in the atlas; (w, h) = tile size;
  (ox, oy) = tile top-left relative to (pen_x, baseline); adv = advance.
Tiles are stored row-major, 8-bit alpha, in manifest glyph order.
"""
import argparse
import json
import struct
import sys
import zlib

from PIL import Image, ImageDraw, ImageFont

FONT_FILES = {
    "R": "/usr/share/fonts/truetype/noto/NotoSerif-Regular.ttf",
    "B": "/usr/share/fonts/truetype/noto/NotoSerif-Bold.ttf",
    "I": "/usr/share/fonts/truetype/noto/NotoSerif-Italic.ttf",
}
PAD = 2
ATLAS_W = 1024


def build(pairs, charset):
    """pairs: list of (style, size). charset: sorted list of chars."""
    tiles = []  # (style,size,char, Image tile, ox, oy, adv)
    meta = {}
    for style, size in pairs:
        font = ImageFont.truetype(FONT_FILES[style], size)
        ascent, descent = font.getmetrics()
        glyphs = {}
        for ch in charset:
            if ch == " ":
                glyphs[ch] = [0, 0, 0, 0, 0, 0, int(round(font.getlength(" ")))]
                continue
            if ch in ("\n", "\t", "\r"):
                continue
            try:
                bbox = font.getbbox(ch)
            except Exception:
                continue
            if bbox is None:
                continue
            x0, y0, x1, y1 = bbox
            w, h = x1 - x0, y1 - y0
            if w <= 0 or h <= 0:
                glyphs[ch] = [0, 0, 0, 0, 0, 0, int(round(font.getlength(ch)))]
                continue
            img = Image.new("L", (w + 2 * PAD, h + 2 * PAD), 0)
            d = ImageDraw.Draw(img)
            d.text((PAD - x0, PAD - y0), ch, font=font, fill=255)
            ox = x0 - PAD
            oy = y0 - PAD - ascent
            adv = int(round(font.getlength(ch)))
            tiles.append((style, size, ch, img))
            glyphs[ch] = [0, 0, w + 2 * PAD, h + 2 * PAD, ox, oy, adv]
        meta["%s:%d" % (style, size)] = {
            "ascent": ascent, "descent": descent, "glyphs": glyphs}
    # Shelf-pack tiles into one atlas.
    x = y = row_h = 0
    raw = bytearray()
    atlas_h = 0
    positions = {}
    for style, size, ch, img in tiles:
        tw, th = img.size
        if x + tw > ATLAS_W:
            x = 0
            y += row_h + 2
            row_h = 0
        positions[(style, size, ch)] = (x, y)
        x += tw + 2
        row_h = max(row_h, th)
        atlas_h = max(atlas_h, y + th)
    atlas = Image.new("L", (ATLAS_W, atlas_h), 0)
    for style, size, ch, img in tiles:
        ax, ay = positions[(style, size, ch)]
        atlas.paste(img, (ax, ay))
        g = meta["%s:%d" % (style, size)]["glyphs"][ch]
        g[0], g[1] = ax, ay
    manifest = {"pairs": meta, "atlas_w": ATLAS_W, "atlas_h": atlas_h}
    m = json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode("utf-8")
    blob = zlib.compress(atlas.tobytes(), 9)
    out = b"ATLS1\n" + struct.pack("<I", len(m)) + m + blob
    return out, manifest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", required=True,
                    help="comma list like R:66,B:38,I:23")
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    pairs = []
    for tok in args.pairs.split(","):
        style, size = tok.split(":")
        pairs.append((style, int(size)))
    corpus = open(args.corpus, encoding="utf-8").read()
    charset = sorted(set(corpus) | set(chr(c) for c in range(32, 127)))
    data, manifest = build(pairs, charset)
    with open(args.out, "wb") as f:
        f.write(data)
    ng = sum(len(p["glyphs"]) for p in manifest["pairs"].values())
    print("atlas %s: %d glyphs, %d pairs, %d bytes, %dx%d"
          % (args.out, ng, len(pairs), len(data),
             manifest["atlas_w"], manifest["atlas_h"]))


if __name__ == "__main__":
    main()
